"""AC-equivalent half-hour flows in kWh. SOC in internal kWh."""

import numpy as np
import pandas as pd
from scipy.optimize import linprog
from scipy.sparse import diags, eye, hstack

MODES = ("baseline", "pv", "solar", "scheduled", "optimised")


def rates(index, t):
    def minutes(value):
        h, m = map(int, value.split(":"))
        if not 0 <= h < 24 or m not in (0, 30):
            raise ValueError("Use half-hour boundaries")
        return h * 60 + m

    start, end = minutes(t["start"]), minutes(t["end"])
    local = index.tz_convert("Europe/London")
    clock = np.asarray(local.hour * 60 + local.minute)
    cheap = (clock - start) % 1440 < (end - start) % 1440
    if not 0 < t["night_p"] <= t["day_p"]:
        raise ValueError("Expected positive two-rate prices")
    return cheap, np.where(cheap, t["night_p"], t["day_p"]) / 100


def optimise(lower, upper, price, capacity):
    # Choose stored-energy change q and end-of-step energy s. Direction is fixed
    # by net demand and tariff window, so no simultaneous charging/discharging.
    n = len(price)
    diff = diags([np.ones(n), -np.ones(n - 1)], [0, -1], shape=(n, n))
    bounds = np.vstack((np.column_stack([lower, upper]), np.tile([0, capacity], (n, 1))))
    bounds[-1, 1] = 0
    result = linprog(
        np.r_[price, np.zeros(n)],
        A_eq=hstack([-eye(n), diff], format="csr"),
        b_eq=np.zeros(n),
        bounds=bounds,
        method="highs",
    )
    if not result.success:
        raise RuntimeError("Storage optimisation failed")
    return result.x[:n]


def dispatch(load, pv, cheap, price, c, mode):
    if mode not in MODES or c["export_kw"] != 0:
        raise ValueError("Unknown policy or nonzero export")
    eta = c["round_trip"] ** 0.5
    cap = c["battery_kwh"] if mode in MODES[2:] else 0.0
    limit = c["inverter_kw"] * 0.5
    if not (
        0 < eta <= 1
        and 0 <= c["min_soc"] < c["max_soc"] <= 1
        and min(cap, limit, c["charge_kw"], c["discharge_kw"]) >= 0
    ):
        raise ValueError("Invalid equipment limits")
    if not np.isfinite([pv, load, price]).all() or min(load.min(), pv.min()) < 0:
        raise ValueError("Invalid energy or price")
    available = pv if mode != "baseline" else np.zeros_like(pv)
    direct = np.minimum(np.minimum(available, limit), load)
    excess = available - direct
    room = limit - direct
    usable = cap * (c["max_soc"] - c["min_soc"])
    delta = np.zeros(len(load))
    if usable > 0:
        grid_slot = cheap & (mode in ("scheduled", "optimised")) & (excess <= 0)
        if mode == "optimised" and price.min() == price.max():
            grid_slot[:] = False
        charge = np.minimum(room, c["charge_kw"] * 0.5)
        upper = np.where(grid_slot, charge, np.minimum(charge, excess)) * eta
        lower = -np.minimum(np.minimum(room, c["discharge_kw"] * 0.5), load - direct) / eta
        lower[grid_slot] = 0
        if mode == "optimised":
            # Tiny throughput penalty breaks ties without rewarding spilled energy.
            marginal = np.where(
                grid_slot, price / eta, np.where(lower < 0, price * eta - 1e-7, 1e-7)
            )
            delta = optimise(lower, upper, marginal, usable)
        else:
            stored = 0.0
            for i, q in enumerate(upper + lower):
                new = min(usable, max(0.0, stored + q))
                delta[i] = new - stored
                stored = new
    soc = cap * c["min_soc"] + np.cumsum(delta)
    charged = np.maximum(delta, 0) / eta
    from_pv = np.minimum(charged, excess)
    grid_charge = charged - from_pv
    discharged = np.maximum(-delta, 0) * eta
    imported = load - direct - discharged + grid_charge
    return pd.DataFrame(
        dict(
            load=load,
            pv=available,
            direct=direct,
            pv_charge=from_pv,
            grid_charge=grid_charge,
            discharge=discharged,
            soc=soc,
            loss=charged - discharged - delta,
            curtailed=excess - from_pv,
            grid=imported,
            export=np.zeros(len(load)),
            off_peak=cheap,
            cost_gbp=imported * price,
        )
    )


def summarise(df, c, t, days):
    totals = df.drop(columns=["off_peak", "soc"]).sum().to_dict()
    totals["cost_gbp"] += days * t["standing_p"] / 100
    totals["night"] = df.grid[df.off_peak].sum()
    totals["day"] = totals["grid"] - totals["night"]
    totals["cycles"] = (
        totals["discharge"] / c["round_trip"] ** 0.5 / c["battery_kwh"] if c["battery_kwh"] else 0.0
    )
    return totals
