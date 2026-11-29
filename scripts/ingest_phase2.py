"""Run the private enterprise pipeline with Python 3.12."""

import argparse
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from src.data.config import ROOT, load_config
from src.data.phase2_fixture import make_fixture
from src.data.pipeline import run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config" / "ingestion.toml")
    parser.add_argument("--fashion", type=Path)
    parser.add_argument("--cosmetics", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--fixture", action="store_true")
    args = parser.parse_args()
    try:
        config = load_config(args.config)
        for key in ("fashion", "cosmetics", "output"):
            if getattr(args, key) is not None:
                config["paths"][key] = str(getattr(args, key).resolve())
        if args.fixture:
            with TemporaryDirectory() as work:
                make_fixture(Path(work), config)
                destination = run(config, provenance="SIMULATED")
        else:
            destination = run(config)
        print(f"Private snapshot: {destination}")
        return 0
    except (OSError, ValueError, BadZipFile, sqlite3.Error, KeyError, TypeError) as error:
        print(json.dumps({"severity": "CRITICAL", "event": "fatal_ingestion_failure", "message": str(error)}),
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
