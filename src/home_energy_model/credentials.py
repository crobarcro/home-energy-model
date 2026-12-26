"""Resolve a single credential source only for explicit Octopus operations."""

import json
import os
import re
import subprocess
from pathlib import Path

KEY = "OCTOPUS_API_KEY"
BASIC = "OCTOPUS_BASIC_B64"
MPAN = "OCTOPUS_MPAN"
SERIAL = "OCTOPUS_METER_SERIAL"
FIELDS = (KEY, MPAN, SERIAL)
REFERENCE = Path("private/zoho-id")


class CredentialError(Exception):
    """Only fixed, non-sensitive messages may reach the CLI."""


def _zoho():
    try:
        record = REFERENCE.read_text().strip()
        if not re.fullmatch("[0-9]{1,32}", record):
            raise ValueError
        # The CLI unmasks the entire entry. Keep it in a private pipe, never a log.
        result = subprocess.run(
            ["zv", "get", "-id", record, "--output", "json", "--not-safe"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=30,
        )
        columns = json.loads(result.stdout)["secret"]["customcolumn"]["customcol"]
        values = {}
        for column in columns:
            name = column["colname"]
            if name in FIELDS:
                if name in values:
                    raise ValueError
                values[name] = column["value"]
        return values
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        raise CredentialError(
            "Zoho lookup failed. Check the saved reference, run zv unlock and retry."
        ) from None


def resolve():
    values = {k: os.environ[k] for k in (*FIELDS, BASIC) if os.getenv(k)}
    if not values and REFERENCE.is_file():
        values = _zoho()
    if isinstance(values.get(MPAN), str):
        values[MPAN] = values[MPAN].strip()
    if (
        set(values) not in (set(FIELDS), {BASIC, MPAN, SERIAL})
        or any(
            not isinstance(v, str)
            or not v.isascii()
            or not v.isprintable()
            or not v.strip("*")
            or " " in v
            for v in values.values()
        )
        or not re.fullmatch(r"[0-9]{13}", values[MPAN])
        or not re.fullmatch(r"[a-zA-Z0-9-]{1,32}", values[SERIAL])
    ):
        raise CredentialError(
            "Missing, masked, invalid or mixed Octopus credentials. Check all three fields."
        )
    return values
