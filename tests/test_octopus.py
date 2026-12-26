import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from home_energy_model import octopus as o


def row(i, v):
    t = o.START + o.STEP * i
    return dict(interval_start=o.z(t), interval_end=o.z(t + o.STEP), consumption=v)


def test_csv_and_dst():
    values, _ = o.read_csv(Path("data/fixtures/synthetic_demand.csv").read_bytes())
    assert len(values) == 2 and o.missing(values, o.START, o.START + 3 * o.STEP) == [
        o.START + 2 * o.STEP
    ]
    assert (
        o.timestamp("2026-10-25T01:00:00Z") - o.timestamp("2026-10-25T01:00:00+01:00") == 2 * o.STEP
    )
    assert o.parse([row(0, 1), row(0, 1)])[1] == 1
    for records in [
        [row(0, 1), row(0, 2)],
        [row(1, -1)],
        [row(1, "nan")],
        [row(1, 2) | {"interval_end": o.z(o.START)}],
    ]:
        with pytest.raises(ValueError):
            o.parse(records)
    with pytest.raises(ValueError):
        o.timestamp("2026-10-25T01:00:00")


def test_sync(tmp_path, monkeypatch):
    for key, s in zip(["API_KEY", "MPAN", "METER_SERIAL"], ["dummy", "0" * 13, "TEST"]):
        monkeypatch.setenv("OCTOPUS_" + key, s)
    monkeypatch.delenv("OCTOPUS_BASIC_B64", raising=False)
    calls = []

    def get(url, params, **kwargs):
        assert (
            url.startswith(o.HOST + "/v1/electricity-meter-points/")
            and not kwargs["allow_redirects"]
        )
        calls.append(params)
        first = params["page"] == 1
        body = dict(
            count=2,
            results=[row(0 if first else 160, 1)],
            next="https://invalid.example" if first else None,
        )
        return Mock(status_code=200, content=json.dumps(body).encode(), json=lambda: body)

    end = o.START + 161 * o.STEP
    assert o.sync(tmp_path, end, get=get)["missing"] == 159
    files = list((tmp_path / "raw").glob("*/*.json"))
    assert len(files) == 2
    before = files[0].read_bytes()
    with pytest.raises(ValueError):
        o.sync(tmp_path, end, get=get)
    assert calls[-1]["period_from"] == o.z(o.START + 16 * o.STEP)
    assert o.sync(tmp_path, end, full=True, get=get)["overlap"] == 2
    assert files[0].read_bytes() == before and len(o.load(tmp_path)) == 2


def test_csv_merge(tmp_path):
    path = Path("data/fixtures/synthetic_demand.csv")
    assert o.import_csv(path, tmp_path)["rows"] == 2
    assert o.import_csv(path, tmp_path)["duplicates"] == 2
