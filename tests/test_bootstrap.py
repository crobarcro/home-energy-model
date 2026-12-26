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
