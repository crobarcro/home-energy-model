"""Run against tracked files. Never echo matching lines."""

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
    r"|github_pat_\w+|-----BEGIN [A-Z ]*PRIVATE KEY|\b[A-Z]\d{2}[A-Z]\d{6,10}\b"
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


if __name__ == "__main__":
    paths = subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0")
    if any(unsafe(p, Path(p).read_text()) for p in paths if p):
        raise SystemExit(
            "Sensitive content or unexpected data file. Review tracked files privately."
        )
