from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from home_energy_model import reporting


def test_report_repeatable(tmp_path, monkeypatch):
    c = yaml.safe_load(Path("config/site.example.yaml").read_text())
    c["years"] = 2
    t = yaml.safe_load(Path("config/tariffs.example.yaml").read_text())
    i = pd.date_range("2026-01-15", periods=48, tz="UTC", freq="30min")
    monkeypatch.setattr(reporting, "profile", lambda *_: (i, np.full(48, 0.3), np.zeros(48, bool)))
    results = reporting.run(c, t, tmp_path)
    contents = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    reporting.run(c, t, tmp_path)
    assert contents == {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    assert b"Synthetic demand" in contents["index.html"]
    assert results["Go"]["optimised"]["saving"] >= results["Go"]["scheduled"]["saving"] - 1e-6
    assert results["Flexible"]["solar"]["saving"] == results["Flexible"]["optimised"]["saving"]
