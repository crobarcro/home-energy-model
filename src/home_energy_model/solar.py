"""Synthetic PVWatts reference days and cached hourly JRC weather."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

FIXTURE = Path("data/fixtures/synthetic_poa.csv")
URL = "https://re.jrc.ec.europa.eu/api/v5_3/seriescalc"
GEOMETRY = ("lat", "lon", "pitch", "azimuth")


def fetch_weather(c, year, path):
    import requests

    if path.exists():
        raise FileExistsError("Choose a fresh weather filename")
    response = requests.get(
        URL,
        params=dict(
            lat=c["lat"],
            lon=c["lon"],
            angle=c["pitch"],
            aspect=c["azimuth"] - 180,
            startyear=year,
            endyear=year,
            pvcalculation=0,
            components=1,
            outputformat="json",
            raddatabase="PVGIS-ERA5",
        ),
        timeout=90,
        allow_redirects=False,
    )
    response.raise_for_status()
    raw = response.json()
    raw["site"] = {k: c[k] for k in GEOMETRY}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as f:
        json.dump(raw, f)


def fetch_archive(c, year, path):
    """Open-Meteo ERA5 hourly means refer to the preceding hour."""
    import requests

    response = requests.get(
        "https://archive-api.open-meteo.com/v1/archive",
        params={
            "latitude": c["lat"],
            "longitude": c["lon"],
            "tilt": c["pitch"],
            "azimuth": c["azimuth"] - 180,
            "models": "era5",
            "wind_speed_unit": "ms",
            "timezone": "GMT",
            "start_date": f"{year}-01-01",
            "end_date": f"{year + 1}-01-01",
            "hourly": "global_tilted_irradiance,temperature_2m,wind_speed_10m,shortwave_radiation",
        },
        timeout=90,
        allow_redirects=False,
    )
    response.raise_for_status()
    raw = response.json()
    raw["site"] = {k: c[k] for k in GEOMETRY}
    raw["provider"] = "Open-Meteo ERA5"
    raw["year"] = year
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as f:
        json.dump(raw, f)


def archive_hourly(raw):
    year = raw["year"]
    h = pd.DataFrame(raw["hourly"])
    expected = pd.date_range(str(year), f"{year + 1}-01-01 23:00", freq="h", tz="UTC")
    if raw["utc_offset_seconds"] != 0 or not pd.DatetimeIndex(
        pd.to_datetime(h.time, utc=True)
    ).equals(expected):
        raise ValueError("Incomplete ERA5 hourly weather")
    # Radiation is the average over (t-1h, t]. Interpolate instantaneous
    # ambient observations to the midpoint of that same hour.
    w = h.wind_speed_10m.rolling(2).mean()
    a = h.temperature_2m.rolling(2).mean()
    return pd.DataFrame(
        {
            "time": expected[:-24].strftime("%Y%m%d:%H%M"),
            "Gb(i)": h.global_tilted_irradiance.iloc[1:-23].to_numpy(),
            "Gd(i)": 0,
            "Gr(i)": 0,
            "T2m": a.iloc[1:-23].to_numpy(),
            "WS10m": w.iloc[1:-23].to_numpy(),
        }
    )


def dc_factor(poa, air, wind):
    import pvlib

    temp = pvlib.temperature.faiman(poa, air, wind)
    return pvlib.pvsystem.pvwatts_dc(poa, temp, 1.0, -0.004)


def reference(c):
    """Mid-month clear sky, modified by fixed monthly cloud attenuation."""
    import pvlib

    loc = pvlib.location.Location(c["lat"], c["lon"], tz="UTC", altitude=40)
    days = []
    for month, air in enumerate([4, 4, 6, 8, 11, 14, 16, 16, 13, 10, 7, 4], 1):
        t = pd.date_range(f"2026-{month:02}-15 00:15", periods=48, freq="30min", tz="UTC")
        sun = loc.get_solarposition(t)
        sky = loc.get_clearsky(t, solar_position=sun)
        poa = pvlib.irradiance.get_total_irradiance(
            c["pitch"], c["azimuth"], sun.apparent_zenith, sun.azimuth, sky.dni, sky.ghi, sky.dhi
        ).poa_global
        days.append(dc_factor(poa * 0.56, air, 3.0))
    return np.asarray(days)


def generation(c, index, weather=None):
    if weather:
        raw = json.loads(Path(weather).read_text())
        if any(raw["site"][k] != c[k] for k in GEOMETRY):
            raise ValueError("PVGIS geometry mismatch")
        h = (
            archive_hourly(raw)
            if raw.get("provider") == "Open-Meteo ERA5"
            else pd.DataFrame(raw["outputs"]["hourly"])
        )
        times = pd.to_datetime(h.time, format="%Y%m%d:%H%M", utc=True).dt.floor("h")
        if len(h) != len(index) // 2 or not np.array_equal(
            times.dt.strftime("%m%d%H"), index[::2].strftime("%m%d%H")
        ):
            raise ValueError("Need a complete weather year of matching leap status")
        poa = h["Gb(i)"] + h["Gd(i)"] + h["Gr(i)"]
        factor = np.repeat(np.asarray(dc_factor(poa, h.T2m, h.WS10m)), 2)
    else:
        if tuple(c[k] for k in GEOMETRY) == (55.96, -3.19, 24.8, 180) and FIXTURE.exists():
            days = np.loadtxt(FIXTURE, delimiter=",")
        else:
            days = reference(c)
        rng = np.random.default_rng(17)
        daily = rng.uniform(0.35, 1.65, index.dayofyear.max())
        factor = (
            days[index.month - 1, index.hour * 2 + index.minute // 30] * daily[index.dayofyear - 1]
        )
    if not np.isfinite(factor).all() or np.min(factor) < 0:
        raise ValueError("Invalid solar profile")
    return (
        factor
        * c["panels"]
        * c["watts"]
        / 1000
        * (1 - c["shade"])
        * (1 - c["system_loss"])
        * c["inverter_efficiency"]
        * 0.5
    )
