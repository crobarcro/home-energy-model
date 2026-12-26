"""Scan the Git index before commit or in CI. Never echo matching lines."""

import re
import subprocess
from pathlib import Path

ALLOWED = {
    ".env.example",
    "config/site.example.yaml",
    "config/tariffs.example.yaml",
    "data/processed/.gitkeep",
    "data/raw/.gitkeep",
    "data/fixtures/synthetic_demand.csv",
    "data/fixtures/synthetic_poa.csv",
}
BLOCK = re.compile(
    r"(?im)(?:^\s*(?:export\s+)?(?:octopus_(?:api_key|basic_b64|mpan|meter_serial)|api_key|password|token)"
    r"\s*[:=][ \t]*[\"']?[^\s\"']|\b\d{13}\b|\bsk_live_[\w-]+|gh[pousr]_[\w]{20,}"
    r"|\bsk_test_[a-z0-9-]{8,}|github_pat_\w+|-----BEGIN [A-Z ]*PRIVATE KEY|\b[A-Z]\d{2}[A-Z]\d{6,10}\b"
    r"|/electricity-meter-points/\d+|authorization:\s*(?:basic|bearer)\s+[a-z0-9+/=]{12,})"
)


def unsafe(path, content):
    return (
        (
            path not in ALLOWED
            and (
                path.split("/")[0] in {"data", "config", "output", "outputs", "private", "reports"}
                or Path(path).name.startswith(".env")
                or path.lower().endswith(
                    (
                        ".csv",
                        ".json",
                        ".jsonl",
                        ".parquet",
                        ".db",
                        ".sqlite",
                        ".html",
                        ".pdf",
                        ".xlsx",
                        ".key",
                        ".pem",
                        ".log",
                    )
                )
            )
        )
        or bool(BLOCK.search(content))
        or "\x00" in content
    )


def index_is_safe():
    """Inspect the staged blob, even if the working file was edited after staging."""
    paths = subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0")
    for path in filter(None, paths):
        raw = subprocess.check_output(["git", "show", ":" + path])
        try:
            if unsafe(path, raw.decode()):
                return False
        except UnicodeDecodeError:
            return False
    return True


if __name__ == "__main__":
    if not index_is_safe():
        raise SystemExit(
            "Sensitive content or unexpected data file. Review staged files privately."
        )
