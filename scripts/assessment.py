"""Private 2026 purchase appraisal. Run from checkout after an explicit import."""

import argparse
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from home_energy_model import demand, economics, octopus, solar, tariff_audit
from home_energy_model.battery import MODES
from home_energy_model.reporting import LABELS, STYLE, fmt, line, table

FLAT = dict(day_p=26.106, night_p=26.106, standing_p=60.686, start="00:30", end="07:30")
DUAL = dict(FLAT, day_p=31.8335, night_p=14.8403, standing_p=61.2096)
TARIFFS = {
    "Flexible": FLAT,
    "Economy 7 · conditional": DUAL,
    "Go · EV required": dict(FLAT, day_p=33.4512, night_p=9.4, standing_p=61.4414, end="05:30"),
}
BASIC = ("baseline", "pv", "solar")


def audit(readings, folder):
    start, end = min(readings), max(readings) + octopus.STEP
    results = {}
    for name, product in [
        ("Flexible", "VAR-22-11-01"),
        ("Agile", "AGILE-24-10-01"),
        ("Go", "GO-VAR-22-10-14"),
    ]:
        prices, standing = [
            tariff_audit.snapshot(folder, product, k, start, end)
            for k in ("standard-unit-rates", "standing-charges")
        ]
        units = tariff_audit.intervals(prices, start, end, half_hourly=name == "Agile")
        fixed = tariff_audit.intervals(standing, start, end)
        results[name] = tariff_audit.bill(readings, units, fixed)
        results[name]["price_records"] = len(prices)
    return results


