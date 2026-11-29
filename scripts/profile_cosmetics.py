"""Write a local-only feasibility profile for one cosmetics CSV."""

import argparse
import json
from pathlib import Path

from src.data.config import ROOT
from src.data.cosmetics import profile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    args = parser.parse_args()
    report = profile(args.csv)
    output = ROOT / "output" / "cosmetics-profile.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("Local profile written to output/cosmetics-profile.json")


if __name__ == "__main__":
    main()
