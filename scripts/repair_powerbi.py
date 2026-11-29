"""Rebuild and configure Power BI only, using completed presentation inputs."""

import argparse
from pathlib import Path
import os
import sys
from tempfile import TemporaryDirectory, mkdtemp

from scripts.configure_powerbi import configure
from src.data.config import ROOT
from src.data.integration import ensure_private
from src.data.integration_cache import cache_key
from src.data.pipeline import digest
from src.forecasting.experiment import json_file
from src.forecasting.snapshot import read_json
from src.presentation import powerbi
from src.presentation.data import DEMO, load_public
from src.presentation.kpis import reconcile
from src.presentation.workflow import local_observed


def available_private(phase6, planning):
    manifests = sorted(phase6.glob("*/presentation_data_manifest.json"),
                       key=lambda path: path.stat().st_mtime_ns, reverse=True)
    for manifest in manifests:
        value = read_json(manifest)
        if value.get("private_generated") is not True:
            continue
        path = manifest.parent / "private/private_data.json"
        checksum = value["artifacts"].get("private/private_data.json")
        if not path.is_file() or not checksum or digest(path) != checksum:
            raise ValueError("Existing private presentation data failed integrity checks")
        private = read_json(path)
        if (private.get("data_class") != "PRIVATE_LOCAL" or private.get("public_export") is not False
                or private.get("source_snapshot") != value["identity"].get("private_snapshot")
                or not private["observed"]):
            raise ValueError("Existing private presentation data failed source or policy validation")
        return checksum, private["observed"]
    prior = local_observed(planning)
    return None if prior is None else (prior[1], prior[2])


def repair(phase6, planning, output, validation_root, *, public_only=False):
    ensure_private(output)
    ensure_private(validation_root)
    bundle = load_public()
    kpis = reconcile(bundle["tables"])
    private = None if public_only else available_private(phase6, planning)
    inputs = {"approved_synthetic_sha256": digest(DEMO / "bundle.json"),
              "private_sha256": private[0] if private else None, "pbip_format": powerbi.PROJECT_FORMAT,
              "compatibility_sha256": powerbi.compatibility_fingerprint()}
    target = output / cache_key(inputs)[:20]
    output.mkdir(parents=True, exist_ok=True)
    modes = {"public": None} | ({"private": private[1]} if private else {})
    if target.exists():
        if read_json(target / "repair_manifest.json")["inputs"] != inputs:
            raise ValueError("Existing repair package does not match its input fingerprint")
        for mode in modes:
            powerbi.validate(target / mode / "PowerBI")
    else:
        with TemporaryDirectory(dir=output, prefix=".repair-") as temporary:
            staged = Path(temporary) / "p"
            staged.mkdir()
            projects = {mode: powerbi.build(staged / mode / "PowerBI", bundle, observed)
                        for mode, observed in modes.items()}
            json_file(staged / "repair_manifest.json", {"inputs": inputs, "projects": projects, "kpi_reconciliation": kpis})
            staged.rename(target)
    validation_root.mkdir(parents=True, exist_ok=True)
    local = Path(mkdtemp(dir=validation_root, prefix="r-"))
    configured = {mode: configure(target / mode / "PowerBI", local / mode) for mode in modes}
    return target, configured


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase6", type=Path, default=ROOT / "output/phase6")
    parser.add_argument("--planning", type=Path, default=ROOT / "output/phase45")
    parser.add_argument("--output", type=Path, default=ROOT / "output/pbi-premium")
    parser.add_argument("--validation-root", type=Path, default=ROOT / "output/pbi-premium-local")
    parser.add_argument("--public-only", action="store_true")
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args()
    try:
        if not args.no_open and sys.platform != "win32":
            raise ValueError("Power BI Desktop launch requires Windows. Use --no-open for static validation.")
        package, configured = repair(args.phase6, args.planning, args.output, args.validation_root,
                                     public_only=args.public_only)
        print(f"Premium portable Power BI package: {package}")
        print("Canonical KPI reconciliation passed against the synthetic presentation inputs.")
        for mode, path in configured.items():
            print(f"Fresh {mode} validation project: {path}")
        if not args.no_open:
            os.startfile(configured["public"])
            print("Public PBIP handed off to Power BI Desktop. Select Refresh to verify native loading and KPIs.")
        return 0
    except (OSError, ValueError, KeyError) as error:
        print(f"Power BI repair failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
