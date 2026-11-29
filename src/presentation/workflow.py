"""Build physically separated presentation products from completed packages."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from src.data.config import ROOT
from src.data.integration import ensure_private
from src.data.integration_cache import cache_key
from src.data.pipeline import digest
from src.forecasting.experiment import csv_file, json_file, text_file
from src.forecasting.snapshot import read_json
from src.presentation import powerbi, workbook
from src.presentation.data import DEMO, PRIVATE_SPEC, load_public, parse_table
from src.presentation.kpis import BI_MEASURES, reconcile, registry

WORKBOOK_NAME = "Luxury_Merchandising_Demand_Planning.xlsx"


def local_observed(root):
    latest = sorted(root.glob("*/planning_model_manifest.json"), key=lambda p: p.stat().st_mtime_ns, reverse=True)
    for path in latest:
        metadata = read_json(path)
        if metadata.get("public_export") is not False:
            raise ValueError("Planning package does not carry the private publication marker")
        if not metadata.get("observed_snapshot") or not metadata.get("observed_records"):
            continue
        csv_path = path.parent / "observed_commercial_performance.csv"
        if csv_path.name not in metadata["artifacts"]:
            raise ValueError("Observed data is missing from the completed planning manifest")
        rows = parse_table(path.parent, PRIVATE_SPEC, "OBSERVED")
        if len(rows) != metadata["observed_records"]:
            raise ValueError("Observed data count or provenance does not match the planning manifest")
        return metadata["observed_snapshot"], digest(csv_path), rows
    return None


def build(output, planning_root, *, public_only=False, progress=print):
    started = monotonic()
    ensure_private(output)
    bundle = load_public()
    observed = None if public_only else local_observed(planning_root)
    identity = {
        "public_bundle_sha256": digest(DEMO / "bundle.json"),
        "power_bi_compatibility": powerbi.compatibility_fingerprint(),
        "private_snapshot": observed[0] if observed else None,
        "private_observed_sha256": observed[1] if observed else None,
        "implementation_sha256": sha256("".join(
            digest(path) for path in sorted((ROOT / "src/presentation").glob("*.py"))
        ).encode()).hexdigest(),
    }
    key = cache_key(identity)
    destination = output / key
    manifest = destination / "presentation_data_manifest.json"
    if manifest.is_file():
        recorded = read_json(manifest)
        if recorded.get("identity") == identity and all((destination / name).is_file() and
                digest(destination / name) == checksum for name, checksum in recorded["artifacts"].items()):
            powerbi.validate(destination / "public/PowerBI")
            if observed:
                powerbi.validate(destination / "private/PowerBI")
            progress("Reusing the completed presentation package.")
            return destination
        raise ValueError("An existing completed package failed integrity checks. Use another output directory.")
    checks = reconcile(bundle["tables"])
    output.mkdir(parents=True, exist_ok=True)
    progress("Building the synthetic workbook and PBIP project.")
    with TemporaryDirectory(dir=output, prefix=".presentation-") as temporary:
        staged = Path(temporary) / "package"
        public = staged / "public"
        public.mkdir(parents=True)
        excel = workbook.build(public / WORKBOOK_NAME, bundle)
        bi = powerbi.build(public / "PowerBI", bundle)
        if set(path.name for path in public.iterdir()) != {WORKBOOK_NAME, "PowerBI"}:
            raise ValueError("Unexpected public presentation artifact")
        expected = {name + ".csv" for name in powerbi.normalize(bundle)[0]}
        if {path.name for path in (public / "PowerBI/Data").iterdir()} != expected:
            raise ValueError("Power BI public data file allowlist failed")
        if observed:
            progress("Building a separate private workbook and PBIP project.")
            private = staged / "private"
            private.mkdir()
            json_file(private / "private_data.json", {"data_class": "PRIVATE_LOCAL", "public_export": False,
                      "source_snapshot": observed[0], "observed": observed[2]})
            workbook.build(private / WORKBOOK_NAME, bundle, observed[2])
            powerbi.build(private / "PowerBI", bundle, observed[2])
        csv_file(staged / "kpi_registry.csv", registry(), ("metric",))
        dax = powerbi.measures()
        if not set(BI_MEASURES.values()) <= set(dax):
            raise ValueError("A canonical KPI has no Power BI measure")
        for check in checks:
            check["excel_default_cache_verified"] = True
            check["streamlit_canonical_value"] = check["canonical_python"]
            check["power_bi_static_measure"] = BI_MEASURES[check["metric"]]
            check["native_dax_executed"] = False
        csv_file(staged / "cross_platform_reconciliation.csv", checks, ("metric",))
        dictionary = ["# Power BI data dictionary", "", "F_* tables use the exact grain below.",
                      "Dimensions filter facts in one direction. Dates use week or month starts.",
                      "Observed facts, when present, are disconnected. Holdout and forward have distinct evaluation labels.",
                      "", "| Fact | Composite grain |", "|---|---|"]
        dictionary.extend(f"| F_{name} | {grain} |" for name, grain in powerbi.GRAINS.items()
                          if name in bundle["tables"])
        text_file(staged / "powerbi_data_dictionary.md", dictionary)
        text_file(staged / "dashboard_validation_report.md", [
            "# Dashboard validation report", "", f"Python reconciled {len(checks)} KPIs against synthetic planning outputs.",
            f"Excel has {excel['worksheets']} worksheets, {excel['formulas']} formula cells and {excel['cached_kpis']} reconciled default KPI caches.",
            "Excel formula references, named inputs and cached values were checked programmatically. Native Excel recalculation was not run.",
            f"Power BI has {bi['pages']} pages, {bi['visuals']} visuals, {bi['relationships']} relationships and {bi['measures']} explicit measures.",
            f"Microsoft JSON schemas passed for {bi['official_schema_documents']} generated public Power BI documents.",
            "PBIR layout, field bindings, model templates, foreign keys and query columns passed static validation.",
            "Power BI Desktop opening, refresh, rendering and native DAX evaluation require Windows verification.",
            "Streamlit uses the same canonical KPI function and synthetic bundle. UI initialization and interactive actions are tested separately.",
        ])
        json_file(staged / manifest.name, {"identity": identity, "public_mode": "Approved synthetic only",
                  "private_generated": bool(observed), "private_public_export": False,
                  "streamlit_entry_point": "streamlit_app.py", "workbook": excel, "power_bi": bi,
                  "kpi_count": len(checks), "artifacts": {path.relative_to(staged).as_posix(): digest(path)
                            for path in sorted(staged.rglob("*")) if path.is_file()}})
        try:
            staged.rename(destination)
        except OSError:
            if not (destination / manifest.name).exists():
                raise
    progress(f"Presentation products completed in {monotonic()-started:.1f}s.")
    return destination
