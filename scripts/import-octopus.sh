#!/usr/bin/env bash
# Run from a trusted checkout. Never pass secrets as arguments.
set +x
set -euo pipefail
umask 077
clear_credentials() {
    unset OCTOPUS_API_KEY OCTOPUS_BASIC_B64 OCTOPUS_MPAN OCTOPUS_METER_SERIAL
}
if (( $# > 1 )); then
    echo 'Usage: bash scripts/import-octopus.sh [--setup-zoho | path-to-private.csv]' >&2
    exit 2
fi
if (( $# == 1 )) && [[ $1 != --setup-zoho ]]; then
    clear_credentials
    [[ -r $1 && -f $1 ]] || { echo 'Cannot read CSV.' >&2; exit 2; }
    source_csv=$(realpath -- "$1")
fi
cd "$(dirname -- "$0")/.."
reference=private/zoho-id
prompt=no
if [[ -n ${OCTOPUS_API_KEY:-}${OCTOPUS_BASIC_B64:-}${OCTOPUS_MPAN:-}${OCTOPUS_METER_SERIAL:-} ]]; then
    if [[ ${1:-} == --setup-zoho ]]; then
        echo 'Unset Octopus environment variables before selecting Zoho.' >&2
        exit 2
    fi
elif [[ ${1:-} == --setup-zoho ]]; then
    [[ -t 0 ]] || { echo 'Use an interactive terminal for setup.' >&2; exit 2; }
    read -rs -p 'Zoho record ID (digits only, hidden)  ' record
    printf '\n'
    [[ $record =~ ^[0-9]{1,32}$ ]] || { echo 'Invalid record ID.' >&2; exit 2; }
    mkdir -p private
    tmp=$(mktemp private/.zoho-XXXXXX)
    printf '%s\n' "$record" > "$tmp"
    mv -T -- "$tmp" "$reference"
    unset record
elif (( $# == 0 )) && [[ ! -f $reference ]]; then
    [[ -t 0 ]] || { echo 'Credentials required. Use a terminal for hidden prompts.' >&2; exit 2; }
    prompt=yes
fi
cli=.venv/bin/home-energy-model
(
    clear_credentials
    if [[ ! -x .venv/bin/python ]]; then
        python3 -m venv .venv
    fi
    if [[ ! -x $cli ]] || ! .venv/bin/python -c 'import pvlib, yaml, scipy, requests' 2>/dev/null; then
        .venv/bin/python -m pip install -e .
    fi
)
if [[ ${1:-} == --setup-zoho ]]; then
    "$cli" octopus check
    exit 0
elif (( $# == 1 )); then
    "$cli" octopus import "$source_csv"
elif [[ ${prompt:-} == yes ]]; then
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
else
    "$cli" octopus sync --full
fi
clear_credentials
.venv/bin/python - <<'PY'
from home_energy_model.octopus import load
readings = load()
if not readings:
    raise SystemExit("No readings found. Check meter selection and availability in Octopus.")
print(f"Stored {len(readings)} half-hours from {min(readings):%F} to {max(readings):%F} UTC.")
print(f"Measured import {sum(readings.values()):,.2f} kWh. Check data/processed/missing.csv for gaps.")
PY
"$cli" report --measured
