import json
import os
import shutil
import subprocess
import sys
from unittest.mock import Mock

import pytest

from home_energy_model import cli, octopus
from home_energy_model import credentials as c

EXAMPLE = {c.KEY: "demo-key", c.MPAN: "0" * 13, c.SERIAL: "EXAMPLE"}


@pytest.fixture
def vault(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for key in (*c.FIELDS, c.BASIC):
        monkeypatch.delenv(key, raising=False)
    c.REFERENCE.parent.mkdir()
    c.REFERENCE.write_text("1234\n")
    zv = tmp_path / "zv"
    zv.write_text(
        "#!/bin/sh\n"
        '[ "$*" = "get -id 1234 --output json --not-safe" ] || exit 1\n'
        "echo private-diagnostic >&2\ncat fixture\n"
    )
    zv.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    return tmp_path / "fixture"


def response(fields):
    columns = [dict(colname=k, value=v) for k, v in fields]
    return json.dumps(
        dict(secret=dict(secretData=["ignored-login"], customcolumn=dict(customcol=columns)))
    )


def test_private_pipe(vault, capsys, monkeypatch):
    vault.write_text(response(list(EXAMPLE.items()) + [("other", "unrelated")]))
    assert c.resolve() == EXAMPLE
    assert not any(k in os.environ for k in c.FIELDS)
    monkeypatch.setattr(sys, "argv", ["model", "octopus", "check"])
    cli.main()
    assert capsys.readouterr() == ("Credential format OK. No request sent to Octopus.\n", "")


@pytest.mark.parametrize("case", ["locked", "masked", "duplicate", "malformed", "missing"])
def test_errors_are_private(vault, capsys, monkeypatch, case):
    if case != "locked":
        fields = list(EXAMPLE.items())
        if case == "masked":
            fields[0] = (c.KEY, "*******")
        if case == "duplicate":
            fields.append(fields[0])
        if case == "missing":
            fields.pop()
        vault.write_text("private-error" if case == "malformed" else response(fields))
    monkeypatch.setattr(sys, "argv", ["model", "octopus", "check"])
    with pytest.raises(SystemExit):
        cli.main()
    out, err = capsys.readouterr()
    assert not out and "error:" in err
    assert all(v not in err for v in ("private-", "ignored-login", "1234", *EXAMPLE.values()))


def test_environment_never_mixes_with_zoho(vault, monkeypatch):
    monkeypatch.setattr(c, "_zoho", Mock(side_effect=AssertionError))
    monkeypatch.setenv(c.KEY, EXAMPLE[c.KEY])
    with pytest.raises(c.CredentialError):
        c.resolve()
    for k, v in EXAMPLE.items():
        monkeypatch.setenv(k, v)
    assert c.resolve() == EXAMPLE
    monkeypatch.setenv(c.BASIC, "placeholder")
    with pytest.raises(c.CredentialError):
        c.resolve()
    monkeypatch.delenv(c.KEY)
    get = Mock(return_value=Mock(status_code=403))
    with pytest.raises(ValueError):
        octopus.sync(end=octopus.START + octopus.STEP, get=get)
    request = Mock(headers={})
    assert get.call_args.kwargs["auth"](request).headers["Authorization"] == "Basic placeholder"


def test_cloud_helper_limits_inheritance(tmp_path):
    (tmp_path / "scripts").mkdir()
    shutil.copy("scripts/import-octopus.sh", tmp_path / "scripts")
    tools = tmp_path / ".venv/bin"
    tools.mkdir(parents=True)
    for name in ("python", "home-energy-model"):
        tool = tools / name
        tool.write_text(
            '#!/bin/sh\nif [ "$*" = "octopus sync --full" ]; then\n'
            '  test "$OCTOPUS_API_KEY" = demo-key || exit 1\n'
            "  echo sync >>calls\nelse\n"
            '  if env | grep -q "^OCTOPUS_"; then exit 2; fi\n'
            '  echo "$*" >>calls\nfi\n'
        )
        tool.chmod(0o700)
    subprocess.run(
        ["bash", "scripts/import-octopus.sh"],
        input=b"",
        cwd=tmp_path,
        check=True,
        env={"PATH": os.environ["PATH"], **EXAMPLE},
    )
    assert (tmp_path / "calls").read_text().endswith("sync\n-\nreport --measured\n")
