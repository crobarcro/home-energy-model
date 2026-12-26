"""Public South Scotland rate snapshots and private interval reconciliation."""

import json
from datetime import time
from decimal import ROUND_HALF_EVEN, Decimal
from zoneinfo import ZoneInfo

import requests

from .octopus import STEP, timestamp, z

BASE = "https://api.octopus.energy/v1/products/"


def snapshot(folder, product, endpoint, start, end, registers=1, get=requests.get):
    """Use a new cache per date range. Reject partial or changing pagination."""
    code = f"E-{registers}R-{product}-N"
    url = f"{BASE}{product}/electricity-tariffs/{code}/{endpoint}/"
    folder.mkdir(parents=True, exist_ok=True)
    rows = []
    page = 1
    while True:
        path = folder / f"{code}-{endpoint}-{start.date()}-{end.date()}-{page}.json"
        if not path.exists():
            response = get(
                url,
                params=dict(period_from=z(start), period_to=z(end), page_size=250, page=page),
                timeout=30,
                allow_redirects=False,
            )
            if response.status_code != 200:
                raise ValueError("Rate endpoint rejected request")
            with path.open("xb") as f:
                f.write(response.content)
        body = json.loads(path.read_bytes())
        if page == 1:
            count = body["count"]
        if body["count"] != count or not body["results"]:
            raise ValueError("Rate pagination changed or empty")
        rows.extend(body["results"])
        if not body["next"]:
            if len(rows) != count:
                raise ValueError("Incomplete rates")
            break
        if len(rows) >= count:
            raise ValueError("Inconsistent rate pagination")
        page += 1
    return [r for r in rows if r.get("payment_method") in (None, "DIRECT_DEBIT")]


def intervals(rows, start, end, *, half_hourly=False):
    prices = {}
    for row in rows:
        left = timestamp(row["valid_from"])
        right = timestamp(row["valid_to"]) if row["valid_to"] else end
        if right <= left or (half_hourly and right - left != STEP):
            raise ValueError("Unexpected tariff interval")
        t = max(start, left)
        while t < min(end, right):
            key = (t, t + STEP)
            if key in prices:
                raise ValueError("Duplicate tariff interval")
            prices[key] = Decimal(str(row["value_inc_vat"]))
            t += STEP
    return prices


def bill(readings, units, standing):
    """Audit a complete UK civil-day span in December or across clock changes."""

    local = ZoneInfo("Europe/London")
    first, end = min(readings), max(readings) + STEP
    if any(t.astimezone(local).time() != time() for t in (first, end)):
        raise ValueError("Partial local day")
    if len(readings) * STEP != end - first:
        raise ValueError("Consumption gap")
    raw, rounded = Decimal(0), Decimal(0)
    daily = {}
    for t, value in readings.items():
        key = t, t + STEP
        if key not in units or key not in standing:
            raise ValueError("Unmatched UTC interval")
        day = t.astimezone(local).date()
        if daily.setdefault(day, standing[key]) != standing[key]:
            raise ValueError("Standing charge changed within a day")
        kwh = Decimal(str(value))
        raw += kwh * units[key]
        rounded += kwh.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN) * units[key]
    fixed = sum(daily.values())
    return dict(
        days=len(daily),
        energy=float(raw / 100),
        standing=float(fixed / 100),
        total=float((raw + fixed) / 100),
        rounded=float((rounded + fixed) / 100),
    )
