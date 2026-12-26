# Reuse decision • 26 December 2026

Reviewed upstream READMEs, licence files and documentation. Dates are the latest default-branch commits seen, a maintenance signal, not a support guarantee. No upstream code was copied or forked.

| Source snapshot | Commit date | Terms and setup | Fit |
|---|---|---|---|
| [batpred](https://github.com/springfall2008/batpred/tree/9c6db321db60017caca3a0363c4173e838c83dc8) | 2026-12-25 | Custom personal use. Python checkout, annual CLI with YAML, weather and rates cache. Medium complexity. | Strong independent annual comparator. See below. |
| [calculator](https://github.com/levelise/calculator/tree/46c710f8cdb73b0380ce23310df3cc132509daa7) | 2026-02-27 | Apache-2.0. Single browser HTML, no runtime installation. | UK 17,520-period battery simulation, solar, tariffs, returns and flexibility revenue. Useful independent cross-check with grid services and exports disabled. No stable Python ingestion interface established. Check physical curtailment and battery assumptions before comparing. |
| [HomeAssistant-OctopusEnergy](https://github.com/BottlecapDave/HomeAssistant-OctopusEnergy/tree/b6c8534072ff488d0d6936b960d4bb32f58b4990) | 2026-12-12 | MIT. Home Assistant integration via HACS or manual install. Higher overhead. | Excellent account, tariff, smart charging and consumption entities. Requires HA and its state model. No full project cash flow. |
| [octopus-tracker](https://github.com/valeonte/octopus-tracker/tree/e1bd9edf8b805d9ad809e68dcc20e1d1e99ba125) | 2026-12-10 | No clear root licence found. Python/Pixi, local JSON cache. | Incremental half-hour histories, regional tariff replay and forward scenarios. Broader account access than needed. No verified PV/storage solver. No code reuse without permission. |
| [DomesticBatteryOptimiser](https://github.com/jornreniers/DomesticBatteryOptimiser/tree/02f2e4d35043123f32eebebf18d70eeac2e41468) | 2026-02-22 | Apache-2.0. uv and historical weather downloads. Work in progress. | Consumption forecasts and charging optimisation focus. No established turnkey Octopus-to-investment workflow or verified zero-export case. Revisit for forecasting. |
| [pvlib-python](https://github.com/pvlib/pvlib-python/tree/a04ca7e83e2cf5608b98b07dae06aac8d954b510) | 2026-12-24 | BSD-3-Clause. Python wheels, pandas, NumPy, SciPy. | Selected for irradiance, geometry, temperature and PVWatts. No device control. |

## Predbat

[What If](https://springfall2008.github.io/batpred/annual-prediction/) runs without Home Assistant or physical equipment. It supports manual annual usage or historical import from Octopus with account and key, simulated solar, battery planning, tariff arbitrage, monthly bills and simple payback. Sampled days and forecast versus realised weather are useful for benchmarking. Missing months can withhold payback. Do not assume a short winter record is a complete year or that its missing intervals have been repaired. Solis appears in the support list, but exact inverter model, firmware and interface remain unverified.

The documented no-payment option still reports exported kWh. It cannot by itself validate physical curtailment. The [19 December v2 licence](https://github.com/springfall2008/batpred/blob/9c6db321db60017caca3a0363c4173e838c83dc8/License.md) grants personal non-commercial use, limits modification purposes, bars redistribution outside its repository without prior written permission and has contribution assignment terms. No bundling, automated installation, hosted integration or commercial reuse assumed. Consider a separate owner-run personal comparison only.

## Boundary

Use the [official consumption endpoint](https://docs.oegb-kraken.energy/rest/guides/endpoints/) via Requests and immutable local files. Use pvlib, pandas and [SciPy HiGHS](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.linprog.html) for physics, time series and optimisation. Supply only the household constraints, simple dispatch comparators, cash flows and reporting here. Keep an independent benchmark open until interval inputs, initial energy, grid charge cost and export policy match. No project licence selected.
