"""Build the synthetic presentation products and optional private views."""

import argparse
from pathlib import Path
import sys

from src.data.config import ROOT
from src.forecasting.snapshot import read_json
from src.presentation.powerbi import NAME
from src.presentation.workflow import WORKBOOK_NAME, build


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "output/phase6")
    parser.add_argument("--planning-root", type=Path, default=ROOT / "output/phase45")
    parser.add_argument("--public-only", action="store_true")
    args = parser.parse_args()
    try:
        path = build(args.output, args.planning_root, public_only=args.public_only)
        manifest = read_json(path / "presentation_data_manifest.json")
        print(f"Synthetic workbook: {path / 'public' / WORKBOOK_NAME}")
        print(f"Portable Power BI project: {path / 'public/PowerBI' / (NAME + '.pbip')}")
        if manifest["private_generated"]:
            print(f"Private products and observed JSON: {path / 'private'}")
        else:
            print("Private products were not built because no eligible local observed package was selected.")
        print(f"KPI reconciliation and validation: {path}")
        print("Launch Streamlit: .\\.venv\\Scripts\\python.exe -m streamlit run streamlit_app.py")
        print("Desktop validation: .\\.venv\\Scripts\\python.exe -m scripts.configure_powerbi --open")
        print("Then select Refresh in Power BI Desktop and check the report pages and headline KPIs.")
        return 0
    except (OSError, ValueError, KeyError) as error:
        print(f"Presentation build failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
