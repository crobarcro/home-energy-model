import subprocess


def test_cli_help():
    result = subprocess.run(["home-energy-model", "--help"], capture_output=True, text=True)

    assert result.returncode == 0, result.stderr
    assert "usage: home-energy-model" in result.stdout
