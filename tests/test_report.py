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


def test_partial_coverage_and_calibration():
    from home_energy_model.demand import coverage, coverage_note, profile

    c = {"year": 2026, "annual_kwh": 4000}
    i, x, _ = profile(c)
    fragmented = {t: 0.2 for t in i[: 48 * 14 : 2]}
    _, y, mask = profile(c, fragmented)
    info = coverage(i, mask, y)
    assert info["complete_days"] == 0 and info["internal_gaps"] == 335
    assert not info["calibrated"] and "uncalibrated" in coverage_note(info)
    assert np.array_equal(x[~mask], y[~mask])
    for day, slots in [("2026-03-26", 334), ("2026-10-22", 338)]:
        week = pd.date_range(day, periods=slots, freq="30min", tz="Europe/London").tz_convert("UTC")
        _, y, mask = profile(c, dict.fromkeys(week, 0.25))
        info = coverage(i, mask, y)
        assert info["complete_days"] == 7 and info["calibrated"]
        assert np.isclose(y.sum(), 4000 * 0.25 * slots / x[mask].sum())
