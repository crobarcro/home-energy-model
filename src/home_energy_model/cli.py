import argparse
import os
from pathlib import Path

from . import credentials, octopus


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="Domestic energy modelling")
    parser.add_argument("--version", action="version", version="0.1.0")
    commands = parser.add_subparsers(dest="command", required=True)
    api = commands.add_parser("octopus").add_subparsers(dest="action", required=True)
    api.add_parser("status")
    api.add_parser(
        "check", help="Validate credential format offline, including a configured vault lookup"
    )
    api.add_parser("sync").add_argument("--full", action="store_true")
    api.add_parser("import").add_argument("csv", type=Path)
    for name in ("simulate", "report", "weather"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--site", type=Path, default=Path("config/site.example.yaml"))
        if name == "weather":
            cmd.add_argument("--provider", choices=["pvgis", "open-meteo"], default="pvgis")
            cmd.add_argument("--year", type=int, required=True)
            cmd.add_argument("--out", type=Path, required=True)
        else:
            cmd.add_argument("--tariffs", type=Path, default=Path("config/tariffs.example.yaml"))
            cmd.add_argument("--weather", type=Path)
            cmd.add_argument("--measured", action="store_true")
            cmd.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.command != "octopus":
        import yaml

        from .reporting import run
        from .solar import fetch_archive, fetch_weather

        site = yaml.safe_load(args.site.read_text())
        if args.command == "weather":
            fetch = fetch_weather if args.provider == "pvgis" else fetch_archive
            fetch(site, args.year, args.out)
            return
        tariffs = yaml.safe_load(args.tariffs.read_text())
        out = args.out or Path("reports/measured" if args.measured else "reports/synthetic")
        results = run(site, tariffs, out, octopus.load() if args.measured else None, args.weather)
        for name, cases in results.items():
            print(name, "year-one bill savings (GBP)")
            for mode, v in cases.items():
                print(f"  {mode:12} {v['saving']:8.2f}")
        print(out / "index.html")
        return
    try:
        if args.action == "status":
            values = octopus.load()
            print(
                "Environment fields present:",
                any(os.getenv(k) for k in (*credentials.FIELDS, credentials.BASIC)),
                "Zoho reference present:",
                credentials.REFERENCE.is_file(),
                "Stored:",
                len(values),
                "Missing since installation:",
                len(octopus.missing(values, octopus.START, octopus.now())),
            )
        elif args.action == "check":
            credentials.resolve()
            print("Credential format OK. No request sent to Octopus.")
        elif args.action == "sync":
            print(octopus.sync(full=args.full))
        else:
            print(octopus.import_csv(args.csv))
    except credentials.CredentialError as error:
        parser.error(str(error))
    except Exception:
        parser.error(
            "Collection failed. Check credentials, network, CSV format or conflicting intervals. Private details suppressed."
        )
