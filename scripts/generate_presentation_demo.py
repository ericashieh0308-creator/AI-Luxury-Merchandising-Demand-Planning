"""Refresh the approved public bundle exclusively from isolated repository fixtures."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from src.data.config import ROOT
from src.presentation.data import DEMO, compile_bundle, write_public_fixture


def main():
    with TemporaryDirectory() as work:
        root = Path(work)
        subprocess.run([sys.executable, "-m", "scripts.plan_phase45", "--fixture-only",
                        "--forecast-root", str(root / "forecast"), "--output", str(root / "planning")],
                       cwd=ROOT, check=True)
        planning = next(root.glob("planning/*/planning_model_manifest.json")).parent
        forecast = next(root.glob("forecast/simulated/*/standard/forecast_model_manifest.json")).parent
        write_public_fixture(DEMO, compile_bundle(planning, forecast))
    print("Approved synthetic fixture bundle refreshed.")


if __name__ == "__main__":
    main()
