from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from home_energy_model.solar import generation


def test_cached_weather(tmp_path, monkeypatch):
    import json

    c = yaml.safe_load(Path("config/site.example.yaml").read_text())
    w = tmp_path / "cached.json"
    row = {"time": "20210101:0030", "Gb(i)": 400, "Gd(i)": 100, "Gr(i)": 0, "T2m": 10, "WS10m": 3}
    w.write_text(json.dumps(dict(site=c, outputs=dict(hourly=[row]))))
    monkeypatch.setattr("home_energy_model.solar.dc_factor", lambda p, a, b: p / 1000)
    pv = generation(c, pd.date_range("2026", periods=2, freq="30min", tz="UTC"), w)
    assert np.allclose(pv, [0.5 * 2.73 * 0.9 * 0.96 * 0.5] * 2)


def test_archive_hour_ending_alignment():
    from home_energy_model.solar import archive_hourly

    times = pd.date_range("2023", "2024-01-01 23:00", freq="h")
    n = len(times)
    raw = dict(
        year=2023,
        utc_offset_seconds=0,
        hourly=dict(
            time=times.astype(str),
            global_tilted_irradiance=np.arange(n),
            temperature_2m=np.arange(n),
            wind_speed_10m=np.full(n, 2),
        ),
    )
    result = archive_hourly(raw)
    assert len(result) == 8760
    assert result.iloc[0]["Gb(i)"] == 1 and result.iloc[0].T2m == 0.5
    assert result.iloc[-1]["Gb(i)"] == 8760 and result.iloc[-1].time == "20231231:2300"
