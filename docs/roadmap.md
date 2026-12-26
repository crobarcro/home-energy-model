# Implementation plan and status • 26 December 2026

Authoritative development branch [feat/energy-foundations](https://github.com/crobarcro/home-energy-model/tree/feat/energy-foundations) in [PR #1](https://github.com/crobarcro/home-energy-model/pull/1). The initial README is still on main. Do not create a second repository or Cloud environment.

| Milestone | Evidence | Next action |
|---|---|---|
| 0 • GitHub and Cloud | Private repository, main, no licence. Private home-energy-model environment published with selected-repo Git and package access. [PR #2](https://github.com/crobarcro/home-energy-model/pull/2) created and pushed in Cloud, then merged into the feature branch. | Hosted CI blocked by the Actions budget. No self-hosted runner attached. Re-run checks when included quota is available or an approved runner is configured. Keep budgets unchanged. |
| 1 • Reuse | [Review](existing-software-review.md) with upstream commit links. pvlib, SciPy HiGHS, pandas and Requests selected. | Compare separately against a permitted simulator with aligned inputs. |
| 2 • Read-only import | Immutable raw pages, processed CSV, incremental sync, missing slots and CSV import tested offline. | Confirm live endpoint, actual credentials and readings privately. Full backfill from 29 November 2026. Verify against a supplier total and investigate gaps. |
| 3–4 • Physical model | Synthetic solar fixture generated in Cloud. Five policies, two tariffs, annual UTC replay and zero export. | After the JRC interruption, cache multiple PVGIS years. Confirm shading, exact limits, standby and actual tariff eligibility. |
| 5–7 • Economics and output | 25 years of annual dispatch, cash flows, storage increment, tariff comparison, private HTML, JSON and CSV. Measured overlay and uncertainty scenarios available. | Replace provisional annual demand and installation split, quotes, replacement, maintenance and degradation estimates. Review seasonal calibration as coverage grows. |
| 8 • Validation | 19 tests, lint, format, privacy, build and annual report passed in a fresh Python 3.12.14 Cloud venv at 2c99e86. Local and Cloud bills agreed to a penny. | Green Actions and independent model comparison remain outstanding. |
| 9 • Operation | Deliberately deferred. No schedules, deployment or commands to equipment. | Separate approval before any device integration. |

## Resume in order

1. Read AGENTS.md. Use [the existing Cloud environment](codex-cloud-setup.md) and PR #1. The published snapshot started with a README and conditionally installs when pyproject.toml exists. Check out the feature branch and run the documented setup until main is populated.
2. Resolve the [Actions quota failure](https://github.com/crobarcro/home-energy-model/actions/runs/51874314088), review PR #1 and merge when accepted. Edit the same environment on main, apply the installation and republish. Verify a fresh task sees the populated checkout.
3. Run octopus sync --full privately and report --measured. Confirm short winter data are representative before relying on the scale. Obtain current tariff quotes. Do not place personal data in the repository.
4. Run the weather and cross-model comparisons. Test a practical rolling forecast and a measured standby draw before treating ideal arbitrage as achievable. Do not deploy.

## Validation record

The 2026 fixture has 17,520 half-hours. The local annual CSV audit checked 175,200 records across all ten cases for energy balance, zero export and nonnegative grid imports, then reconciled standing charges, annual bills and discounted cash flows. The unit suite includes an exhaustive small-case optimisation reference and repeated report generation. Cloud generated the synthetic DC fixture at c92ffa1. No live credentials or household records were used. See [model limits](modelling-assumptions.md).
