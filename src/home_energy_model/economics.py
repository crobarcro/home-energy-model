"""Real cash flows, equivalent nominal series and marginal storage value."""

import numpy as np
import pandas as pd

from .battery import MODES, dispatch, rates, summarise
from .demand import anchor


def metrics(real, c):
    cash = np.asarray(real, dtype=float)
    time = np.arange(len(cash))
    present = cash / (1 + c["real_discount"]) ** time

    def sustained(x):
        negative = np.flatnonzero(x.cumsum() < -1e-8)
        return int(negative[-1] + 1) if len(negative) and negative[-1] < len(x) - 1 else None

    # Only report a unique economically meaningful real root.
    roots = np.polynomial.polynomial.polyroots(cash)
    valid = [1 / z.real - 1 for z in roots if abs(z.imag) < 1e-8 and z.real > 0]
    return dict(
        simple=-cash[0] / cash[1] if cash[1] > 0 else None,
        payback=sustained(cash),
        discounted=sustained(present),
        npv=present.sum(),
        break_even_cost=present[1:].sum(),
        irr=valid[0] if len(valid) == 1 else None,
        cumulative=cash.cumsum().tolist(),
        real=cash.tolist(),
        nominal=(cash * (1 + c["inflation"]) ** time).tolist(),
    )


def project(c, mode, savings, incremental=False):
    battery = mode in MODES[2:]
    capex = c["capital_gbp"] if battery else c["pv_only_gbp"]
    if incremental:
        capex -= c["pv_only_gbp"]
    real = [-capex]
    for y, s in enumerate(savings):
        cost = 0 if incremental else c["maintenance_gbp"]
        if not incremental and y + 1 < len(savings) and (y + 1) % c["inverter_life"] == 0:
            cost += c["inverter_replacement_gbp"]
        if battery:
            cost += c["battery_maintenance_gbp"]
            if y + 1 < len(savings) and (y + 1) % c["battery_life"] == 0:
                cost += c["battery_replacement_gbp"]
        real.append(s * (1 + c["real_price_growth"]) ** y - cost)
    return metrics(real, c)


def compare(c, t, index, load, pv, selected=MODES, keep=False):
    cheap, price = rates(index, t)
    days = len(index) / 48
    initial = {}
    records = {}
    streams = {k: [] for k in selected}
    for y in range(c["years"]):
        ycfg = {
            **c,
            "battery_kwh": c["battery_kwh"] * (1 - c["battery_fade"]) ** (y % c["battery_life"]),
        }
        potential = pv * (1 - c["pv_fade"]) ** y
        for mode in selected:
            if y and mode == "baseline":
                continue
            policy = "solar" if mode == "optimised" and price.max() == price.min() else mode
            df = dispatch(load, potential, cheap, price, ycfg, policy)
            totals = summarise(df, ycfg, t, days)
            if not y:
                initial[mode] = totals
                if keep:
                    records[mode] = df
            streams[mode].append(initial["baseline"]["cost_gbp"] - totals["cost_gbp"])
    for mode in selected:
        initial[mode]["saving"] = streams[mode][0]
        if mode == "baseline":
            continue
        initial[mode]["finance"] = project(c, mode, streams[mode])
        if mode in MODES[2:]:
            diff = np.array(streams[mode]) - np.array(streams["pv"])
            initial[mode]["storage"] = project(c, mode, diff, True)
    return initial, records


def sensitivity(c, t, index, load, pv, measured=None):
    if measured is None:
        measured = np.zeros(len(load), bool)
    cases = []
    for label, changes, mult, demand, spread in [
        ("Lower demand", {}, 1, 0.75, 1),
        ("Higher demand", {}, 1, 1.25, 1),
        ("Half battery", {"battery_kwh": c["battery_kwh"] * 0.5}, 1, 1, 1),
        ("Larger battery", {"battery_kwh": c["battery_kwh"] * 1.5}, 1, 1, 1),
        ("15% less PV", {}, 0.85, 1, 1),
        ("Half price spread", {}, 1, 1, 0.5),
    ]:
        tariff = {**t, "night_p": t["day_p"] - spread * (t["day_p"] - t["night_p"])}
        target = load.sum() * demand
        if demand != 1 and (measured.all() or target < load[measured].sum()):
            cases.append(
                dict(case=f"{label} (inconsistent target)", **{mode: None for mode in MODES[1:]})
            )
            continue
        scenario = anchor(load, measured, target)
        first, _ = compare({**c, **changes, "years": 1}, tariff, index, scenario, pv * mult)
        cases.append(dict(case=label, **{mode: first[mode]["saving"] for mode in MODES[1:]}))
    return pd.DataFrame(cases)


def alternatives(c, metrics_base):
    # Reprice the very same physical savings for other real price paths.
    records = []
    for label, updates in [
        ("Central", {}),
        ("Cost +20%", dict(capital_gbp=c["capital_gbp"] * 1.2)),
        ("Cost -20%", dict(capital_gbp=c["capital_gbp"] * 0.8)),
        ("Real prices -2%/yr", dict(real_price_growth=-0.02)),
        ("Real prices +2%/yr", dict(real_price_growth=0.02)),
        ("Real discount 7%", dict(real_discount=0.07)),
    ]:
        row = {"case": label}
        for mode, f in metrics_base.items():
            if mode == "baseline":
                continue
            y = np.arange(c["years"])
            costs = np.array(project(c, mode, np.zeros(len(y)))["real"][1:])
            physical = (np.array(f["finance"]["real"][1:]) - costs) / (
                1 + c["real_price_growth"]
            ) ** y
            row[mode] = project({**c, **updates}, mode, physical)["npv"]
        records.append(row)
    return pd.DataFrame(records)
