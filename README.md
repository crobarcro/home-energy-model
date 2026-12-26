# Home energy model

Estimate the incremental value of domestic solar and storage under a physical zero-export limit. Python 3.12 on Linux. Offline synthetic run by default, no account, Home Assistant or inverter required.

## Reproduce the comparison

Run from the repository root.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
home-energy-model report
```

Open `reports/synthetic/index.html`. The CLI also writes interval CSVs, daily and monthly totals and results.json with the input configuration and cash flows. `simulate` and `report` run the same calculation. No network needed after installation. A rerun replaces generated files. Use a different ignored folder with `--out reports/alternative` to keep runs apart.

For the illustrative 4,000 kWh household at 2.73 kWp and £3,500, the synthetic year on Flexible saves about £306 directly and another £225 from shifting solar. After £45 annual upkeep, simple recovery takes about 7.2 years. These are screening numbers. Do not treat them as a measured household forecast. See [assumptions and limitations](docs/modelling-assumptions.md).

Copy the example YAML files to ignored `config/site.yaml` and `config/tariffs.yaml` before editing. Pass them explicitly with `--site config/site.yaml --tariffs config/tariffs.yaml`. Use decimal fractions for efficiency and degradation. Each tariff has a single daily window in UK wall time. Use equal rates for a flat tariff.

## Add private readings

On a trusted Linux machine, run the following from a fresh clone. Python 3.10–3.12 with venv support is needed. The script creates .venv if needed and installs dependencies before asking for credentials.

```bash
bash scripts/import-octopus.sh
xdg-open reports/measured/index.html
```

Use [Octopus Developer settings](https://octopus.energy/dashboard/developer/) to obtain your API key. Enter it, the 13-digit electricity import MPAN and the matching electricity meter serial at the hidden prompts. The credentials are passed to the sync process only. No secrets file is created. Alternatively, supply a private CSV outside the checkout with `bash scripts/import-octopus.sh ~/Downloads/usage.csv`. Do not run a fork or unreviewed pull request with credentials. The report combines supplier intervals with estimates for the rest of the selected year.

The repository is public. Keep source data and outputs private. For Git development on a fresh clone, enable the staged-file guard with `git config --local core.hooksPath .githooks` after reviewing it. If you already use Git hooks, integrate `python3 scripts/privacy.py` into your existing hook instead. The guard is heuristic. Review staged changes before every commit. See the [credential guide](docs/codex-cloud-setup.md) for personal vault setup.

If a previous download reported duplicates or unexpected gaps, rerun the helper without a CSV for a full backfill. Prior raw responses are preserved. The HTML and results.json distinguish measured energy from annual estimates. The internal gap count covers only the span between the earliest and latest recorded half-hours in the model year. By default the annual total is fixed. Fewer than seven complete UK days uses a synthetic shape for the remaining energy. Compare at least one complete day against the supplier before relying on projections.

Use `octopus sync` for updates with a three-day overlap. Use `--full` to revisit old gaps. The first request starts on 29 November 2026. Missing slots include any pre-installation hours that day and late supplier readings. Source files stay in data/raw. Use data/processed/consumption.csv and missing.csv locally. The meter present before installation has no assumed half-hour data. For an existing CSV:

```sh
home-energy-model octopus import private/history.csv
home-energy-model report --measured
```

Provide interval_start, interval_end and consumption in kWh, or Start, End and Consumption (kWh). Use ISO timestamps with Z or UTC offsets. Select the calendar year in site YAML. Measured slots are flagged and replace their synthetic counterparts. No observations in that year is an error. Never import synthetic test rows into a live dataset. Back up raw files privately.

### Automatic credentials

Run the helper from a trusted checkout. It uses one source for each sync.

1. A complete environment takes precedence. Supply OCTOPUS_API_KEY, OCTOPUS_MPAN and OCTOPUS_METER_SERIAL. See [Cloud instructions](docs/codex-cloud-setup.md) for the proxy alternative. Partial settings stop the import.
2. For Zoho Vault on Linux, put those three names in password-type custom columns of one record. Prefer a dedicated record. Install and sign in to the official zv CLI, then run the following once per checkout. Enter the numeric record ID at the hidden prompt.

   ```bash
   zv unlock
   bash scripts/import-octopus.sh --setup-zoho
   ```

   This saves or replaces only the reference in ignored `private/zoho-id` with mode 0600 and checks the fields. Remove that file to disconnect Zoho. A locked vault requires `zv unlock` in your terminal. Never pass the master password as an argument. The CLI returns the entire unmasked record into a private pipe, including any unrelated login password. The importer selects just the three custom columns. The reference can appear in the local zv process arguments. Never run the unmask command directly in a terminal or transcript.
3. With neither source configured, the interactive helper still asks for hidden input. CSV import and report generation do not query Zoho.

Use `bash scripts/import-octopus.sh` for a full refresh and report. For incremental updates use `.venv/bin/home-energy-model octopus sync` followed by `.venv/bin/home-energy-model report --measured`. The `octopus status` command checks source presence without opening the vault. Use `octopus check` to resolve and validate field formats without calling Octopus. Success does not verify API access or meter ownership. No scheduled job is installed.

## Annual targets and private decision report

The default `demand_mode: anchored` honours `annual_kwh`. Every reading stays fixed and the remainder is apportioned across unobserved slots. Impossible targets fail. With seven complete local days, measured day shapes supply the estimates. Select `demand_mode: calibrated` in site YAML to infer the annual total independently. This needs at least seven complete days. See the [winter calibration limits](docs/modelling-assumptions.md).

For a dated December 2026 South Scotland assessment, use a fresh full-year-to-date sync from the configured installation date with at least a week of uninterrupted complete days. This script expects the example equipment and year. It reads the existing local import, downloads only public unit and standing prices on a cache miss, and requires exact interval matches. It deliberately stops if a complete-span bill cannot be reconstructed. The general measured report supports partial days and gaps.

```sh
python scripts/assessment.py
# Or pass cached, matching non-leap weather years
python scripts/assessment.py data/raw/weather-2021.json data/raw/weather-2022.json data/raw/weather-2023.json
```

Open `reports/assessment/index.html`. Keep `inputs.csv`, `results.json`, the source checkout, weather inputs, `private/rates`, raw snapshots and processed CSVs private. Without weather files this uses an explicitly synthetic 845 kWh/kWp screening case. The general CLI uses the original synthetic fixture and example costs. The assessment adds standby, calibrated load, dated public prices, replacement and uncertainty scenarios. Neither output verifies a contract or a bill.

## Replace synthetic weather

After PVGIS service resumes, request an ERA5 year with the same leap status as the model year. Example for the 2026 replay:

```sh
home-energy-model weather --year 2023 --out data/raw/weather-2023.json
home-energy-model report --weather data/raw/weather-2023.json
# Alternative provider, same UTC calendar
home-energy-model weather --provider open-meteo --year 2023 --out data/raw/era5-2023.json
```

The cache must match the site geometry. Download a new file for a different pitch or orientation. Weather downloads, Octopus sync and uncached public price comparisons require provider access.

## Development

With the development environment above activated, run the same acceptance check as CI. If upgrading an existing checkout, refresh the development dependencies with `python -m pip install -e ".[dev]"` first.

```sh
bash scripts/check.sh
```

This command stops on failure. It checks the Git index for private files, runs Ruff, builds and installs a wheel in a temporary directory and runs pytest against that package. After installation it needs no credentials or network. Existing reports are untouched.

The acceptance test runs the packaged CLI on the synthetic example. It audits every half-hour in the first year for six policies on each tariff, reconstructs bills including standing charges and checks the reported savings against grid-only on the same tariff. It also reconciles incremental storage returns and payback against the projected cash flows. These checks verify internal consistency. An investment estimate still needs representative demand, weather and applicable prices.

[Cloud setup](docs/codex-cloud-setup.md) · [Software review](docs/existing-software-review.md) · [Architecture](docs/architecture.md) · [Roadmap](docs/roadmap.md)

The privacy check is a backstop. Inspect staged changes before pushing. No project licence selected. No scheduled tasks, deployment or live control.
