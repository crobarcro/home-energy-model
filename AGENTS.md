# Home energy modelling

* Prefer maintained libraries, supported APIs and adapters. Review licences before reuse. Do not copy engines, fork third-party code or add a project licence without review.
* Work on a focused feature branch. Keep the plan and milestone evidence in docs/roadmap.md current. Run `bash scripts/check.sh` before each PR to main. Report failed or skipped checks and add regression tests for modelling errors.
* Accept model changes only when interval energy balances, battery limits, tariff-matched bills and cash flows reconcile. Surplus PV must be curtailed when it cannot be used or stored. Zero export revenue alone would allow impossible flows.
* Document assumptions and limitations. Separate measured, estimated and synthetic inputs. State kW, kWp, kWh, p/kWh and GBP explicitly. Store aware UTC instants and interpret tariffs and display times in Europe/London. Test both DST transitions.
* Use synthetic data for development, tests and CI. Access household data only for explicitly requested analysis. Preserve immutable raw data for reproducibility. This repository is public. Never commit credentials, addresses, meter IDs, household data, private configs, outputs or personal reports. Never print secrets or private URLs.
* Read-only collection only. No live equipment control without explicit approval. Keep any future control outside the model. No deployment, scheduled jobs, paid services or cloud costs without explicit permission.
