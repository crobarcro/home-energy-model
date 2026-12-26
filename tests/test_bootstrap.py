from importlib.util import find_spec
from runpy import run_path


def test_install():
    assert find_spec("home_energy_model.cli")


def test_privacy():
    unsafe = run_path("scripts/privacy.py")["unsafe"]
    assert unsafe("data/raw/readings.csv", "")
    assert unsafe("notes.md", "OCTOPUS_API_KEY=" + "fixture")
    assert unsafe(".env", "")
    assert not unsafe(".env.example", "OCTOPUS_API_KEY=\n")


def test_privacy_checks_staged_version(tmp_path, monkeypatch):
    import subprocess

    check = run_path("scripts/privacy.py")["index_is_safe"]
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q"], check=True)
    note = tmp_path / "notes.md"
    note.write_text("OCTOPUS_API_KEY=" + "fixture")
    subprocess.run(["git", "add", "notes.md"], check=True)
    note.write_text("edited after staging")
    assert not check()
    subprocess.run(["git", "add", "notes.md"], check=True)
    assert check()


def test_import_helper_csv(tmp_path, monkeypatch):
    import shutil
    import subprocess

    from home_energy_model import credentials

    for key in (*credentials.FIELDS, credentials.BASIC):
        monkeypatch.delenv(key, raising=False)
    for folder in ("scripts", ".venv/bin"):
        (tmp_path / folder).mkdir(parents=True)
    shutil.copy("scripts/import-octopus.sh", tmp_path / "scripts")
    for name in ("python", "home-energy-model"):
        tool = tmp_path / ".venv/bin" / name
        tool.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >>calls\n')
        tool.chmod(0o700)
    (tmp_path / "meter file.csv").touch()
    subprocess.run(
        ["bash", "scripts/import-octopus.sh", "meter file.csv"], check=True, cwd=tmp_path
    )
    calls = (tmp_path / "calls").read_text()
    assert "octopus import " in calls and "report --measured" in calls and "sync" not in calls
    result = subprocess.run(["bash", "scripts/import-octopus.sh"], cwd=tmp_path, input=b"")
    assert result.returncode == 2
