"""Audit public example outputs without calling the model's calculation helpers."""

import json
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

POLICIES = ("baseline", "pv", "solar", "scheduled", "adaptive", "optimised")
# The interval CSV rounds each quantity to eight decimal places.
EPS = 5e-8


def close(actual, expected, tolerance=EPS):
    np.testing.assert_allclose(actual, expected, rtol=0, atol=tolerance, equal_nan=False)


def audit_flows(f, site, mode):
    cap = site["battery_kwh"] if mode in POLICIES[2:] else 0
    reserve = cap * site["min_soc"]
    eta = site["round_trip"] ** 0.5
    charge = f.pv_charge + f.grid_charge
    delta = np.diff(f.soc, prepend=reserve)
    assert np.isfinite(f.to_numpy(dtype=float)).all()
    assert (f >= -EPS).all().all()
    close(f.export, 0)
    close(f.soc.iloc[-1], reserve)
    close(f.pv, f.direct + f.pv_charge + f.curtailed)
    close(f.grid + f.pv, f.load + f.auxiliary + f.curtailed + f.loss + delta)
    close(delta, charge * eta - f.discharge / eta)
    close(f.loss, charge - f.discharge - delta)
    assert f.soc.min() >= reserve - EPS
    assert f.soc.max() <= cap * site["max_soc"] + EPS
    assert charge.max() <= site["charge_kw"] / 2 + EPS
    assert f.discharge.max() <= site["discharge_kw"] / 2 + EPS
    assert (f.direct + charge + f.discharge).max() <= site["inverter_kw"] / 2 + EPS
    assert not ((charge > EPS) & (f.discharge > EPS)).any()
    if mode == "baseline":
        close(f.pv, 0)
        close(f.grid, f.load)
    if mode in ("baseline", "pv", "solar"):
        close(f.grid_charge, 0)
    else:
        close(f.grid_charge[~f.off_peak], 0)


def audit_bill(f, tariff, result):
    local = f.index.tz_convert("Europe/London")
    night = np.zeros(len(f), dtype=bool)
    night[local.indexer_between_time(tariff["start"], tariff["end"], include_end=False)] = True
    np.testing.assert_array_equal(f.off_peak, night)
    cost = f.grid * np.where(night, tariff["night_p"], tariff["day_p"]) / 100
    close(f.cost_gbp, cost)
    bill = cost.sum() + len(local.normalize().unique()) * tariff["standing_p"] / 100
    close(result["cost_gbp"], bill, 0.005)
    for column in (
        "load",
        "pv",
        "direct",
        "grid",
        "pv_charge",
        "grid_charge",
        "discharge",
        "loss",
        "curtailed",
        "export",
    ):
        close(result[column], f[column].sum(), 0.0001)
    close(result["day"], f.grid[~night].sum(), 0.0001)
    close(result["night"], f.grid[night].sum(), 0.0001)
    return bill


def audit_finance(finance, site, capex, first_year):
    cash = np.asarray(finance["real"])
    years = np.arange(site["years"] + 1)
    assert cash.shape == years.shape and np.isfinite(cash).all()
    close(cash[:2], [-capex, first_year], 0.005)
    close(finance["cumulative"], cash.cumsum())
    close(finance["nominal"], cash * (1 + site["inflation"]) ** years)
    discounted = cash / (1 + site["real_discount"]) ** years
    close(finance["npv"], discounted.sum(), 0.005)
    close(finance["break_even_cost"], discounted[1:].sum(), 0.005)
    if first_year > 0:
        close(finance["simple"], capex / first_year, 0.001)
    else:
        assert finance["simple"] is None
    for key, stream in [("payback", cash), ("discounted", discounted)]:
        balance = stream.cumsum()
        # A later replacement can undo the first crossing.
        recovery = next((y for y in range(1, len(cash)) if min(balance[y:]) >= -1e-8), None)
        assert finance[key] == recovery


def test_synthetic_investment_report(tmp_path):
    site = yaml.safe_load(Path("config/site.example.yaml").read_text())
    tariffs = yaml.safe_load(Path("config/tariffs.example.yaml").read_text())
    subprocess.run(["home-energy-model", "report", "--out", str(tmp_path)], check=True)
    report = json.loads((tmp_path / "results.json").read_text())
    html = (tmp_path / "index.html").read_text()
    assert "Synthetic demand throughout" in html and "Synthetic weather" in html
    assert report["coverage"]["measured_intervals"] == 0
    assert report["inputs"] == {"site": site, "tariffs": tariffs}
    assert report["results"].keys() == tariffs.keys()
    year = site["year"]
    index = pd.date_range(
        f"{year}-01-01", f"{year + 1}-01-01", freq="30min", tz="UTC", inclusive="left"
    )
    assert report["coverage"]["total_intervals"] == len(index)
    for j, (name, tariff) in enumerate(tariffs.items()):
        cases = report["results"][name]
        assert set(cases) == set(POLICIES)
        assert cases["optimised"]["saving"] >= max(r["saving"] for r in cases.values()) - EPS
        for mode in POLICIES:
            result = cases[mode]
            f = pd.read_csv(tmp_path / f"{j}-{mode}.csv", index_col="utc", parse_dates=["utc"])
            assert f.index.equals(index) and not f.measured_load.any()
            close(f.load.sum(), site["annual_kwh"], 0.0001)
            audit_flows(f, site, mode)
            bill = audit_bill(f, tariff, result)
            if mode == "baseline":
                baseline = bill
                demand = f.load
                close(result["saving"], 0)
                continue
            close(f.load, demand)
            savings = baseline - bill
            close(result["saving"], savings, 0.005)
            if mode == "pv":
                potential = f.pv
                assert potential.sum() > 0 and f.curtailed.sum() > 0
                pv_cash = np.asarray(result["finance"]["real"])
                audit_finance(
                    result["finance"], site, site["pv_only_gbp"], savings - site["maintenance_gbp"]
                )
                continue
            close(f.pv, potential)
            assert result["pv_charge"] > 0 and result["discharge"] > 0
            if mode == "scheduled" and tariff["day_p"] > tariff["night_p"]:
                assert result["grid_charge"] > 0
            net = savings - site["maintenance_gbp"] - site["battery_maintenance_gbp"]
            audit_finance(result["finance"], site, site["capital_gbp"], net)
            close(result["storage"]["real"], np.asarray(result["finance"]["real"]) - pv_cash)
            audit_finance(
                result["storage"], site, site["capital_gbp"] - site["pv_only_gbp"], net - pv_cash[1]
            )
