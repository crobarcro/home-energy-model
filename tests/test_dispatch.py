from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from home_energy_model.battery import MODES, dispatch, rates
from home_energy_model.demand import profile

C = yaml.safe_load(Path("config/site.example.yaml").read_text())
T = yaml.safe_load(Path("config/tariffs.example.yaml").read_text())["Go"]


@pytest.mark.parametrize("mode", MODES)
def test_energy_and_limits(mode):
    load = np.tile([0.2, 0, 0, 0.3, 3, 2, 0.5, 1.9], 6)
    pv = np.tile([0, 3, 4, 0.2, 0, 0.2, 0, 0], 6)
    p = np.tile([0.1, 0.1, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3], 6)
    f = dispatch(load, pv, p < 0.2, p, C, mode)
    ch = f.grid_charge + f.pv_charge
    assert np.allclose(f.grid + f.pv, f.load + f.curtailed + ch - f.discharge)
    assert np.allclose(f.pv, f.direct + f.pv_charge + f.curtailed)
    assert np.allclose(f.grid + f.pv + f.discharge, f.load + f.curtailed + ch + f.export)
    assert np.allclose(f.export, 0) and f.grid.min() >= -1e-8
    assert ch.max() <= 1.25 + 1e-8 and f.discharge.max() <= 1.25 + 1e-8
    assert (f.direct + ch + f.discharge).max() <= 1.8 + 1e-8
    assert (ch * f.discharge).max() < 1e-8
    start = 0.51 if mode in MODES[2:] else 0
    delta = np.diff(f.soc, prepend=start)
    assert np.allclose(delta, ch * np.sqrt(0.9) - f.discharge / np.sqrt(0.9))
    assert np.allclose(delta + f.loss, ch - f.discharge)
    assert f.soc.min() >= start - 1e-8 and f.soc.max() <= 5.1 + 1e-8
    if mode == "optimised":
        assert abs(f.soc.iloc[-1] - start) < 1e-8


def test_saturation():
    n = 10
    f = dispatch(np.zeros(n), np.ones(n) * 2, np.zeros(n, bool), np.ones(n), C, "solar")
    assert f.soc.iloc[-1] == pytest.approx(5.1)
    assert f.curtailed.iloc[-1] == 2


def test_clock():
    for day, n in [("2026-03-29", 8), ("2026-10-25", 12)]:
        i = pd.date_range(day, periods=16, freq="30min", tz="Europe/London").tz_convert("UTC")
        cheap, p = rates(i, T)
        assert cheap.sum() == n and not cheap[0] and cheap[1] and not cheap[n + 1]


def test_measured_slots():
    i, x, mask = profile(C)
    assert x.sum() == pytest.approx(4000) and not mask.any()
    _, y, mask = profile(C, {i[0]: 0.123})
    assert y[0] == 0.123 and mask.sum() == 1 and np.array_equal(y[1:], x[1:])


def test_optimiser_against_enumeration():
    # One kWh of storage. Enumerate all discrete feasible controls.
    from itertools import product

    c = {**C, "battery_kwh": 1, "min_soc": 0, "round_trip": 1, "charge_kw": 2, "discharge_kw": 2}
    load = np.array([0.0, 1, 0, 1, 1])
    pv = np.array([0.0, 0, 1, 0, 0])
    price = np.array([0.10, 0.25, 0.25, 0.25, 0.25])
    options = []
    for moves in product([0, 1], [0, -1], [0, 1], [0, -1], [0, -1]):
        soc = np.cumsum(moves)
        if min(soc) >= 0 and max(soc) <= 1 and soc[-1] == 0:
            options.append(np.dot(price, np.maximum(load - pv + moves, 0)))
    f = dispatch(load, pv, price < 0.25, price, c, "optimised")
    assert f.cost_gbp.sum() == pytest.approx(min(options))
