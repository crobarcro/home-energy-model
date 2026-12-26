import json
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pandas as pd
import pytest
import yaml

from home_energy_model import demand, economics, octopus, reporting, tariff_audit

SITE = yaml.safe_load(Path("config/site.example.yaml").read_text())
TARIFF = yaml.safe_load(Path("config/tariffs.example.yaml").read_text())["Flexible"]


def december():
    week = pd.date_range("2026-12-01", periods=48 * 7 + 3, freq="30min", tz="UTC")
    return dict.fromkeys(week[:-3], 0.25) | {week[-3]: 0.0, week[-1]: 0.4}


def test_partial_december_report(tmp_path):
    data = december()
    results = []
    for kwh in [3000, 5000]:
        site = dict(SITE, annual_kwh=kwh, years=2)
        folder = tmp_path / str(kwh)
        result = reporting.run(site, {"flat": TARIFF}, folder, data)["flat"]
        results.append(result)
        f = pd.read_csv(folder / "0-solar.csv", index_col="utc", parse_dates=["utc"])
        np.testing.assert_array_equal(f.measured_load, f.index.isin(data))
        np.testing.assert_array_equal(f.load[f.measured_load], list(data.values()))
        assert f.load.sum() == pytest.approx(kwh, abs=1e-4)
        info = json.loads((folder / "results.json").read_text())["coverage"]
        assert (
            info["mode"] == "anchored" and info["complete_days"] == 7 and info["internal_gaps"] == 1
        )
        assert info["measured_kwh"] == pytest.approx(84.4)
        assert result["solar"]["finance"]["npv"] == pytest.approx(
            result["pv"]["finance"]["npv"] + result["solar"]["storage"]["npv"]
        )
    assert results[1]["solar"]["finance"]["npv"] > results[0]["solar"]["finance"]["npv"]
    assert results[1]["solar"]["finance"]["simple"] < results[0]["solar"]["finance"]["simple"]


def test_calibration_distinct_and_inconsistent_targets():
    data = december()
    for observations, target in [(data, 84), (dict.fromkeys(demand.timeline(2026), 0.25), 5000)]:
        with pytest.raises(ValueError, match="Annual target"):
            demand.profile(dict(SITE, annual_kwh=target), observations)
    with pytest.raises(ValueError, match="seven"):
        demand.profile(dict(SITE, demand_mode="calibrated"), dict(list(data.items())[:50]))
    for kwh in (3000, 5000):
        i, v, m = demand.profile(dict(SITE, annual_kwh=kwh, demand_mode="calibrated"), data)
        np.testing.assert_array_equal(v[m], list(data.values()))
        assert 3500 < v.sum() < 4200
        if kwh == 3000:
            first = v.copy()
        else:
            np.testing.assert_array_equal(first, v)


def test_sensitivities_never_rescale_observations(monkeypatch):
    i, v, m = demand.profile(SITE, december())
    totals = []

    def check(c, t, idx, x, pv):
        np.testing.assert_array_equal(v[m], x[m])
        totals.append(x.sum())
        return {k: dict(saving=0) for k in economics.MODES}, {}

    monkeypatch.setattr(economics, "compare", check)
    economics.sensitivity(SITE, TARIFF, i, v, v, m)
    assert totals[:2] == pytest.approx([3000, 5000])


def test_exact_tariff_pages_rounding_and_gaps(tmp_path):
    start = octopus.START
    end = start + 48 * octopus.STEP
    data = dict.fromkeys([start + i * octopus.STEP for i in range(48)], 0.0)
    data[start] = 0.125
    rows = [
        dict(
            valid_from=octopus.z(t),
            valid_to=octopus.z(t + octopus.STEP),
            value_inc_vat=20 if t == start else 30,
        )
        for t in reversed(data)
    ]
    get = Mock(
        side_effect=[
            Mock(
                status_code=200,
                content=json.dumps(dict(count=48, results=items, next=more)).encode(),
            )
            for items, more in [(rows[:30], "next"), (rows[30:], None)]
        ]
    )
    units = tariff_audit.snapshot(tmp_path, "test", "standard-unit-rates", start, end, get=get)
    assert get.call_args.kwargs["params"]["page"] == 2
    rates = tariff_audit.intervals(units, start, end, half_hourly=True)
    bill = tariff_audit.bill(data, rates, dict.fromkeys(rates, 60))
    assert bill["total"] == pytest.approx(0.625)
    assert bill["rounded"] == pytest.approx(0.624)
    assert data[start] == 0.125
    with pytest.raises(ValueError, match="Duplicate"):
        tariff_audit.intervals(rows + rows, start, end)
    with pytest.raises(ValueError, match="Unexpected"):
        tariff_audit.intervals(
            [dict(rows[-1], valid_to=octopus.z(end))], start, end, half_hourly=True
        )
    with pytest.raises(ValueError, match="Unmatched"):
        tariff_audit.bill(data, rates, {})


@pytest.mark.parametrize("day,slots", [("2026-03-29", 46), ("2026-10-25", 50)])
def test_standing_once_per_civil_day(day, slots):
    stamps = pd.date_range(day, periods=slots, freq="30min", tz="Europe/London").tz_convert("UTC")
    data = dict.fromkeys(stamps, 0.125)
    prices = {(t, t + octopus.STEP): 20 for t in data}
    result = tariff_audit.bill(data, prices, dict.fromkeys(prices, 60))
    assert result["standing"] == 0.60 and result["energy"] == pytest.approx(slots * 0.025)
