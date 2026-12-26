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
