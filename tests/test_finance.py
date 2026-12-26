import numpy as np
import pytest

from home_energy_model.economics import metrics, project


def test_cash_flows():
    r = metrics([-100, 55, 55], dict(real_discount=0, inflation=0.1))
    assert r["npv"] == 10 and r["discounted"] == 2
    assert r["irr"] == pytest.approx(0.0659646, abs=1e-6)
    assert np.allclose(r["nominal"], [-100, 60.5, 66.55])
    assert metrics([-100, 120, -30], dict(real_discount=0.05, inflation=0))["discounted"] is None


def test_replacements():
    c = dict(
        real_discount=0,
        inflation=0,
        real_price_growth=0,
        capital_gbp=150,
        pv_only_gbp=100,
        battery_maintenance_gbp=2,
        maintenance_gbp=3,
        battery_life=2,
        inverter_life=3,
        battery_replacement_gbp=20,
        inverter_replacement_gbp=10,
    )
    whole = project(c, "solar", [50] * 4)
    pv = project(c, "pv", [30] * 4)
    part = project(c, "solar", [20] * 4, True)
    assert whole["real"] == [-150, 45, 45, 25, 35]
    assert whole["npv"] - pv["npv"] == part["npv"]
