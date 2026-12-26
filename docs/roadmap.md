# Implementation plan and status • 26 December 2026

Bootstrap tracked in [PR #1](https://github.com/crobarcro/home-energy-model/pull/1). Code is public. Meter records, credentials and reports remain private. Do not create a second repository or Cloud environment.

| Milestone | Evidence | Next action |
|---|---|---|
| 0 • GitHub and Cloud | Public repository, main, no licence. Private home-energy-model environment published with selected-repo Git and package access. [PR #2](https://github.com/crobarcro/home-energy-model/pull/2) created and pushed in Cloud, then merged into the feature branch. | [Hosted CI passed](https://github.com/crobarcro/home-energy-model/actions/runs/51874723214) after publication. Keep the standard runner and synthetic inputs. |
| 1 • Reuse | [Review](existing-software-review.md) with upstream commit links. pvlib, SciPy HiGHS, pandas and Requests selected. | Compare separately against a permitted simulator with aligned inputs. |
| 2 • Read-only import | Bounded UTC requests with subdivision on unstable pages, immutable raw responses, processed CSV, incremental sync and coverage warnings. Optional local Zoho lookup and personal Cloud variables with a format-only check. | Repeat the full private import after updating. Check complete days and internal gaps before interpreting calibrated demand. Verify against a supplier total and investigate gaps. |
| 3–4 • Physical model | Synthetic solar fixture generated in Cloud. Six policies, two tariffs, annual UTC replay and zero export. | After the JRC interruption, cache multiple PVGIS years. Confirm shading, exact limits, standby and actual tariff eligibility. |
| 5–7 • Economics and output | 25 years of annual dispatch, cash flows, storage increment, tariff comparison, private HTML, JSON and CSV. Measured overlay and uncertainty scenarios available. | Replace provisional annual demand and installation split, quotes, replacement, maintenance and degradation estimates. Review seasonal calibration as coverage grows. |
| 8 • Validation | `bash scripts/check.sh` is the common pre-PR and CI check. It tests the built package and audits the synthetic report across both example tariffs. | Window subdivision, duplicate recovery, late failure rollback and DST-sensitive coverage tested with synthetic data. Synthetic credential tests cover masked fields, conflicting sources, failed lookups and process isolation. Independent model comparison remains outstanding. |
| 9 • Operation | Deliberately deferred. No schedules, deployment or commands to equipment. | Separate approval before any device integration. |

## Resume in order

1. Read AGENTS.md. Use [the existing Cloud environment](codex-cloud-setup.md) for synthetic development. Refresh on main after merge. Keep reusable snapshots free of personal data.
2. For first import, follow [the private readings guide](../README.md#add-private-readings) using the local helper. Review gaps and compare measured kWh for a complete day to Octopus. Never push readings. The optional pre-commit hook checks the staged snapshot.
3. Confirm short winter data are representative before relying on the scale. Obtain current tariff quotes. Do not place personal data in the repository.
4. Run the weather and cross-model comparisons. Validate the adaptive forecast and measure standby draw before treating ideal arbitrage as achievable. Do not deploy.

## Validation record

The 2026 fixture has 17,520 half-hours. The automated acceptance test checks 210,240 year-one records across all twelve cases for conservation, zero export, SOC, conversion losses, power limits and nonnegative imports. It reconstructs tariff periods and bills, then checks the reported financial metrics against the 25-year cash flows. It does not independently simulate years 2–25. The unit suite includes an exhaustive small-case optimisation reference and repeated report generation. Cloud generated the synthetic DC fixture at c92ffa1. No live credentials or household records were used. See [model limits](modelling-assumptions.md).


## Decision assessment after PR #5

* Reproduced the cancellation of annual targets on main. Anchored scenarios now preserve all recorded slots and allocate only the residual. Calibration is explicit. The packaged December regression includes seven complete days, a partial day, a zero and a gap. It checks both 3,000 and 5,000 kWh scenarios, interval flags, financial direction and invalid targets.
* Tested inclusive endpoint rows, unstable page order, subsequent page numbers, raw preservation, local-day pricing across DST and precise UTC joins. A separate private comparison of a single-page download with forced pagination and subdivision agreed. No household quantities or snapshots belong here.
* Added adaptive charging, equal terminal charge, cheap-period discharge for the upper bound, standby scenarios, earlier renewal cash timing and maximum justifiable cost. The dated private assessment separates tariff switching, battery value and fully synthetic weather. Public price replay is distinct from supplier bill reconciliation.
* Outstanding evidence includes an actual bill and meter exchange record, non-winter usage, independently checked historical weather, hardware specifications, supplier eligibility, VAT-inclusive installed quotes and an independent annual simulator. Both weather hosts need access on the running Cloud instance. Synthetic tests verify adapter alignment only.
