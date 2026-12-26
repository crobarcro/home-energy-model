#!/usr/bin/env bash
# Run from a trusted checkout. Never pass secrets as arguments.
set +x
set -euo pipefail
umask 077
if (( $# > 1 )); then
    echo 'Usage: bash scripts/import-octopus.sh [path-to-private.csv]' >&2
    exit 2
fi
if (( $# == 0 )) && [[ ! -t 0 ]]; then
    echo 'Use an interactive terminal for hidden prompts, or supply a CSV path.' >&2
    exit 2
fi
if (( $# == 1 )); then
    [[ -r $1 && -f $1 ]] || { echo 'Cannot read CSV.' >&2; exit 2; }
    source_csv=$(realpath -- "$1")
fi
cd "$(dirname -- "$0")/.."
unset OCTOPUS_API_KEY OCTOPUS_BASIC_B64 OCTOPUS_MPAN OCTOPUS_METER_SERIAL
if [[ ! -x .venv/bin/python ]]; then
    python3 -m venv .venv
fi
cli=.venv/bin/home-energy-model
if [[ ! -x $cli ]] || ! .venv/bin/python -c 'import pvlib, yaml, scipy, requests' 2>/dev/null; then
    .venv/bin/python -m pip install -e .
fi
if (( $# == 1 )); then
    "$cli" octopus import "$source_csv"
else
    (
        read -rs -p 'Octopus API key (hidden)  ' OCTOPUS_API_KEY
        printf '\n'
        read -rs -p 'Electricity import MPAN (13 digits, hidden)  ' OCTOPUS_MPAN
        printf '\n'
        read -rs -p 'Electricity meter serial (hidden)  ' OCTOPUS_METER_SERIAL
        printf '\n'
        export OCTOPUS_API_KEY OCTOPUS_MPAN OCTOPUS_METER_SERIAL
        "$cli" octopus sync --full
    )
fi
.venv/bin/python - <<'PY'
from home_energy_model.octopus import load
readings = load()
if not readings:
    raise SystemExit("No readings found. Check meter selection and availability in Octopus.")
print(f"Stored {len(readings)} half-hours from {min(readings):%F} to {max(readings):%F} UTC.")
print(f"Measured import {sum(readings.values()):,.2f} kWh. Check data/processed/missing.csv for gaps.")
PY
"$cli" report --measured
