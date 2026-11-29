"""Inspect or integrate local sources into a private analytical snapshot."""

import argparse
import csv
from importlib.util import find_spec
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from src.data.config import ROOT, load_config, load_layered_config
from src.data.integration import run
from src.data.integration_discovery import discover
from src.data.integration_fixture import fixture


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--fashion-config", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "output/phase22")
    parser.add_argument("--search", action="append", type=Path, default=[])
    parser.add_argument("--downloads", type=Path, default=Path.home() / "Downloads")
    for name in ("csv", "parquet", "sales", "inventory", "cosmetics", "catalog"):
        parser.add_argument(f"--{name}", type=Path)
    parser.add_argument("--mode", choices=("core", "all", "beauty", "catalog"), default="core")
    parser.add_argument("--prefer", choices=("csv", "parquet"), default="csv")
    parser.add_argument("--csv-only", action="store_true", help="Use CSV as the authoritative Extended Retail input.")
    parser.add_argument("--install-parquet", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--fixture", action="store_true")
    return parser.parse_args()


def main():
    args = arguments()
    try:
        config = load_layered_config(ROOT / "config/integration.toml", args.config)
        fashion = load_layered_config(ROOT / "config/ingestion.toml", args.fashion_config)
        if args.csv_only and (args.parquet or args.prefer == "parquet"):
            raise ValueError("CSV-only mode cannot be combined with Parquet selection.")
        if (args.mode == "core" and (args.cosmetics or args.catalog)
                or args.mode == "beauty" and args.catalog
                or args.mode == "catalog" and args.cosmetics):
            raise ValueError("Use the matching optional mode or --mode all for the supplied optional inputs.")
        csv_only = args.csv_only or (args.mode == "core" and not args.parquet and args.prefer == "csv")
        flags = {"preference": args.prefer, "dry_run": args.dry_run, "csv_only": csv_only, "mode": args.mode,
                 "progress": lambda message: print(message, flush=True)}
        if args.fixture:
            # Use canonical fixture schemas regardless of local mapping overrides.
            config = load_config(ROOT / "config/integration.toml")
            fashion = load_config(ROOT / "config/ingestion.toml")
            with TemporaryDirectory() as work:
                fixture(Path(work), config, fashion)
                result = run(discover([Path(work)], csv_only=csv_only, mode=args.mode), config, fashion, args.output, provenance="SIMULATED", **flags)
        else:
            sibling = ROOT.parent / "Luxury-Beauty-Commercial-Intelligence"
            roots = [ROOT / "data", args.downloads, *args.search]
            if args.mode in {"all", "catalog"}:
                roots.append(sibling / "data")
            explicit = {key: getattr(args, key) for key in ("csv", "parquet", "sales", "inventory", "cosmetics", "catalog")}
            sources = discover(roots, explicit, csv_only=csv_only, mode=args.mode)
            needs_parquet = sources["parquet"] is not None or (sources["catalog"] and sources["catalog"].suffix.lower() == ".parquet")
            if needs_parquet and args.install_parquet and find_spec("pyarrow") is None:
                if sys.prefix == sys.base_prefix:
                    raise ValueError("Install Parquet dependencies in a virtual environment")
                print("Installing the pinned optional Parquet reader", flush=True)
                subprocess.run([sys.executable, "-m", "pip", "install", "-r",
                                str(ROOT / "requirements-parquet.txt")], check=True)
            result = run(sources, config, fashion, args.output, **flags)
        if args.dry_run:
            print(json.dumps(result, indent=2))
        else:
            print((result / "executive_data_readiness.md").read_text(encoding="utf-8"))
            print(f"Private snapshot: {result}")
        return 0
    except KeyboardInterrupt:
        print("Integration interrupted. Completed source caches are available for the next run.", file=sys.stderr)
        return 130
    except (OSError, ValueError, TypeError, KeyError, csv.Error, sqlite3.Error, BadZipFile, subprocess.CalledProcessError) as error:
        print(f"Integration failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
