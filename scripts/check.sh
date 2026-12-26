#!/usr/bin/env bash
# Run from a development environment with .[dev] installed.
set -euo pipefail
unset OCTOPUS_API_KEY OCTOPUS_BASIC_B64 OCTOPUS_MPAN OCTOPUS_METER_SERIAL
cd "$(dirname -- "$0")/.."

echo "Checking staged files and Python sources"
python scripts/privacy.py
ruff check .
ruff format --check .

echo "Building and installing a temporary wheel without network access"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
python -m pip wheel --no-index --no-build-isolation --no-deps --wheel-dir "$work" .
python -m pip install --no-index --no-deps --target "$work/package" "$work"/*.whl
export PATH="$work/package/bin:$PATH" PYTHONPATH="$work/package"
home-energy-model --help >/dev/null

echo "Testing the packaged CLI, including synthetic model acceptance"
python -m pytest -q --basetemp="$work/tests"
