"""Synthetic residential assumptions. Replace only measured UTC slots."""

import numpy as np
import pandas as pd


def timeline(year):
    return pd.date_range(str(year), str(year + 1), inclusive="left", freq="30min", tz="UTC")


MIN_COMPLETE_DAYS = 7


def complete_days(index, measured):
    """Count local calendar days, including 46- and 50-slot DST days."""
    local = index.tz_convert("Europe/London")
    counts = pd.Series(measured, index=local).resample("D").sum()
    boundaries = pd.date_range(counts.index[0], periods=len(counts) + 1, freq="D")
    expected = (boundaries[1:] - boundaries[:-1]) / pd.Timedelta(minutes=30)
    complete = counts.index[counts == expected]
    return len(complete), local.normalize().isin(complete)


def coverage(index, measured, load):
    days, _ = complete_days(index, measured)
    times = index[measured]
    return dict(
        measured_intervals=len(times),
        total_intervals=len(index),
        complete_days=days,
        measured_kwh=float(load[measured].sum()),
        internal_gaps=int((times[-1] - times[0]) / pd.Timedelta(minutes=30)) + 1 - len(times)
        if len(times)
        else 0,
        enough_days=days >= MIN_COMPLETE_DAYS,
    )


def coverage_note(info):
    if not info["measured_intervals"]:
        return ""
    facts = (
        f"{info['measured_kwh']:,.2f} kWh recorded. {info['complete_days']} complete local days. "
        f"{info['internal_gaps']:,} missing half-hours between the first and last readings."
    )
    if info.get("mode") == "calibrated":
        return (
            facts
            + " Measurement-calibrated estimate using seasonal priors. Short winter samples are uncertain."
        )
    return facts + " Annual total fixed by scenario. Only unobserved intervals are estimated."


def anchor(values, measured, target):
    """Keep all observed slots, even zeros. Rescale only the missing portion."""
    remaining = target - values[measured].sum()
    weights = values[~measured].sum()
    if (
        not np.isfinite(target)
        or target < 0
        or remaining < -1e-9
        or (weights == 0 and remaining > 1e-9)
    ):
        raise ValueError("Annual target inconsistent with observed demand or available intervals")
    result = values.copy()
    if weights:
        result[~measured] *= max(0, remaining) / weights
    return result


def season(month, strength=1):
    """SAP 2012 Appendix L monthly factors. End-use mix is a scenario assumption."""
    angle = 2 * np.pi / 12
    appliances = 0.157 * np.cos(angle * (month - 1.78))
    lighting = 0.5 * np.cos(angle * (month - 0.2))
    return 1 + strength * (0.9 * appliances + 0.1 * lighting)


def replay(local, observations, complete, strength, seed):
    # Sample whole days, not independent half-hours. Preserve spikes, coincident
    # loads and the weekday pattern. Repeated civil times share a donor slot.
    dates, day_ids = np.unique(local.date, return_inverse=True)
    weekday = np.array([d.weekday() for d in dates])
    factors = season(np.array([d.month for d in dates]), strength)
    if factors.min() <= 0:
        raise ValueError("Invalid seasonal weight")
    slots = np.asarray(local.hour * 2 + local.minute // 30)
    library = np.full((len(dates), 48), np.nan)
    library[day_ids[complete], slots[complete]] = (
        observations[complete] / factors[day_ids[complete]]
    )
    valid = np.unique(day_ids[complete])
    rng = np.random.default_rng(seed)
    donors = np.empty(len(dates), int)
    means = np.zeros_like(library)
    for day in range(7):
        pool = valid[weekday[valid] == day]
        if not len(pool):
            pool = valid[(weekday[valid] >= 5) == (day >= 5)]
        if not len(pool):
            pool = valid
        # A spring clock-change donor has no 01:00 or 01:30 slot.
        for i in pool:
            missing = ~np.isfinite(library[i])
            library[i, missing] = np.interp(
                np.flatnonzero(missing), np.flatnonzero(~missing), library[i, ~missing]
            )
        mask = weekday == day
        donors[mask] = rng.choice(pool, mask.sum())
        means[mask] = library[pool].mean(axis=0)
    weights = library[donors[day_ids], slots] * factors[day_ids]
    expected = means[day_ids, slots] * factors[day_ids]
    return weights, expected


def profile(c, measurements=None):
    index = timeline(c["year"])
    local = index.tz_convert("Europe/London")
    mode = c.get("demand_mode", "anchored")
    if mode not in ("anchored", "calibrated"):
        raise ValueError("Unknown demand mode")
    h = np.asarray(local.hour + local.minute / 60)
    day = np.asarray(local.dayofyear)
    morning = np.where(local.weekday >= 5, 9, 7.5)
    shape = (
        0.24
        + 0.44 * np.exp(-0.5 * ((h - morning) / 1.1) ** 2)
        + 0.78 * np.exp(-0.5 * ((h - 19) / 1.9) ** 2)
        + 0.14 * np.exp(-0.5 * ((h - 13) / 1.5) ** 2)
    )
    rng = np.random.default_rng(53)
    values = (
        shape * (1 + 0.20 * np.cos(2 * np.pi * (day - 10) / 365)) * rng.lognormal(0, 0.45, len(h))
    )
    measured = np.zeros(len(h), bool)
    if measurements is not None:
        series = pd.Series(measurements, dtype=float).reindex(index)
        measured = series.notna().to_numpy()
        if not measured.any():
            raise ValueError("No observations in configured year")
        observed = series.to_numpy()
        if not np.isfinite(observed[measured]).all() or observed[measured].min() < 0:
            raise ValueError("Invalid observed demand")
        days, complete = complete_days(index, measured)
        if days >= MIN_COMPLETE_DAYS:
            sampled, expected = replay(
                local, observed, complete, c.get("season_strength", 1), c.get("seed", 53)
            )
            if sampled[~measured].sum() > 0:
                values = sampled
        values[measured] = observed[measured]
    if mode == "calibrated":
        if measurements is None or days < MIN_COMPLETE_DAYS:
            raise ValueError("Calibration requires seven complete local days")
        target = values[measured].sum() + expected[~measured].sum()
    else:
        target = c["annual_kwh"]
    return index, anchor(values, measured, target), measured
