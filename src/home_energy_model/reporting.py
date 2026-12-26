"""Build self-contained HTML and machine-readable, private audit files."""

import hashlib
import json
from html import escape
from pathlib import Path

from .battery import MODES
from .demand import coverage, coverage_note, profile
from .economics import alternatives, compare, sensitivity
from .solar import generation

LABELS = dict(
    zip(
        MODES,
        ["Grid only", "PV alone", "Solar charging", "Night timer", "Adaptive", "Perfect foresight"],
    )
)
STYLE = """
*{box-sizing:border-box}
body{font:16px/1.55 system-ui,sans-serif;color:#173947;background:#f3f5f3;margin:auto;max-width:1100px;padding:3vw}
header,section{padding:clamp(16px,3vw,36px);background:white;margin:20px 0;border-radius:14px}
header{background:#103642;color:#fff}header p{color:#def4ea}
h1,h2,h3{letter-spacing:-.025em;line-height:1.18}h1{font-size:clamp(32px,4vw,54px);margin:12px 0}
h2{font-size:30px;margin:0 0 12px}h3{margin:30px 0 10px}
small{font-weight:700;letter-spacing:.1em;color:#a8ead7}p{max-width:84ch}
div{overflow:auto}table{font-size:14px;width:100%;border-collapse:collapse;white-space:nowrap;font-variant-numeric:tabular-nums}
th,td{border-bottom:1px solid #dce5e4;padding:9px 7px;text-align:right}
th:first-child,td:first-child{text-align:left}th{background:#edf4f2}svg{width:100%;min-width:550px}
strong{color:#00695f}.key{display:inline-block;margin-right:18px;font-size:14px}
aside{background:#fff4d5;padding:12px 16px;border-left:4px solid #e6ae32}summary{cursor:pointer;font-weight:bold}
@media print{body{padding:0;background:white}section{padding:7px}h3, h2{break-after:avoid}table,svg{break-inside:avoid}header{color:black;background:white}header p,small{color:black}}
"""


def fmt(n, places=0):
    return "—" if n is None or n != n else f"{n:,.{places}f}"


def table(cols, rows):
    def row(items, tag):
        return "<tr>" + "".join(f"<{tag}>{escape(str(x))}</{tag}>" for x in items) + "</tr>"

    return "<div><table>" + row(cols, "th") + "".join(row(r, "td") for r in rows) + "</table></div>"


def line(series, left, right, unit):
    colors = ["#006b65", "#cc6900", "#5947aa", "#19689c", "#ab2645"]
    low = min(0, min(min(x) for x in series.values()))
    high = max(0, max(max(x) for x in series.values()))

    def y(v):
        return 173 - (v - low) * 145 / max(high - low, 1e-9)

    body = '<div><svg viewBox="0 0 900 215" role="img" aria-label="' + escape(unit) + '">'
    for v in sorted({low, high, 0, (low + high) / 2}):
        if v and abs(y(v) - y(0)) < 15:
            continue
        body += f'<path d="M78 {y(v)}H880" stroke="#cbdad7"/><text x="70" y="{y(v) + 5}" text-anchor="end">{fmt(v, 2 if high < 10 else 0)}</text>'
    keys = ""
    for (name, data), color in zip(series.items(), colors):
        points = " ".join(
            f"{78 + 802 * i / max(1, len(data) - 1):.1f},{y(v):.2f}" for i, v in enumerate(data)
        )
        body += f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="2.2"/>'
        keys += f'<span class="key" style="color:{color}">● {escape(name)}</span>'
    return (
        body
        + f'<text x="78" y="202">{left}</text><text x="880" y="202" text-anchor="end">{right}</text></svg></div>'
        + keys
        + escape(unit)
    )


