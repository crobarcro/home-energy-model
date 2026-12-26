"""Local, read-only electricity import collection. No account endpoint."""

import csv
import io
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import requests
from requests.auth import AuthBase, HTTPBasicAuth

from . import credentials

UTC = timezone.utc
START = datetime(2026, 11, 29, tzinfo=UTC)
STEP = timedelta(minutes=30)
HOST = "https://api.oegb-kraken.energy"
DATA = Path("data")
FIELDS = ("interval_start", "interval_end", "consumption")


def timestamp(s):
    t = datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
    if t.utcoffset() is None:
        raise ValueError("Timezone required")
    t = t.astimezone(UTC)
    if t.minute not in (0, 30) or t.second or t.microsecond:
        raise ValueError("Not half-hour aligned")
    return t


def z(t):
    return t.isoformat().replace("+00:00", "Z")


def parse(rows):
    out = {}
    duplicates = 0
    for row in rows:
        start = timestamp(row["interval_start"])
        if timestamp(row["interval_end"]) != start + STEP:
            raise ValueError("Wrong interval duration")
        v = float(row["consumption"])
        if not math.isfinite(v) or v < 0:
            raise ValueError("Invalid import")
        if start in out:
            if out[start] != v:
                raise ValueError("Conflicting readings in one batch")
            duplicates += 1
        out[start] = v
    return out, duplicates


def read_csv(raw):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    names = {s.strip().lower(): s for s in reader.fieldnames or []}

    def get(*options):
        return next((names[k] for k in options if k in names), None)

    keys = [
        get("interval_start", "start"),
        get("interval_end", "end"),
        get("consumption", "consumption (kwh)", "kwh"),
    ]
    if None in keys:
        raise ValueError("CSV headers not recognised")
    return parse(dict(zip(FIELDS, [r[k] for k in keys])) for r in reader)


def load(root=DATA):
    file = root / "processed" / "consumption.csv"
    return read_csv(file.read_bytes())[0] if file.exists() else {}


def missing(values, start, end):
    return [
        start + i * STEP for i in range((end - start) // STEP) if start + i * STEP not in values
    ]


def now():
    t = datetime.now(UTC)
    return t.replace(minute=t.minute // 30 * 30, second=0, microsecond=0)


def stamp():
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")


def save(root, values, end):
    folder = root / "processed"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    gaps = missing(values, START, end)
    for name, headers, rows in [
        ("missing", ["interval_start"], ((z(i),) for i in gaps)),
        ("consumption", FIELDS, ((z(i), z(i + STEP), values[i]) for i in sorted(values))),
    ]:
        tmp = folder / (stamp() + ".tmp")
        with tmp.open("x", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            writer.writerows(rows)
        tmp.replace(folder / (name + ".csv"))
    return len(gaps)


def archive(root):
    folder = root / "raw" / stamp()
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    return folder


def import_csv(path, root=DATA):
    raw = Path(path).read_bytes()
    fresh, dupes = read_csv(raw)
    old = load(root)
    if any(old[k] != fresh[k] for k in old.keys() & fresh.keys()):
        raise ValueError("CSV conflicts with existing readings")
    with (archive(root) / "source.csv").open("xb") as f:
        f.write(raw)
    return dict(
        rows=len(fresh),
        duplicates=dupes + len(old.keys() & fresh.keys()),
        missing=save(root, old | fresh, now()),
    )


class ProxyBasic(AuthBase):
    def __init__(self, placeholder):
        self.placeholder = placeholder

    def __call__(self, request):
        request.headers["Authorization"] = "Basic " + self.placeholder
        return request


def sync(root=DATA, end=None, full=False, get=requests.get):
    values = credentials.resolve()
    mpan, serial = values[credentials.MPAN], values[credentials.SERIAL]
    auth = (
        ProxyBasic(values[credentials.BASIC])
        if credentials.BASIC in values
        else HTTPBasicAuth(values[credentials.KEY], "")
    )
    url = f"{HOST}/v1/electricity-meter-points/{mpan}/meters/{serial}/consumption/"
    old = load(root)
    end = end or now()
    recent = [i for i in old if START <= i < end]
    begin = START if full or not recent else max(START, max(recent) - timedelta(days=3))
    if end <= begin:
        raise ValueError("Empty collection window")
    folder = archive(root)
    # Keep requests bounded. Offset pages may overlap even within one snapshot.
    fresh = {}
    requests_sent = 0
    retries = 0

    def read_window(left, right, depth=0):
        nonlocal requests_sent, retries
        rows = []
        page = 1
        count = None
        while True:
            response = get(
                url,
                params=dict(
                    period_from=z(left),
                    period_to=z(right),
                    order_by="period",
                    page_size=1500,
                    page=page,
                ),
                auth=auth,
                timeout=(10, 40),
                allow_redirects=False,
            )
            if response.status_code != 200:
                raise ValueError("Consumption endpoint refused request")
            requests_sent += 1
            with (folder / f"{requests_sent:05}.json").open("xb") as f:
                f.write(response.content)
            body = response.json()
            if count is None:
                count = body["count"]
            if count != body["count"]:
                break
            rows.extend(body["results"])
            if not body["next"] or not body["results"] or len(rows) >= count:
                break
            # Only use the expected page number. Never send auth to a supplied URL.
            if parse_qs(urlsplit(body["next"]).query).get("page") != [str(page + 1)]:
                break
            page += 1
        values, dupes = parse(rows)
        if any(k < left or k > right for k in values):
            raise ValueError("Unexpected interval")
        # Some responses include an interval starting exactly at period_to.
        # Count it above, but only its owning half-open window can import it.
        values.pop(right, None)
        if body["next"] or len(rows) != count or count != body["count"] or dupes:
            slots = (right - left) // STEP
            if slots <= 1 or depth >= 11:
                raise ValueError("Cannot obtain distinct intervals")
            retries += 1
            middle = left + (slots // 2) * STEP
            read_window(left, middle, depth + 1)
            read_window(middle, right, depth + 1)
            return
        fresh.update(values)

    left = begin
    while left < end:
        right = min(end, left + timedelta(days=30))
        read_window(left, right)
        left = right
    common = old.keys() & fresh.keys()
    return dict(
        rows=len(fresh),
        window_splits=retries,
        overlap=len(common),
        corrected=sum(old[k] != fresh[k] for k in common),
        missing=save(root, old | fresh, end),
    )
