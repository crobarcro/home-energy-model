# Home energy model

Private, offline-first investment analysis for domestic solar and storage in Scotland. Python 3.12 on Linux.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m pytest -q
ruff check .
python scripts/privacy.py
home-energy-model --help
```

Use synthetic data only in Git. Run commands at repository root. See [roadmap](docs/roadmap.md).