def scenario(name, t, initial, frames, index, c, sens, variants):
    savings = initial["solar"]["saving"]
    timer = initial["scheduled"]["saving"] - savings
    best = initial["optimised"]["saving"] - savings
    html = f"""<section><h2>{escape(name)}</h2><p>{t["day_p"]:.2f}p/kWh day · {t["night_p"]:.2f}p/kWh {escape(t["start"])}–{escape(t["end"])} local · {t["standing_p"]:.2f}p/day</p>
    <p>PV and solar charging save <strong>£{savings:,.0f}</strong> in year one. A full overnight charge changes that by <strong>£{timer:+,.0f}</strong>. Perfect foresight changes it by <strong>£{best:+,.0f}</strong>.</p>"""
    rows = []
    for k, v in initial.items():
        f = v.get("finance", {})
        rows.append(
            [
                LABELS[k],
                fmt(v["cost_gbp"]),
                fmt(v["saving"]),
                fmt(f.get("simple"), 1),
                fmt(f.get("payback")),
                fmt(f.get("discounted")),
                fmt(f.get("npv")),
                fmt(f["irr"] * 100, 1) if f.get("irr") is not None else "—",
                fmt(v.get("storage", {}).get("npv")),
            ]
        )
    html += table(
        [
            "Policy",
            "Bill £",
            "Saved £",
            "Simple yr",
            "Sustained yr",
            "Disc. yr",
            "NPV £",
            "IRR %",
            "Battery NPV £",
        ],
        rows,
    )
    html += "<p>Bill savings compare with grid only on this tariff. Simple payback uses first-year savings after upkeep. Discounted payback is the first year after which cumulative discounted cash stays non-negative. A dash indicates no recovery, no unique IRR or an inapplicable measure.</p>"
    html += "<h3>Year one energy balance</h3>" + table(
        [
            "kWh except cycles",
            "Direct PV",
            "PV in",
            "Grid in",
            "Out",
            "Lost",
            "Curtailed",
            "Day grid",
            "Night grid",
            "Cycles",
        ],
        [
            [LABELS[k]]
            + [
                fmt(v[x])
                for x in (
                    "direct",
                    "pv_charge",
                    "grid_charge",
                    "discharge",
                    "loss",
                    "curtailed",
                    "day",
                    "night",
                    "cycles",
                )
            ]
            for k, v in initial.items()
        ],
    )
    html += "<p>In and out refer to battery flows. Grid imports include charging. Losses cover battery conversion. Curtailed energy includes inverter clipping. All policies export zero.</p>"
    html += "<h3>Cumulative cash after costs</h3>" + line(
        {LABELS[k]: initial[k]["finance"]["cumulative"] for k in MODES[1:]},
        "Purchase",
        f"Year {c['years']}",
        "Real £",
    )
    local = index.tz_convert("Europe/London")
    for month in [1, 6]:
        mask = (local.month == month) & (local.day == 15)
        if not mask.any():
            continue
        f = frames["optimised"][mask]
        html += f"<h3>{local[mask][0]:%d %B} · perfect foresight, half-hourly</h3>" + line(
            {"Demand": f.load, "Solar available": f.pv, "Grid": f.grid, "Battery stored": f.soc},
            "00:00",
            "23:30",
            "kWh per interval or stored",
        )
    html += "<h3>Annual bill savings · £</h3>" + table(
        ["Sensitivity"] + list(LABELS.values())[1:],
        [[r[0]] + [fmt(v) for v in r[1:]] for r in sens.itertuples(index=False, name=None)],
    )
    html += "<p>Demand changes by ±25%. Storage capacity changes by ±50% at constant power. The spread test raises the night rate halfway to the day rate. Energy sensitivities hold capital cost fixed.</p>"
    html += "<h3>Net present value · £</h3>" + table(
        ["Scenario"] + list(LABELS.values())[1:],
        [[r[0]] + [fmt(v) for v in r[1:]] for r in variants.itertuples(index=False, name=None)],
    )
    return (
        html
        + "<p>Capital sensitivities apply to the combined system. Battery NPV above is incremental to PV alone.</p></section>"
    )


