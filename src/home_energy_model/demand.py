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
        calibrated=days >= MIN_COMPLETE_DAYS,
    )


def coverage_note(info):
    if not info["measured_intervals"]:
        return ""
    facts = (
        f"{info['measured_kwh']:,.2f} kWh recorded. {info['complete_days']} complete local days. "
        f"{info['internal_gaps']:,} missing half-hours between the first and last readings."
    )
    if info["calibrated"]:
        return (
            facts
            + " Complete days set the scale for synthetic demand. Seasonal coverage still matters."
        )
    return facts + (
        f" Demand scale uncalibrated. Fewer than {MIN_COMPLETE_DAYS} complete days. "
        "Measured readings replace matching slots only. The remaining slots retain the configured demand assumption."
    )


def profile(c, measurements=None):
    index = timeline(c["year"])
    local = index.tz_convert("Europe/London")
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
    values *= c["annual_kwh"] / values.sum()
    measured = np.zeros(len(h), bool)
    if measurements is not None:
        series = pd.Series(measurements, dtype=float).reindex(index)
        measured = series.notna().to_numpy()
        if not measured.any():
            raise ValueError("No observations in configured year")
        # Calibrate scale on complete local days, preserving seasonal prior.
        days, complete = complete_days(index, measured)
        if days >= MIN_COMPLETE_DAYS:
            values *= series[complete].sum() / values[complete].sum()
        values[measured] = series[measured]
    return index, values, measured
