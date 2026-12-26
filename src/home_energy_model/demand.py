"""Synthetic residential assumptions. Replace only measured UTC slots."""

import numpy as np
import pandas as pd


def timeline(year):
    return pd.date_range(str(year), str(year + 1), inclusive="left", freq="30min", tz="UTC")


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
        day_count = pd.Series(measured, index=index).groupby(local.date).transform("all").to_numpy()
        if day_count.sum() >= 7 * 48 - 2:
            values *= series[day_count].sum() / values[day_count].sum()
        values[measured] = series[measured]
    return index, values, measured
