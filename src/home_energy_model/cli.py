import argparse
import os
from pathlib import Path

from . import octopus


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="Domestic energy modelling")
    parser.add_argument("--version", action="version", version="0.1.0")
    commands = parser.add_subparsers(dest="command", required=True)
    api = commands.add_parser("octopus").add_subparsers(dest="action", required=True)
    api.add_parser("status")
    api.add_parser("sync").add_argument("--full", action="store_true")
    api.add_parser("import").add_argument("csv", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "status":
            values = octopus.load()
            print(
                "Configured:",
                octopus.configured(),
                "Stored:",
                len(values),
                "Missing since installation:",
                len(octopus.missing(values, octopus.START, octopus.now())),
            )
        elif args.action == "sync":
            print(octopus.sync(full=args.full))
        else:
            print(octopus.import_csv(args.csv))
    except Exception:
        parser.error(
            "Collection failed. Check credentials, network, CSV format or conflicting intervals. Private details suppressed."
        )
