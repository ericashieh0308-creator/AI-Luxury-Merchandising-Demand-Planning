"""Validate an existing retail snapshot and run private forecasting experiments."""

import argparse
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

from src.data.config import ROOT, load_config
from src.data.integration import run as integrate
from src.data.integration_discovery import discover
from src.data.integration_fixture import fixture
from src.forecasting.experiment import run
from src.forecasting.snapshot import InvalidSnapshot, candidate_snapshots

SOURCE_ERRORS = (OSError, ValueError, KeyError, TypeError, sqlite3.Error)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--snapshot-root", type=Path, default=ROOT / "output/phase22")
    parser.add_argument("--output", type=Path, default=ROOT / "output/phase3")
    parser.add_argument("--mode", choices=("quick", "standard", "research"), default="standard")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--fixture-only", action="store_true")
    args = parser.parse_args()

    def progress(message):
        print(message, flush=True)

    try:
        actual = 0
        if not args.fixture_only:
            candidates = [args.snapshot] if args.snapshot else candidate_snapshots(args.snapshot_root)
            for candidate in candidates:
                try:
                    path, actual = run(candidate, args.output, "OBSERVED", args.mode, args.workers, progress)
                except InvalidSnapshot as error:
                    progress(f"Actual snapshot could not be processed ({candidate.name}): {error}")
                    if args.snapshot:
                        raise
                    continue
                progress(f"Actual-source report: {path}")
                break
            else:
                progress("No valid actual core snapshot was located. Actual-source forecasting was not performed.")
        config = load_config(ROOT / "config/integration.toml")
        fashion = load_config(ROOT / "config/ingestion.toml")
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            stable_paths = fashion["paths"].copy()
            fixture(directory, config, fashion)
            # Discovery already supplies the temporary fixture paths. Keep them
            # out of the content identity so later runs resume the same fits.
            fashion["paths"] = stable_paths
            source = integrate(discover([directory], csv_only=True, mode="core"), config, fashion,
                               args.output / ".fixture-snapshots", mode="core", provenance="SIMULATED",
                               csv_only=True, progress=progress)
        path, synthetic = run(source, args.output, "SIMULATED", args.mode, args.workers, progress)
        progress(f"Synthetic validation report: {path}")
        progress(f"Completed experiments: {actual:,} actual-source, {synthetic:,} synthetic.")
        return 0
    except KeyboardInterrupt:
        progress("Forecasting interrupted. Completed experiment checkpoints were preserved.")
        return 130
    except SOURCE_ERRORS as error:
        print(f"Forecast workflow failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
