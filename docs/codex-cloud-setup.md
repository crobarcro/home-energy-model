# Reusable Cloud development

The private home-energy-model environment was published from the initial main checkout. Reuse it. In [Settings → Codex Cloud](https://chatgpt.com/settings/codex-cloud) choose Environments, then the existing entry's menu and Edit. The GitHub connection is crobarcro. If missing, authorise the GitHub app for this repository via the picker. No token required. Check Only me, selected repository Git access, package managers on and unrestricted internet off. Use synthetic data for development. Only attach personal credentials to trusted private tasks.

The web composer calls the selector Location. Search for home-energy-model. For a new account only, use Work in → Cloud → Create environment, select the repo and Get started. [Current instructions](https://learn.chatgpt.com/docs/environments/cloud-environments).

Python 3.12 on Linux, in the project root:

```sh
set -e
python3 --version
python3 -m venv .venv
. .venv/bin/activate
if [ -f pyproject.toml ]; then
    python -m pip install --upgrade pip
    python -m pip install -e ".[dev]"
    python -m pytest -q
fi
git status
```

After merging, refresh main, run the script, review settings, Apply to this chat and Save for future chats (or Republish). Check for Environment published and start a fresh task. Refresh alone need not reinstall dependencies. Test a feature branch and open a PR. Public CI uses standard GitHub-hosted runners. No paid infrastructure is configured.

## Private collection

Use [Developer settings](https://octopus.energy/dashboard/developer/) for the API key, electricity import MPAN and matching meter serial (check the electricity bill or meter details if needed). Keep them out of chat, GitHub, shell history and reports. Treat the key as privileged. Prefer running locally in a trusted shell with a private password manager. No .env file is loaded automatically.

For a trusted Cloud task use Settings → Codex Cloud → Personal vault → Add, scoped to this environment. Request the matching keys in the environment configuration. Direct variables OCTOPUS_API_KEY, OCTOPUS_MPAN and OCTOPUS_METER_SERIAL are readable by code and tools in that workspace. A raw network placeholder cannot reliably survive Basic authentication's base64 encoding. Instead supply OCTOPUS_BASIC_B64 as a network secret containing the locally base64-encoded API key followed by a colon (encode the entire key and colon together). Treat that encoded value like the key. Use the exact HTTPS host api.oegb-kraken.energy, now shown in the Octopus developer guide. Do not supply both key forms. The two meter identifiers remain direct variables. Confirm proxy substitution before relying on it. Do not publish a prepared filesystem containing private data.

Personal vault entries alone do not reach tasks. In the existing environment editor, open Environment variables → Manage. Enter each key with the scope selector set to Personal. Leave the value in Personal vault, scoped to this environment. For direct variables use the three names above. In Network access → Additional allowed domains add api.oegb-kraken.energy for live reads. Personal values do not automatically allow the host. Keep unrestricted access off. Republish and start a fresh task on trusted main. Never run unreviewed code with these keys attached.

Run `.venv/bin/home-energy-model octopus check` to validate delivery without sending anything to Octopus. The helper clears the variables for its dependency and reporting subprocesses. Other code in the task can still read direct variables. Keep real imports local by default. If you explicitly choose a Cloud sync, its files stay in that task and do not automatically update the Linux checkout. Never collect in the install script or publish a snapshot of personal data.

No data hosts are needed for CI. Only enable the documented consumption host for collection and re.jrc.ec.europa.eu for PVGIS 5.3 downloads. Leave api.octopus.energy and photovoltaic-geographic-information-system.ec.europa.eu disabled unless using a verified service there. Avoid opening other domains.
