"""Prepare a local PBIP validation copy with an absolute data path."""

import argparse
from pathlib import Path
import os
import shutil
import sys

from src.data.config import ROOT
from src.data.integration import ensure_private
from src.presentation.powerbi import NAME, configure_expression, validate


def configure(source, destination):
    ensure_private(destination)
    validate(source)
    if destination.exists():
        raise ValueError("Choose a fresh local directory for the Desktop validation copy.")
    shutil.copytree(source, destination)
    configure_expression(destination, (destination / "Data").resolve())
    validate(destination)
    return destination / (NAME + ".pbip")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path)
    parser.add_argument("--destination", type=Path)
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    try:
        source = args.project
        if source is None:
            latest = max((ROOT / "output/phase6").glob("*/public/PowerBI"),
                         key=lambda path: path.stat().st_mtime_ns, default=None)
            if latest is None:
                raise ValueError("Build Phase 6 first or provide a project directory.")
            source = latest
        destination = args.destination or (ROOT / "output/powerbi-local" / source.parent.name / source.parent.parent.name)
        if (destination / (NAME + ".pbip")).exists() and not args.destination:
            project = destination / (NAME + ".pbip")
            validate(destination)
        else:
            project = configure(source, destination)
        print(f"Open the local validation copy in Power BI Desktop: {project}")
        if args.open:
            if sys.platform != "win32":
                raise ValueError("The native Desktop launch requires Windows.")
            os.startfile(project)
        return 0
    except (OSError, ValueError, KeyError) as error:
        print(f"Power BI setup failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
