"""AC-equivalent half-hour flows in kWh. SOC in internal kWh."""

import numpy as np
import pandas as pd
from scipy.optimize import linprog
from scipy.sparse import diags, eye, hstack

MODES = ("baseline", "pv", "solar", "scheduled", "adaptive", "optimised")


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


def optimise(lower, upper, price, capacity, buy=None):
    # Choose stored-energy change q and end-of-step energy s.
    n = len(price)
    diff = diags([np.ones(n), -np.ones(n - 1)], [0, -1], shape=(n, n))
    bounds = np.vstack((np.column_stack([lower, upper]), np.tile([0, capacity], (n, 1))))
    bounds[-1, 1] = 0
    # At cheap times discharge can also serve demand (e.g. solar carried
    # into the night). The convex buy/sell spread precludes simultaneous use.
    if buy is None:
        buy = price
    flexible = np.flatnonzero((lower < 0) & (upper > 0))
    extra = eye(n, format="csr")[:, flexible]
    bounds = np.vstack((bounds, np.column_stack([np.zeros(len(flexible)), upper[flexible]])))
    bounds[flexible, 1] = 0
    result = linprog(
        np.r_[price, np.zeros(n), buy[flexible]],
        A_eq=hstack([-eye(n), diff, -extra], format="csr"),
        b_eq=np.zeros(n),
        bounds=bounds,
        method="highs",
    )
    if not result.success:
        raise RuntimeError("Storage optimisation failed")
    delta = result.x[:n].copy()
    if len(flexible):
        delta[flexible] += result.x[2 * n :]
    return delta


def targets(cheap, lower, solar, usable):
    """Learn the required opening SOC from the last seven completed days."""
    starts = np.flatnonzero(cheap & ~np.r_[False, cheap[:-1]])
    targets = np.zeros(len(cheap))
    past = []
    for i, left in enumerate(starts):
        right = starts[i + 1] if i + 1 < len(starts) else len(cheap)
        targets[left:right] = np.mean(past[-7:]) if past else usable / 2
        # Extra night energy is useful up to the largest pre-recharge
        # shortfall. Work backwards to account for midday saturation.
        required = 0.0
        for q in (lower[left:right] + solar[left:right])[::-1]:
            required = min(usable, max(0.0, required - q))
        past.append(required)
    return targets


def close_cycle(delta):
    # Remove only charges never consumed, latest first. The running minimum
    # from the right is exactly the amount that can safely be removed.
    stored = delta.cumsum()
    surplus = np.minimum.accumulate(stored[::-1])[::-1]
    return np.diff(stored - surplus, prepend=0.0)


def dispatch(load, pv, cheap, price, c, mode, *, cyclic=True):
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
    standby = 0.0 if mode == "baseline" else c.get("pv_standby_w", 0.0)
    if cap:
        standby += c.get("battery_standby_w", 0.0)
    if not np.isfinite(standby) or standby < 0:
        raise ValueError("Invalid standby")
    auxiliary = np.full(len(load), standby / 2000)
    demand = load + auxiliary
    available = pv if mode != "baseline" else np.zeros_like(pv)
    direct = np.minimum(np.minimum(available, limit), demand)
    excess = available - direct
    room = limit - direct
    usable = cap * (c["max_soc"] - c["min_soc"])
    delta = np.zeros(len(load))
    if usable > 0:
        grid_slot = cheap & (mode in ("scheduled", "adaptive", "optimised")) & (excess <= 0)
        if mode in ("adaptive", "optimised") and price.min() >= price.max() * c["round_trip"]:
            grid_slot[:] = False
        charge = np.minimum(room, c["charge_kw"] * 0.5)
        upper = np.where(grid_slot, charge, np.minimum(charge, excess)) * eta
        lower = -np.minimum(np.minimum(room, c["discharge_kw"] * 0.5), demand - direct) / eta
        if mode == "optimised":
            # Tiny throughput penalty breaks ties without rewarding spilled energy.
            buy = np.where(grid_slot, price / eta, 1e-7)
            marginal = np.where(lower < 0, price * eta - 1e-7, buy)
            delta = optimise(lower, upper, marginal, usable, buy)
        else:
            lower[grid_slot] = 0
            adaptive = mode == "adaptive" and grid_slot.any()
            if adaptive:
                target = targets(cheap, lower, np.minimum(charge, excess) * eta, usable)
            stored = 0.0
            for i, q in enumerate(upper + lower):
                if adaptive and grid_slot[i]:
                    q = min(q, max(0.0, target[i] - stored))
                new = min(usable, max(0.0, stored + q))
                delta[i] = new - stored
                stored = new
    if cyclic and mode != "optimised":
        delta = close_cycle(delta)
    soc = cap * c["min_soc"] + np.cumsum(delta)
    charged = np.maximum(delta, 0) / eta
    from_pv = np.minimum(charged, excess)
    grid_charge = charged - from_pv
    discharged = np.maximum(-delta, 0) * eta
    imported = demand - direct - discharged + grid_charge
    curtailed = excess - from_pv
    tol = 1e-7
    if (
        min(imported.min(), curtailed.min(), grid_charge.min(), soc.min() - cap * c["min_soc"])
        < -tol
        or soc.max() > cap * c["max_soc"] + tol
        or (cyclic and abs(soc[-1] - cap * c["min_soc"]) > tol)
        or charged.max() > c["charge_kw"] / 2 + tol
        or discharged.max() > c["discharge_kw"] / 2 + tol
        or (direct + charged + discharged).max() > limit + tol
        or not np.allclose(
            imported + available + discharged, demand + charged + curtailed, atol=tol, rtol=0
        )
    ):
        raise RuntimeError("Infeasible dispatch")
    return pd.DataFrame(
        dict(
            load=load,
            auxiliary=auxiliary,
            pv=available,
            direct=direct,
            pv_charge=from_pv,
            grid_charge=grid_charge,
            discharge=discharged,
            soc=soc,
            loss=charged - discharged - delta,
            curtailed=curtailed,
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