def render(c, all_results, sections, daily, monthly, info, weather, digest):
    count, n = info["measured_intervals"], info["total_intervals"]
    note = f"<aside>{escape(coverage_note(info))}</aside>" if count else ""
    source = (
        f"{count:,} measured intervals and {n - count:,} estimated intervals"
        if count
        else "Synthetic demand throughout"
    )
    title = "Solar and storage under zero export"
    html = f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{title}</title><style>{STYLE}</style><header><small>EDINBURGH · {c["year"]} REPLAY · {c["years"]} YEARS</small>
    <h1>{title}</h1><p>{c["panels"]} × {c["watts"]} W · {c["battery_kwh"]} kWh storage · {c["inverter_kw"]} kW inverter · £{c["capital_gbp"]:,.0f} initial cost</p>
    <p>{source}. {"Cached hourly weather" if weather else "Synthetic weather using pvlib reference days"}. All generation is simulated.</p></header>
    {note}
    <aside>Illustrative investment scenarios. Check tariff eligibility, equipment quotes and actual demand before purchase. Go requires an EV charged at home. Adaptive charging uses the last seven days. Perfect foresight is an upper bound.</aside>
    <section><h2>Household and solar</h2><p>Annual consumption <strong>{daily.load.sum():,.0f} kWh</strong> · potential generation <strong>{daily.pv.sum():,.0f} kWh</strong></p>"""
    html += line({"Demand": daily.load, "Solar": daily.pv}, "January", "December", "kWh/day")
    html += table(
        ["Month", "Demand kWh", "PV kWh", "Direct PV kWh", "Curtailed with solar charging kWh"],
        [[m] + [fmt(v) for v in row] for m, row in monthly.iterrows()],
    )
    first = next(iter(all_results))
    baseline = all_results[first]["baseline"]["cost_gbp"]
    html += f"<h3>Changing tariff as well as equipment</h3><p>The table compares every bill with staying on {escape(first)} without equipment. Negative values mean a higher bill.</p>"
    html += table(
        ["Savings £"] + list(LABELS.values()),
        [[k] + [fmt(baseline - f[m]["cost_gbp"]) for m in MODES] for k, f in all_results.items()],
    )
    html += "</section>" + "".join(sections)
    html += f"""<section><h2>What drives the result</h2><p>Real discount {c["real_discount"]:.1%}, inflation {c["inflation"]:.1%}, real electricity trend {c["real_price_growth"]:.1%}. PV loses {c["pv_fade"]:.1%} a year and the battery loses {c["battery_fade"]:.1%} of capacity a year. The model repeats the weather and load year, recalculating dispatch as equipment ages.</p>
    <p>PV alone costs £{c["pv_only_gbp"]:,}. Annual upkeep is £{c["maintenance_gbp"]} plus £{c["battery_maintenance_gbp"]} with storage. The inverter costs £{c["inverter_replacement_gbp"]} every {c["inverter_life"]} years and the battery £{c["battery_replacement_gbp"]} every {c["battery_life"]} years. No residual value.</p>
    <p>Example rates use December 2026 South Scotland snapshots from <a href="https://octospy.co.uk/flexible-rates/">Flexible</a> and <a href="https://kilowatts.uk/home-energy-tariffs/octopus-energy-octopus-go/">Go</a>. Replace with a current quote. Assumed standby is {c.get("pv_standby_w", 0)} W for PV plus {c.get("battery_standby_w", 0)} W with storage. Check conversion efficiency and standby draw.</p>
    <p>Input fingerprint · {digest[:16]}</p></section></html>"""
    return html


def run(c, tariffs, out, measurements=None, weather=None):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    index, load, measured = profile(c, measurements)
    info = coverage(index, measured, load)
    info.update(
        mode=c.get("demand_mode", "anchored"),
        annual_kwh=float(load.sum()),
        estimated_kwh=float(load[~measured].sum()),
    )
    if info["measured_intervals"]:
        print(coverage_note(info))
    pv = generation(c, index, weather)
    config = json.dumps(dict(site=c, tariffs=tariffs), sort_keys=True)
    digest = hashlib.sha256(
        config.encode() + load.tobytes() + pv.tobytes() + measured.tobytes()
    ).hexdigest()
    all_results = {}
    sections = []
    for j, (name, t) in enumerate(tariffs.items()):
        initial, frames = compare(c, t, index, load, pv, keep=True)
        all_results[name] = initial
        sens = sensitivity(c, t, index, load, pv, measured)
        variants = alternatives(c, initial)
        sections.append(scenario(name, t, initial, frames, index, c, sens, variants))
        for mode, frame in frames.items():
            frame.index = index
            frame["measured_load"] = measured
            frame.to_csv(out / f"{j}-{mode}.csv", index_label="utc", float_format="%.8f")
        if j == 0:
            local = frames["solar"][["load", "pv", "direct", "curtailed"]].tz_convert(
                "Europe/London"
            )
            daily = local.resample("D").sum()
            monthly = daily.groupby(daily.index.strftime("%Y-%m")).sum()
            daily.to_csv(out / "daily.csv")
            monthly.to_csv(out / "monthly.csv")
    report = render(c, all_results, sections, daily, monthly, info, weather, digest)
    (out / "index.html").write_text(report, encoding="utf-8")
    (out / "results.json").write_text(
        json.dumps(
            dict(inputs=json.loads(config), fingerprint=digest, coverage=info, results=all_results),
            indent=2,
            allow_nan=False,
        )
    )
    return all_results
