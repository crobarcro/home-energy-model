# Home energy modelling

* Prefer maintained libraries, supported APIs and adapters. Review licences first. Do not copy engines, fork third-party code or add a project licence without review.
* Keep work scoped to a feature branch. Maintain automated tests and run the relevant checks before each PR to main. Keep the implementation plan and milestone evidence in docs/roadmap.md current.
* Document assumptions and limitations. Label measured, estimated and synthetic inputs separately. State kW, kWp, kWh, p/kWh and GBP explicitly. Enforce zero export physically.
* Store aware UTC instants internally. Interpret tariffs and display times in Europe/London. Exercise both DST transitions including repeated times.
* Preserve immutable raw data. Never commit credentials, addresses, meter IDs, household data, private configs, outputs or personal reports. Never print secret values or private URLs. Use synthetic fixtures in tests and CI.
* Read-only collection only. No live equipment control without explicit approval. Keep any future control outside the model. No deployment, scheduled jobs, paid services or cloud costs without explicit permission.
