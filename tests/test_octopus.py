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


@pytest.fixture
def fake_meter(monkeypatch):
    for key, s in zip(["API_KEY", "MPAN", "METER_SERIAL"], ["dummy", "0" * 13, "TEST"]):
        monkeypatch.setenv("OCTOPUS_" + key, s)
    monkeypatch.delenv("OCTOPUS_BASIC_B64", raising=False)


def reply(rows, more=False):
    body = dict(
        count=len(rows) + int(more), results=rows, next="https://invalid.example" if more else None
    )
    return Mock(status_code=200, content=json.dumps(body).encode(), json=lambda: body)


def test_sync(tmp_path, fake_meter):
    calls = []

    def get(url, params, **kwargs):
        assert (
            url.startswith(o.HOST + "/v1/electricity-meter-points/")
            and not kwargs["allow_redirects"]
        )
        assert params["page"] == 1
        calls.append(params)
        if len(calls) == 1:
            return reply([row(160, 1)], True)
        return reply([row(0 if len(calls) == 2 else 160, 1)])

    end = o.START + 161 * o.STEP
    result = o.sync(tmp_path, end, get=get)
    assert result["missing"] == 159 and result["window_splits"] == 1
    assert calls[1]["period_to"] == calls[2]["period_from"]
    files = list((tmp_path / "raw").glob("*/*.json"))
    assert len(files) == 3
    before = files[0].read_bytes()
    assert o.sync(tmp_path, end, get=get)["overlap"] == 1
    assert calls[-1]["period_from"] == o.z(o.START + 16 * o.STEP)
    assert files[0].read_bytes() == before and len(o.load(tmp_path)) == 2


def test_duplicate_batch_recovered_without_offset(tmp_path, fake_meter):
    get = Mock(side_effect=[reply([row(1, 1), row(1, 1)]), reply([row(0, 1)]), reply([row(1, 1)])])
    r = o.sync(tmp_path, o.START + 2 * o.STEP, get=get)
    assert r["rows"] == 2 and r["missing"] == 0 and r["window_splits"] == 1
    with pytest.raises(ValueError):
        o.sync(tmp_path, o.START + o.STEP, get=Mock(return_value=reply([row(0, 1)] * 2)))
    assert len(o.load(tmp_path)) == 2


def test_month_windows_random_order_and_rollback(tmp_path, fake_meter):
    end = o.START + o.timedelta(days=32)

    def get(url, params, **kwargs):
        start = (o.timestamp(params["period_from"]) - o.START) // o.STEP
        stop = (o.timestamp(params["period_to"]) - o.START) // o.STEP
        assert stop - start <= params["page_size"]
        return reply([row(i, 1) for i in reversed(range(start, stop))])

    assert o.sync(tmp_path, end, get=get)["missing"] == 0
    assert len(list((tmp_path / "raw").glob("*/*.json"))) == 2
    get = Mock(side_effect=[reply([row(0, 42)]), reply([row(0, 12)])])
    with pytest.raises(ValueError):
        o.sync(tmp_path, end, full=True, get=get)
    assert o.load(tmp_path)[o.START] == 1


def test_csv_merge(tmp_path):
    path = Path("data/fixtures/synthetic_demand.csv")
    assert o.import_csv(path, tmp_path)["rows"] == 2
    assert o.import_csv(path, tmp_path)["duplicates"] == 2


def test_inclusive_end_and_paged_overlap(tmp_path, fake_meter, monkeypatch):
    monkeypatch.setenv("OCTOPUS_MPAN", "  " + "0" * 13 + "\n")

    def paged(records, more):
        body = dict(count=3, results=records, next="?page=2" if more else None)
        return Mock(status_code=200, content=json.dumps(body).encode(), json=lambda: body)

    get = Mock(
        side_effect=[
            paged([row(0, 0), row(1, 1)], True),
            paged([row(1, 1)], False),
            reply([row(0, 0), row(1, 1)]),
            reply([row(1, 1), row(2, 2)]),
        ]
    )
    result = o.sync(tmp_path, o.START + o.STEP * 2, get=get)
    assert result["window_splits"] == 1
    assert get.call_args_list[1].kwargs["params"]["page"] == 2
    assert o.load(tmp_path) == {o.START: 0, o.START + o.STEP: 1}
