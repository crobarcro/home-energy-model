# Implementation plan

1. Private repository created. Validate Cloud installation and CI.
2. Review reusable software and licensing.
3. Deliver offline PV, storage and tariff comparisons and read-only Octopus adapter.
4. Validate cash flows and reports, then calibrate privately. No live control.

Software selection complete. See [review](existing-software-review.md). Cloud published with Python 3.12. Actions run 51872983453 blocked before startup by account budget.

Cloud smoke PR #2 tested install, CLI, lint and wheel on 3.12.14. Merged into this branch. Synthetic pvlib fixture generated in Cloud. Annual dispatch implemented. Physical flow, clock and SOC tests added. Household calibration pending.

Octopus GET and CSV import implemented and fixture-tested. Live validation requires private configuration. Use full sync to revisit older gaps.

Finance implemented with annual re-dispatch and a small exhaustive scheduling cross-check. Next generate and verify the HTML report.

Static reporting and CLI wired. Automated repeat generation, cash-flow, storage, synthetic OC and DST tests included.