def run(site, readings, weather):
    c = dict(site, demand_mode="calibrated", pv_standby_w=3, battery_standby_w=15)
    idx, x, mask = demand.profile(c, readings)
    c["annual_kwh"] = float(x.sum())
    profiles = {}
    for path in weather:
        raw = json.loads(path.read_bytes())
        year = int(raw.get("year") or raw["outputs"]["hourly"][0]["time"][:4])
        if raw.get("provider") not in (None, "Open-Meteo ERA5"):
            raise ValueError("Unsupported weather provider")
        profiles[f"{raw.get('provider', 'PVGIS ERA5')} {year}"] = solar.generation(c, idx, path)
    if not profiles:
        reference = solar.generation(c, idx)
        profiles["Synthetic · 845 kWh/kWp"] = reference * (
            c["panels"] * c["watts"] / 1000 * 845 / reference.sum()
        )
    years = sorted(profiles, key=lambda k: profiles[k].sum())
    key = years[len(years) // 2]
    pv = profiles[key]

    def model(assumptions=c, tariff=FLAT, load=x, gen=pv, modes=BASIC):
        return economics.compare(assumptions, tariff, idx, load, gen, selected=modes)[0]

    main = {label: model(tariff=t, modes=MODES) for label, t in TARIFFS.items()}
    base = main["Flexible"]
    estimates = [demand.profile(dict(c, season_strength=k), readings)[1].sum() for k in (0, 1, 2)]
    cases = {"Central": base}
    params = {}
    for label, kwh, solar_factor, overrides in [
        (
            "Conservative",
            3500,
            0.88,
            dict(
                round_trip=0.85,
                pv_standby_w=6,
                battery_standby_w=30,
                pv_fade=0.008,
                battery_fade=0.03,
                battery_life=10,
                inverter_life=10,
                battery_replacement_gbp=1400,
                inverter_replacement_gbp=900,
                maintenance_gbp=50,
                battery_maintenance_gbp=20,
                real_price_growth=-0.02,
                real_discount=0.06,
            ),
        ),
        (
            "Optimistic",
            5200,
            1.08,
            dict(
                round_trip=0.93,
                pv_standby_w=1,
                battery_standby_w=7,
                pv_fade=0.003,
                battery_fade=0.015,
                battery_life=15,
                inverter_life=15,
                battery_replacement_gbp=900,
                inverter_replacement_gbp=600,
                maintenance_gbp=25,
                battery_maintenance_gbp=5,
                real_price_growth=0.02,
                real_discount=0.03,
            ),
        ),
    ]:
        params[label] = dict(c, **overrides, demand_mode="anchored", annual_kwh=kwh)
        cases[label] = model(params[label], load=demand.anchor(x, mask, kwh), gen=pv * solar_factor)
    changes = {}
    for name, p in profiles.items():
        changes[name] = model(gen=p)
    for kwh in (3000, 3500, 4000, 5000, 5200):
        changes[f"{kwh:,} kWh target"] = model(load=demand.anchor(x, mask, kwh))
    for name, kw in [
        ("2.55 kWh battery", dict(battery_kwh=2.55)),
        ("7.65 kWh battery", dict(battery_kwh=7.65)),
        ("2 kW inverter", dict(inverter_kw=2)),
        ("3 kW inverter", dict(inverter_kw=3)),
        ("5 kW inverter", dict(inverter_kw=5)),
        ("No standby", dict(pv_standby_w=0, battery_standby_w=0)),
        ("Lossless battery", dict(round_trip=1)),
        ("30 W storage overhead", dict(battery_standby_w=30)),
        ("Earlier battery renewal", dict(battery_life=10)),
        ("7% real discount", dict(real_discount=0.07)),
    ]:
        changes[name] = model(dict(c, **kw))
    for name, factor in [
        ("10% shading", 0.90),
        ("Inverter 94%", 0.94 / 0.96),
        ("System losses 15%", 0.85 / 0.90),
    ]:
        changes[name] = model(gen=pv * factor)
    for name, rate, standing in [
        ("Jan Flexible snapshot", 32.5659, 60.3068),
        ("12-month fix snapshot", 30.0747, 60.686),
    ]:
        changes[name] = model(tariff=dict(FLAT, day_p=rate, night_p=rate, standing_p=standing))
    for name, changeset in [
        ("Half spread", dict(night_p=(DUAL["day_p"] + DUAL["night_p"]) / 2)),
        ("01:00–08:00", dict(start="01:00", end="08:00")),
    ]:
        changes["E7 · " + name] = model(tariff=dict(DUAL, **changeset), modes=BASIC + ("adaptive",))
    # Hold daily energy fixed and concentrate generation into fewer intervals.
    # This is a shape stress, not a meteorological time series.
    cloudy = pv.reshape(-1, 48) * np.random.default_rng(124).choice([0.25, 1.75], size=(365, 48))
    daily = cloudy.sum(axis=1)
    cloudy *= np.divide(
        pv.reshape(-1, 48).sum(axis=1), daily, out=np.zeros_like(daily), where=daily > 0
    )[:, None]
    changes["Intermittent PV · same daily kWh"] = model(gen=cloudy.ravel())
    for label, r in cases.items():
        cfg = params.get(label, c)
        t = cfg["battery_life"]
        pv_cash = np.array(r["pv"]["finance"]["real"])
        cash = np.array(r["solar"]["finance"]["real"])
        cash[t] += cfg["battery_replacement_gbp"]
        cash[t + 1 :] = pv_cash[t + 1 :]
        r["solar"]["retire"] = economics.metrics(cash, cfg)
    # Isolate the effect of which winter week happens to be available.
    weeks = []
    observed = pd.Series(readings).sort_index()
    for offset in range(0, len(observed) - 7 * 48 + 1, 48):
        sample = observed.iloc[offset : offset + 7 * 48].to_dict()
        weeks.append(demand.profile(c, sample)[1].sum())
    sampling = []
    for seed in range(20):
        v = demand.profile(dict(c, seed=seed), readings)[1]
        sample = model(dict(c, years=1), load=v)
        sampling.append([sample[k]["saving"] for k in ("pv", "solar")])
    results = dict(
        site=c,
        tariffs=TARIFFS,
        model_year=key,
        seasonal=estimates,
        main=main,
        assumptions=params,
        cases=cases,
        sensitivity=changes,
        sampling=sampling,
        weekly_estimates=weeks,
    )
    return idx, x, mask, pv, results


def money(n):
    return ("−" if n < 0 else "") + f"£{abs(n):,.0f}"


def finance_rows(cases):
    rows = []
    for name, r in cases.items():
        for label, mode, measure in [
            ("PV", "pv", "finance"),
            ("Both", "solar", "finance"),
            ("Storage increment", "solar", "storage"),
        ]:
            f = r[mode][measure]
            s = r[mode]["saving"] - (r["pv"]["saving"] if measure == "storage" else 0)
            rows.append(
                [
                    name + " · " + label,
                    money(s),
                    money(f["real"][1]),
                    fmt(f["simple"], 1),
                    fmt(f["payback"]),
                    fmt(f["discounted"]),
                    money(f["npv"]),
                    f"{f['irr']:.1%}" if f["irr"] is not None else "—",
                    money(f["break_even_cost"]),
                ]
            )
    return table(
        [
            "Scenario",
            "Saved",
            "Net Y1",
            "Simple yr",
            "Sustained",
            "Discounted",
            "NPV",
            "IRR",
            "Max cost",
        ],
        rows,
    )


def usage(idx, x, mask, pv):
    local = idx.tz_convert("Europe/London")
    v = pd.Series(x[mask], index=local[mask])
    daily = v.resample("D").sum()
    w = daily.index.weekday >= 5
    overnight = v[v.index.hour < 6]
    hours = local[mask].hour
    rows = []
    for a, b in [(0, 6), (6, 9), (9, 16), (16, 22), (22, 24)]:
        temp = v[(hours >= a) & (hours < b)]
        rows.append(
            [
                f"{a:02}:00–{b:02}:00",
                fmt(temp.sum() / len(daily), 2),
                fmt(2000 * temp.mean()),
                fmt(2000 * temp.median()),
            ]
        )
    html = f"""<section><h2>What the meter shows</h2>
    <p>From {v.index.min():%d %B} to {v.index.max():%d %B %Y}, {len(v):,} half-hours span {len(daily)} complete local days.
    Total <strong>{v.sum():.2f} kWh</strong>, averaging {daily.mean():.1f} kWh/day. Weekdays averaged {daily[~w].mean():.1f} and weekends {daily[w].mean():.1f}.
    The lightest day used {daily.min():.1f} and the heaviest {daily.max():.1f} kWh.</p>
    <p>Median midnight to 06:00 load was {2000 * overnight.median():.0f} W. The 10th percentile of {2000 * overnight.quantile(0.1):.0f} W is a useful proxy for background load. Averages include intermittent appliances.</p>"""
    html += table(["Local hours", "kWh/day", "Mean W", "Median W"], rows)
    html += f"""<p>During these days, {np.minimum(x[mask], pv[mask]).sum():.0f} kWh of actual demand overlaps modelled PV output at half-hour resolution. That leaves {(x[mask] - pv[mask]).clip(0).sum():.0f} kWh of demand after direct solar. Available surplus, timing and losses restrict what a battery can displace.</p>"""
    html += line(
        {"Daily import": daily}, f"{daily.index[0]:%d %b}", f"{daily.index[-1]:%d %b}", "kWh"
    )
    weeks = daily.resample("W-SUN")
    html += table(
        ["Week starting", "Days present", "Recorded kWh", "kWh/day"],
        [
            [
                (end - pd.Timedelta(days=6)).strftime("%d %b"),
                len(group),
                fmt(group.sum(), 2),
                fmt(group.mean(), 2),
            ]
            for end, group in weeks
        ],
    )
    html += (
        "<details><summary>Daily records</summary>"
        + table(
            ["Date", "kWh"], [[day.strftime("%a %d %b"), fmt(val, 3)] for day, val in daily.items()]
        )
        + "</details>"
    )
    html += f"""<p>Octopus electricity import API, kWh, validated 30-minute ends, UTC storage and Europe/London display. {int((v == 0).sum())} genuine numeric zeros. No gaps within this period. Data outside the period are excluded here. The endpoint supplies no individual actual/estimated marker, so “recorded” means supplier-returned. The configured meter pair authenticated and the distribution area matches South Scotland. Verify the serial and opening reading against the bill, particularly on installation day.</p></section>"""
    return html


def policies(main):
    flat = main["Flexible"]["baseline"]["cost_gbp"]
    html = """<section><h2>Overnight charging and switching</h2>
    <p>Each matched saving compares with grid only on the same tariff. The last column includes switching from Flexible grid only. Every bill includes its own daily standing charge. All values are annual, in year one.</p>"""
    for name, r in main.items():
        t = TARIFFS[name]
        html += f"""<h3>{name}</h3><p>{t["day_p"]:.3f}p/kWh day · {t["night_p"]:.3f}p/kWh {t["start"]}–{t["end"]} UK time · {t["standing_p"]:.3f}p/day</p>"""
        rows = []
        for mode, v in r.items():
            battery = mode in MODES[2:]
            rows.append(
                [
                    LABELS[mode],
                    money(v["cost_gbp"]),
                    money(v["saving"]),
                    money(v["saving"] - r["solar"]["saving"]) if battery else "—",
                    fmt(v["grid_charge"]),
                    fmt(v["curtailed"]),
                    money(flat - v["cost_gbp"]),
                ]
            )
        html += table(
            [
                "Dispatch",
                "Bill",
                "Matched saving",
                "vs solar charge",
                "Grid to store kWh",
                "Curtailed kWh",
                "vs Flexible",
            ],
            rows,
        )
        html += (
            "<details><summary>Matched 25-year returns and conversions</summary>"
            + table(
                [
                    "Dispatch",
                    "Battery out kWh",
                    "Lost kWh",
                    "Net Y1",
                    "Simple yr",
                    "Sustained",
                    "Discounted",
                    "NPV",
                    "Battery NPV",
                ],
                [
                    [
                        LABELS[k],
                        fmt(v["discharge"]),
                        fmt(v["loss"]),
                        money(v["finance"]["real"][1]),
                        fmt(v["finance"]["simple"], 1),
                        fmt(v["finance"]["payback"]),
                        fmt(v["finance"]["discounted"]),
                        money(v["finance"]["npv"]),
                        money(v["storage"]["npv"]) if "storage" in v else "—",
                    ]
                    for k, v in r.items()
                    if k != "baseline"
                ],
            )
            + "</details>"
        )
    e7 = main["Economy 7 · conditional"]
    html += f"""<p>On Economy 7, adaptive charging improves on solar charging by {money(e7["adaptive"]["saving"] - e7["solar"]["saving"])}. Grid alone costs {money(e7["baseline"]["cost_gbp"] - flat)} more than Flexible. After both switching and charging, the advantage over Flexible with solar charging is {money(main["Flexible"]["solar"]["cost_gbp"] - e7["adaptive"]["cost_gbp"])}.</p>
    <p>The timer fills whenever possible. Adaptive charging targets the average energy needed at the start of the last seven completed day cycles, starting half full as a target. It skips uneconomic spreads. It uses past import needs and solar surplus, with no weather forecast. Perfect foresight uses HiGHS with the whole year known and the same charging windows. All start and finish at reserve, reversing unused terminal charges. Half-hourly limits cannot guarantee instantaneous export control.</p>
    <aside>Economy 7 requires a suitable meter configuration and supplier agreement. Its seven-hour window is assumed. Confirm the register schedule, including BST. Go requires home EV charging. No EV load, smart charging bonuses or export income are included. Cosy heating eligibility and Flux export arrangements are unconfirmed. The December rates are comparisons, not guaranteed contracts.</aside></section>"""
    return html


def render(idx, x, mask, pv, r):
    central = r["main"]["Flexible"]
    p, b = central["pv"], central["solar"]
    f, store = b["finance"], b["storage"]
    sens = r["sensitivity"]
    case = r["cases"]
    synthetic = r["model_year"].startswith("Synthetic")
    status = (
        "Historical weather unavailable. Solar production uses synthetic reference days scaled to an assumed yield."
        if synthetic
        else "Generation is simulated with cached weather. The middle year by total output supplies the central case."
    )
    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Edinburgh | The case for six solar panels</title><style>{STYLE}
    a{{color:#075962}} summary{{margin:18px 0}} header strong{{color:#a8ead7}}
    .stats{{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:1rem}}
    .stats b{{font-size:1.8em;display:block}}td:first-child{{white-space:normal;min-width:110px}}
    @media print{{details>*{{display:block!important}}table{{font-size:10px}}td,th{{padding:4px}}}}
    </style></head><body><header><small>PRIVATE · EDINBURGH · 26 DEC 2026</small>
    <h1>The case for six solar panels</h1>
    <p>2.73 kWp south at 24.8° · 5.1 kWh LFP · 3.6 kW hybrid · zero export · £3,500 DIY assumption</p>
    <div class="stats"><span><b>{x.sum():,.0f} kWh</b>estimated annual use</span>
    <span><b>{pv.sum():,.0f} kWh</b>potential PV output</span>
    <span><b>{money(b["saving"])}</b>first-year bill saving</span>
    <span><b>{fmt(f["simple"], 1)} years</b>simple recovery</span></div>
    <p>{status} The central tariff is Flexible at 26.106p/kWh, with no earnings from surplus.</p></header>
    <aside><b>Get separate PV and battery quotes before ordering.</b> The panels make the stronger stand-alone case. At the assumed split the battery adds {money(store["npv"])} of present value. Verify standby draw, replacement cover and annual consumption first. A high standby load or shorter service life can erase that margin.</aside>
    <section><h2>What cuts the bill</h2>
    <p>Grid alone costs {money(central["baseline"]["cost_gbp"])} per year. PV reduces that by <strong>{money(p["saving"])}</strong>. Storing surplus adds <strong>{money(b["saving"] - p["saving"])}</strong>. After £45 upkeep, the combined first-year benefit is <strong>{money(f["real"][1])}</strong>. On Flexible, adaptive charging buys no electricity for storage. A nightly fill would reduce savings by {money(b["saving"] - central["scheduled"]["saving"])}.</p>"""
    html += table(
        [
            "Annual kWh",
            "Direct",
            "Into store",
            "Returned",
            "Conversion loss",
            "Auxiliary",
            "Curtailed",
            "Grid avoided",
        ],
        [
            [label]
            + [
                fmt(v[k])
                for k in ("direct", "pv_charge", "discharge", "loss", "auxiliary", "curtailed")
            ]
            + [fmt(x.sum() - v["grid"])]
            for label, v in [("PV alone", p), ("With storage", b)]
        ],
    )
    html += f"""<p>With storage, {b["direct"] + b["pv_charge"]:,.0f} kWh of potential generation is captured. After conversion and auxiliary consumption, imports fall by {x.sum() - b["grid"]:,.0f} kWh ({1 - b["grid"] / x.sum():.0%} of demand). Direct use includes equipment loads. Curtailment is energy never generated under zero export, with no cash credit. Removing standby would increase combined savings by {money(sens["No standby"]["solar"]["saving"] - b["saving"])}. A lossless battery would add {money(sens["Lossless battery"]["solar"]["saving"] - b["saving"])}. These isolated changes overlap.</p>
    <h3>25-year cash flow in today’s pounds</h3>"""
    html += line(
        {
            "PV alone": p["finance"]["cumulative"],
            "Both": f["cumulative"],
            "Extra for storage": store["cumulative"],
        },
        "Purchase",
        "Year 25",
        "£ after costs",
    )
    html += f"""<p>Combined cumulative cash stays positive from year {fmt(f["payback"])}, or year {fmt(f["discounted"])} after discounting. PV alone has a {p["finance"]["irr"]:.1%} real return, compared with {f["irr"]:.1%} combined. The storage premium is assumed to be £1,300. Its break-even ceiling is {money(store["break_even_cost"])} including a future renewal. Retiring it after 13 years and using PV alone thereafter changes whole-system NPV to {money(b["retire"]["npv"])}, assuming free removal and compatible operation.</p></section>"""
    if r.get("snapshot"):
        a = r["snapshot"]
        html += f"""<aside>Supplier snapshot · {a["count"]:,} unique records, {a["duplicates"]} duplicates. The raw response matches the processed import exactly. {a["missing"]} unreported intervals from the configured installation date to the sync cut-off are outside the complete span. They contribute no measured consumption and are estimated separately for the annual replay.</aside>"""
    html += usage(idx, x, mask, pv)
    sample = np.array(r["sampling"])
    html += f"""<section><h2>From winter readings to a year</h2>
    <p>Only {mask.mean():.1%} of half-hours were observed. The other {(~mask).sum():,} intervals contribute an estimated {x[~mask].sum():,.0f} kWh. This is a typical full year of occupancy on the 2026 calendar, including estimates for dates before move-in. It is unrelated to the amount owed for those dates.</p>
    <p>Each weekday has its own mean load after removing the UK SAP Appendix L monthly pattern. I assumed a 90% appliance and 10% lighting mix. I then applied the seasonal weights to the unseen dates and sampled whole matching weekdays for their half-hour shape, preserving all original readings. The result is {x.sum():,.0f} kWh. With twice the seasonal variation it falls to {r["seasonal"][2]:,.0f} kWh. With no seasonal adjustment it rises to {r["seasonal"][0]:,.0f} kWh.</p>
    <p>Re-estimating from each of {len(r["weekly_estimates"])} overlapping seven-day samples gave {min(r["weekly_estimates"]):,.0f}–{max(r["weekly_estimates"]):,.0f} kWh/year. These windows share days and all fall in winter.</p>
    <p>Use <b>3,500–5,200 kWh</b> as a planning range allowing for holiday behaviour and changing occupancy. It is a judgement range, not a confidence interval. Twenty resamplings of day shapes at fixed annual energy gave PV savings of {money(sample[:, 0].min())}–{money(sample[:, 0].max())} and combined savings of {money(sample[:, 1].min())}–{money(sample[:, 1].max())}. Neither test captures seasonal changes in appliance timing, electric heating, or a future EV.</p>
    <h3>Estimated monthly demand and solar potential</h3>"""
    monthly = (
        pd.DataFrame(
            dict(demand=x, potential=pv, measured=np.where(mask, x, 0)),
            index=idx.tz_convert("Europe/London"),
        )
        .resample("MS")
        .sum()
    )
    html += line(
        {
            "Total demand": monthly.demand,
            "Solar potential": monthly.potential,
            "Recorded portion": monthly.measured,
        },
        "January",
        "December",
        "kWh",
    )
    html += f"""<p>Weather basis · {r["model_year"]}. {status} The <a href="https://solarfinder.app/en/location/edinburgh">Edinburgh illustration</a> recorded in the project review gives 808–882 kWh/kWp for other pitches, or 2,206–2,408 kWh here. This is only a plausibility check. The unscaled synthetic fixture gives about 2,431 kWh. The fallback uses the midpoint of that external range and preserves the fixture’s timing.</p>
    <p>pvlib Faiman module temperatures and PVWatts with −0.4%/°C, 10% system losses, 96% conversion and no initial shade. Synthetic days use mid-month sun paths and daily cloud multipliers. Half-hour averaging may exaggerate coincidence. The intermittency stress redistributes the same daily kWh in bursts. Obtain a horizon survey and multi-year irradiance before committing.</p></section>"""
    html += policies(r["main"])
    html += "<section><h2>How long the money stays invested</h2>" + finance_rows(case)
    html += """<p>All three scenarios use £3,500 DIY and the same Flexible starting price. PV alone assumes £2,200. Storage is incremental to PV. Net Y1 deducts upkeep. Simple payback divides cost by that net figure. Sustained and discounted payback require cumulative cash to remain non-negative through year 25, including renewals. A dash means no recovery or no unique IRR. Max cost is the present value of future net cash. Negative limits indicate losses even with free initial equipment.</p>"""
    html += table(
        ["Assumption", "Conservative", "Central", "Optimistic"],
        [
            ["Annual demand kWh", "3,500", fmt(x.sum()), "5,200"],
            ["Solar vs central", "−12%", "—", "+8%"],
            ["Round trip", "85%", "90%", "93%"],
            ["PV + storage draw W", "6 + 30", "3 + 15", "1 + 7"],
            ["PV / storage fade per year", "0.8% / 3%", "0.5% / 2%", "0.3% / 1.5%"],
            ["Inverter cost / life", "£900 / 10 yr", "£700 / 12 yr", "£600 / 15 yr"],
            ["Battery cost / life", "£1,400 / 10 yr", "£1,100 / 13 yr", "£900 / 15 yr"],
            ["Annual upkeep", "£50 + £20", "£35 + £10", "£25 + £5"],
            ["Real price trend / discount", "−2% / 6%", "0% / 4%", "+2% / 3%"],
        ],
    )
    html += """<p>These are assumptions. Annual dispatch is repeated at degraded production and capacity. Renewals are paid at the end of service life, before the next year. No residual value, finance, grant or export revenue. At 2.5% inflation the central 4% real opportunity cost equals 6.6% nominal. All reported returns use real cash flows.</p><h3>Cost of delivery</h3>"""
    costs = []
    for label, cost in [
        ("DIY −20%", 2800),
        ("DIY estimate", 3500),
        ("DIY +20%", 4200),
        ("Customer supply + labour test", 4500),
        ("Turnkey test", 6000),
    ]:
        flow = economics.metrics([-cost] + f["real"][1:], r["site"])
        costs.append(
            [
                label,
                money(cost),
                fmt(flow["simple"], 1),
                fmt(flow["payback"]),
                fmt(flow["discounted"]),
                money(flow["npv"]),
            ]
        )
    html += table(
        ["Illustrative only", "Total", "Simple yr", "Sustained", "Discounted", "NPV"], costs
    )
    html += """<p>Use the all-in amount payable including VAT, scaffolding, protection, testing, DNO requirements, certified electrical work and any warranty implications. Labour and turnkey amounts are stress tests. Do not assume a supply-only purchase gets the same VAT treatment as qualifying installed equipment. Check the invoice against <a href="https://www.gov.uk/guidance/vat-on-energy-saving-materials-and-heating-equipment-notice-7086">HMRC Notice 708/6</a>. No relief has been deducted.</p></section>"""
    return html + appendix(r) + "</body></html>"


def appendix(r):
    sens = r["sensitivity"]
    b = r["main"]["Flexible"]["solar"]
    html = "<section><h2>What could change the decision</h2><p>Each row changes one input from the central case. Costs are held fixed. Economy 7 rows use adaptive charging on that tariff and compare against its matched grid bill. Other rows use solar charging.</p>"
    rows = []
    for name, series in sens.items():
        v = series.get("adaptive", series["solar"])
        rows.append(
            [
                name,
                fmt(v["pv"]),
                money(series["pv"]["saving"]),
                money(v["saving"]),
                fmt(v["finance"]["simple"], 1),
                money(v["finance"]["npv"]),
                money(v["storage"]["npv"]),
            ]
        )
    html += table(
        ["Scenario", "PV kWh", "PV saves", "Both save", "Simple yr", "NPV", "Battery NPV"], rows
    )
    extra = sens["7.65 kWh battery"]["solar"]["finance"]["npv"] - b["finance"]["npv"]
    small = b["finance"]["npv"] - sens["2.55 kWh battery"]["solar"]["finance"]["npv"]
    html += f"""<p>The 5.1 kWh battery provides about 4.59 kWh above reserve, or 4.35 kWh delivered from full. It cycles about {b["cycles"]:.0f} equivalent full cycles per year. A larger 7.65 kWh unit can justify only {money(extra)} extra upfront if future replacement costs stay equal. The 2.55 kWh option needs a discount of {money(small)} on the same basis. Include differences in renewal costs before comparing quotes.</p>
    <p>The 3 kW inverter changes annual savings by {money(sens["3 kW inverter"]["solar"]["saving"] - b["saving"])} versus 3.6 kW. Ask for a lower-cost alternative. Verify the six-panel string voltage range, start-up and MPPT limits, battery compatibility, permitted charge power and measured no-load draw on the exact Solis model. The model limits charge and discharge to 2.5 kW and shares inverter headroom. It cannot evaluate short peaks or backup requirements.</p></section>
    <section><h2>Meter and price audit</h2>
    <p>Public South Scotland prices from the <a href="https://api.octopus.energy/v1/products/">Octopus products API</a>. The table uses only the measured span. Rates are VAT-inclusive as returned. No VAT is added again. These are counterfactual bills pending a supplier statement.</p>"""
    html += table(
        ["Tariff", "Days", "Rate rows", "Energy", "Standing", "Unrounded kWh", "0.01 kWh test"],
        [
            [name, d["days"], d["price_records"]]
            + [f"£{d[k]:.2f}" for k in ("energy", "standing", "total", "rounded")]
            for name, d in r["audit"].items()
        ],
    )
    html += """<p>Public direct debit or unrestricted price records were expanded to exact UTC half-hour starts and ends. Agile used all pages. The last column rounds each interval to 0.01 kWh using ties to even. This illustrates billing precision only. No rounding was applied to dispatch. Reconcile actual meter readings, tariff code, VAT, discounts and bill boundaries before relying on the totals.</p>
    <p>Flexible VAR-22-11-01, Agile AGILE-24-10-01, Go GO-VAR-22-10-14, fixed OE-FIX-12M-26-12-16, region N. From 1 January the published Flexible snapshot is 32.5659p/kWh and 60.3068p/day. The 12-month fixed snapshot is 30.0747p and 60.686p/day with a £50 early exit fee per fuel. Neither is a long-run forecast. Verify <a href="https://octopus.energy/smart/go/">Go eligibility</a> directly.</p>
    <h3>Evidence to obtain before purchase</h3>
    <ol><li>Compare the move-in reading with the removed meter’s final reading on 29 November. Check the replacement meter’s opening register, supplier estimate flags and the first complete bill. Never subtract registers on different meters.</li>
    <li>Add a spring and summer reading or ideally a full smart-meter year. Identify electric heating, hot water, unusual visitors and loads that could move into sunlight.</li>
    <li>Get itemised VAT-inclusive quotes for PV alone, hybrid plus storage and installation. Confirm zero-export approval, warranty, standby and usable capacity. Obtain roof-specific hourly weather and shade estimates.</li></ol>
    <p>Seasonal reference · <a href="https://pypi.org/project/sap2012/0.0.1/">SAP 2012 Appendix L implementation</a>. UK domestic unrestricted settlement profiles are a comparison for aggregate behaviour, but cannot represent this household’s appliance peaks. Weather sources for replay · <a href="https://re.jrc.ec.europa.eu/api/v5_3/seriescalc">PVGIS 5.3</a> and <a href="https://open-meteo.com/en/docs/historical-weather-api">Open-Meteo ERA5</a>.</p>
    <p>Rebuild from the retained meter CSV, public rate cache, site example and weather files with <code>python scripts/assessment.py</code> and any weather paths used. Retain the private results JSON for assumptions and all cash flows. Keep this report private.</p></section>"""
    return html


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("weather", nargs="*", type=Path)
    args = parser.parse_args()
    site = yaml.safe_load(Path("config/site.example.yaml").read_text())
    readings = octopus.load()
    if not readings:
        parser.error("Import consumption first")
    if any(t.year != site["year"] for t in readings):
        parser.error("Use a single model year for this dated assessment")
    # Require a complete span for reconciliation. Do not turn omissions into zeros.
    bills = audit(readings, Path("private/rates"))
    i, x, m, pv, r = run(site, readings, args.weather)
    r["audit"] = bills
    for path in sorted(Path("data/raw").glob("*/00001.json"), reverse=True):
        body = json.loads(path.read_bytes())
        if not body.get("next") and body["count"] == len(body["results"]):
            raw, dupes = octopus.parse(body["results"])
            if raw == readings:
                r["snapshot"] = dict(
                    count=len(raw),
                    duplicates=dupes,
                    missing=len(Path("data/processed/missing.csv").read_text().splitlines()) - 1,
                )
                break
    out = Path("reports/assessment")
    out.mkdir(exist_ok=True, parents=True)
    (out / "index.html").write_text(render(i, x, m, pv, r), encoding="utf-8")
    (out / "results.json").write_text(json.dumps(r, indent=2, allow_nan=False))
    pd.DataFrame(dict(load=x, measured=m, pv=pv), index=i).to_csv(
        out / "inputs.csv", index_label="utc"
    )
    print(out / "index.html")


if __name__ == "__main__":
    main()
