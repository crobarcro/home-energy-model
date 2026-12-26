# Home energy model

Estimate the incremental value of domestic solar and storage under a physical zero-export limit. Python 3.12 on Linux. Offline synthetic run by default, no account, Home Assistant or inverter required.

## Reproduce the comparison

Run from the repository root. While PR #1 is open, check out `feat/energy-foundations`.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m pytest -q
home-energy-model report
```

Open `reports/synthetic/index.html`. The CLI also writes interval CSVs, daily and monthly totals and results.json with the input configuration and cash flows. `simulate` and `report` run the same calculation. No network needed after installation. A rerun replaces generated files. Use a different ignored folder with `--out reports/alternative` to keep runs apart.

For the illustrative 4,000 kWh household at 2.73 kWp and £3,500, the synthetic year on Flexible saves about £306 directly and another £225 from shifting solar. After £45 annual upkeep, simple recovery takes about 7.2 years. These are screening numbers. Do not treat them as a measured household forecast. See [assumptions and limitations](docs/modelling-assumptions.md).

Copy the example YAML files to ignored `config/site.yaml` and `config/tariffs.yaml` before editing. Pass them explicitly with `--site config/site.yaml --tariffs config/tariffs.yaml`. Use decimal fractions for efficiency and degradation. Each tariff has a single daily window in UK wall time. Use equal rates for a flat tariff.

## Add private readings

Read the [credential guide](docs/codex-cloud-setup.md). Keep personal data off GitHub. The following Bash subshell prompts without echoing values or writing them to shell history. Use a trusted computer.

```bash
(
  read -rs -p 'Octopus API key  ' OCTOPUS_API_KEY && echo
  read -rs -p 'Import MPAN  ' OCTOPUS_MPAN && echo
  read -rs -p 'Meter serial  ' OCTOPUS_METER_SERIAL && echo
  export OCTOPUS_API_KEY OCTOPUS_MPAN OCTOPUS_METER_SERIAL
  home-energy-model octopus sync --full
)
home-energy-model octopus status
home-energy-model report --measured
```

Use `octopus sync` for updates with a three-day overlap. Use `--full` to revisit old gaps. The first request starts on 29 November 2026. Missing slots include any pre-installation hours that day and late supplier readings. Source files stay in data/raw. Use data/processed/consumption.csv and missing.csv locally. The meter present before installation has no assumed half-hour data. For an existing CSV:

```sh
home-energy-model octopus import private/history.csv
home-energy-model report --measured
```

Provide interval_start, interval_end and consumption in kWh, or Start, End and Consumption (kWh). Use ISO timestamps with Z or UTC offsets. Select the calendar year in site YAML. Measured slots are flagged and replace their synthetic counterparts. No observations in that year is an error. Never import synthetic test rows into a live dataset. Back up raw files privately.

## Replace synthetic weather

After PVGIS service resumes, request an ERA5 year with the same leap status as the model year. Example for the 2026 replay:

```sh
home-energy-model weather --year 2023 --out data/raw/weather-2023.json
home-energy-model report --weather data/raw/weather-2023.json
```

The cache must match the site geometry. Download a new file for a different pitch or orientation. Only the explicit weather download and Octopus sync need data-provider access.

## Development

```sh
ruff check .
ruff format --check .
python scripts/privacy.py
python -m pytest -q
python -m build --wheel
```

[Cloud setup](docs/codex-cloud-setup.md) · [Software review](docs/existing-software-review.md) · [Architecture](docs/architecture.md) · [Roadmap](docs/roadmap.md)

The privacy check is a backstop. Inspect staged changes before pushing. No project licence selected. No scheduled tasks, deployment or live control.
