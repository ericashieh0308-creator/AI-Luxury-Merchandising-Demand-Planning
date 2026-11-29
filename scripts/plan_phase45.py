"""Build the private Phase 4 and Phase 5 planning package."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

from src.ai.planning_copilot import respond
from src.data.config import ROOT, load_config
from src.forecasting.snapshot import read_json
from src.planning.workflow import forecast_contract, forecast_folders, run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-root", type=Path, default=ROOT / "output/phase22")
    parser.add_argument("--forecast-root", type=Path, default=ROOT / "output/phase3")
    parser.add_argument("--output", type=Path, default=ROOT / "output/phase45")
    parser.add_argument("--fixture-only", action="store_true")
    parser.add_argument("--question")
    args = parser.parse_args()

    def progress(message):
        print(message, flush=True)

    def valid_forecast():
        config = load_config(ROOT / "config/phase45.toml")
        for folder in forecast_folders(args.forecast_root, "simulated"):
            try:
                forecast_contract(folder, config)
                return folder
            except (OSError, ValueError, KeyError) as error:
                progress(f"Synthetic forecast candidate skipped: {error}")
        return None

    try:
        folder = valid_forecast()
        if folder is None:
            progress("No compatible completed synthetic forecast found. Running the Phase 3 fixture workflow.")
            subprocess.run([sys.executable, "-m", "scripts.forecast_phase3", "--fixture-only", "--output",
                            str(args.forecast_root.resolve()), "--mode", "standard"], cwd=ROOT, check=True)
            folder = valid_forecast()
            if folder is None:
                raise ValueError("The fixture run did not produce a compatible planning forecast.")
        progress("Using completed synthetic Phase 3 forecasts.")
        destination = run(folder, args.snapshot_root, args.forecast_root, args.output,
                          fixture_only=args.fixture_only, progress=progress)
        summary = read_json(destination / "planning_model_manifest.json")
        print(summary["observed_status"])
        changes = summary["simulated_holdout_change"]
        fill = changes["delta_vs_baseline_fill_rate"]
        fill_text = f"{fill*100:+.2f} percentage points" if fill is not None else "Unavailable"
        print(f"Simulated holdout versus baseline, fill rate {fill_text}, relevant cost "
              f"{changes['delta_vs_baseline_total_relevant_cost_cents']:+,} cents.")
        print(f"Private planning package: {destination}")
        print("Open executive_planning_brief.md and management_action_plan.md for the summary.")
        if args.question:
            entries = read_json(destination / "copilot_evidence_registry.json")["answers"]
            print(json.dumps(respond(args.question, entries), indent=2))
        return 0
    except KeyboardInterrupt:
        progress("Planning interrupted. Completed source and forecasting caches remain available.")
        return 130
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        print(f"Planning failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
