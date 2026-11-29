import csv
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from src.data.config import ROOT, load_config
from src.data.extended_retail import header_mapping
from src.data.integration import ensure_private, run
from src.data.integration_discovery import discover
from src.data.integration_fixture import fixture
from src.forecasting.extended_readiness import characterize, feature_registry


@pytest.fixture
def inputs(tmp_path):
    local = tmp_path / "Local Downloads"
    local.mkdir()
    config = load_config(ROOT / "config/integration.toml")
    fashion = load_config(ROOT / "config/ingestion.toml")
    fixture(local, config, fashion)
    return local, config, fashion


def execute(inputs, output=None, **kwargs):
    local, config, fashion = inputs
    return run(discover([local]), config, fashion, output or local.parent / "outputs",
               provenance="SIMULATED", progress=lambda _: None, **kwargs)


def report(snapshot, name):
    return json.loads((snapshot / name).read_text(encoding="utf-8"))


def csv_rows(path):
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_complete_execution_isolated_balanced_and_idempotent(inputs):
    snapshot = execute(inputs)
    assert execute(inputs) == snapshot
    profile = report(snapshot, "source_profile.json")
    assert profile["input_provenance"] == "SIMULATED" and not profile["public_export"]
    retail = profile["extended_retail"]
    assert (retail["loaded"], retail["skus"], retail["stores"], retail["observed_zero_rows"]) == (1960, 2, 1, 910)
    assert profile["other_domains"]["catalog"]["records"] == 1
    assert profile["other_domains"]["beauty"]["events"] == {"purchase": 5}
    rec = report(snapshot, "reconciliation_report.json")
    assert rec["extended_retail"]["balanced"]
    assert rec["extended_retail_commercial"]["gross_margin_percentage"] == 0.6
    assert all(group["balanced"] for group in rec["fashion"]["analytical_reconciliation"].values())
    with closing(sqlite3.connect(snapshot / "integration.sqlite")) as db:
        for table in ("extended_product", "retailer_product", "beauty_product", "catalog_snapshot"):
            assert db.execute(f"SELECT COUNT(*) FROM {table} WHERE sku='DEMO-001'").fetchone() == (1,)
        assert db.execute("SELECT DISTINCT provenance FROM planning_assumption").fetchall() == [("ASSUMPTION",)]
    governance = report(snapshot, "source_governance_report.json")
    assert len(governance["sources"]) == 5 and not governance["public_export"]
    readiness = csv_rows(snapshot / "forecasting_readiness.csv")
    assert len(readiness) == 24 and all(item["eligible"] == "True" for item in readiness)
    assert any(item["annual_seasonality_eligible"] == "True" for item in readiness)
    assert all(item["feature_availability_certified"] == "False" for item in readiness)
    assert any(item["pattern"] == "Intermittent" for item in csv_rows(snapshot / "demand_characterization.csv"))
    assert len((snapshot / "extended_weekly_observations.jsonl").read_text().splitlines()) == 8 * 140


def test_mapping_dry_run_and_ambiguous_discovery(inputs):
    local, config, fashion = inputs
    path = local / "sales_txn.csv"
    text = path.read_text()
    path.write_text(text.replace("sales_qty", "Observed Units", 1))
    config["retail"]["columns"]["units"] = "Observed Units"
    result = execute(inputs, dry_run=True)
    assert result["mapping"]["units"] == "Observed Units"
    assert not (local.parent / "outputs").exists()
    duplicate = local / "Other Download"
    duplicate.mkdir()
    (duplicate / "SALES_TXN.CSV").write_text(text)
    with pytest.raises(ValueError, match="Multiple candidates"):
        discover([local])
    assert discover([local], {"csv": path})["csv"] == path
    with pytest.raises(ValueError, match="Missing mapped fields"):
        header_mapping(["sku"], config["retail"]["columns"], {"sku", "units"})


def test_anomalies_missing_days_and_duplicates(inputs):
    local, config, _ = inputs
    path = local / "sales_txn.csv"
    rows = csv_rows(path)
    rows[0].update(historical_inventory_quantity="-3", discount_percentage="1.75")
    rows[2].update(historical_inventory_quantity="0", sales_qty="0")
    rows[4].update(sales_qty="-1")
    rows.pop(6)
    rows.append(rows[-1].copy())
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    snapshot = execute(inputs)
    quality = report(snapshot, "data_quality_report.json")
    assert {"negative_inventory", "discount_rate_out_of_range", "duplicate_business_key", "negative_unverified"} <= {
        item["code"] for item in quality["extended_retail"]
    }
    coverage = csv_rows(snapshot / "demand_characterization.csv")
    assert any(int(row["missing_days"]) == 1 for row in coverage if row["level"] == "sku_store")
    assert any(row["potential_stockout_zero"] == "1" for row in coverage)
    readiness = csv_rows(snapshot / "forecasting_readiness.csv")
    assert all(row["eligible"] == "False" for row in readiness if row["key"] == "EXT-002")
    assert any(row["eligible"] == "True" for row in readiness if row["key"] == "DEMO-001")
    assert report(snapshot, "reconciliation_report.json")["extended_retail_commercial"]["gross_margin"] is None
    assert report(snapshot, "reconciliation_report.json")["extended_retail"]["balanced"]


def test_unknown_semantics_and_optional_failure_do_not_block_primary(inputs):
    local, config, _ = inputs
    for path in (local / "beauty.zip", local / "retail_inventory_ml_apl.csv", local / "retail_sales_ml_apl.csv"):
        path.unlink()
    (local / "sephora_catalog_2026_11.csv").write_text("not_a_catalog\nexample\n")
    config["retail"].update(unit="UNKNOWN", currency="UNKNOWN", grain_verified=False)
    snapshot = execute(inputs)
    profile = report(snapshot, "source_profile.json")
    assert profile["extended_retail"]["loaded"] == 1960
    assert profile["other_domains"]["fashion"]["status"] == "Unavailable"
    assert profile["other_domains"]["beauty"]["status"] == "Unavailable"
    assert profile["other_domains"]["catalog"]["status"] == "Rejected optional input"
    assert all(row["eligible"] == "False" for row in csv_rows(snapshot / "forecasting_readiness.csv"))
    with pytest.raises(ValueError, match="Git-ignored"):
        ensure_private(ROOT / "docs")


def test_parquet_equivalence_and_single_ingestion(inputs):
    pa = pytest.importorskip("pyarrow")
    parquet = pytest.importorskip("pyarrow.parquet")
    local, _, _ = inputs
    rows = csv_rows(local / "sales_txn.csv")
    alternate = local / "sales_txn.parquet"
    parquet.write_table(pa.Table.from_pylist(list(reversed(rows))), alternate)
    default = execute(inputs)
    preferred = execute(inputs, preference="parquet")
    for snapshot in (default, preferred):
        retail = report(snapshot, "source_profile.json")["extended_retail"]
        assert retail["loaded"] == 1960 and retail["format_comparison"] == "Verified equivalent"
    assert report(default, "manifest.json")["inputs"][0]["extended_retail_role"] == "selected"
    (local / "sales_txn.csv").unlink()
    assert report(execute(inputs), "source_profile.json")["extended_retail"]["loaded"] == 1960
    with (local / "sales_txn.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows[:-1])
    with pytest.raises(ValueError, match="not equivalent"):
        execute(inputs)


def test_demand_patterns_and_no_historical_feature_eligibility():
    assert characterize([1, 1, 1])["pattern"] == "Smooth"
    assert characterize([0, 2, 0, 2])["pattern"] == "Intermittent"
    assert characterize([1, 1, 10])["pattern"] == "Erratic"
    assert characterize([0, 1, 0, 1, 0, 10])["pattern"] == "Lumpy"
    assert characterize([0, 0])["adi"] is None
    fields = ("latest_inventory", "last_sale", "last_replenishment", "aging", "discontinued", "discount")
    entries = {entry["feature"]: entry for entry in feature_registry({field: field for field in fields})}
    for field in fields:
        assert entries[field]["forecast_origin_eligibility"] == "Excluded"


def test_csv_only_ignores_alternate_files_and_preserves_optional_domains(inputs):
    local, config, fashion = inputs
    csv_file = local / "sales_txn.csv"
    alternate = local / "sales_txn.parquet"
    alternate.write_bytes(b"not a readable Parquet file")
    nested = local / "Duplicate"
    nested.mkdir()
    (nested / alternate.name).write_bytes(b"second unreadable file")
    output = local.parent / "outputs"
    original = {path: path.read_bytes() for path in (csv_file, alternate, nested / alternate.name)}

    with pytest.raises(ValueError, match="Multiple candidates"):
        discover([local])
    sources = discover([local], csv_only=True)
    assert sources["parquet"] is None
    snapshot = run(sources, config, fashion, output, csv_only=True, provenance="SIMULATED")
    assert snapshot != run(sources, config, fashion, output, provenance="SIMULATED")
    governance = report(snapshot, "source_governance_report.json")
    policy = governance["extended_retail_input_policy"]
    assert policy["authoritative_format"] == "CSV"
    assert policy["selected_file"] == csv_file.name
    assert policy["comparison_status"].startswith("Unresolved")
    assert not governance["public_export"]
    assert not any(entry["role"] == "parquet" for entry in report(snapshot, "manifest.json")["inputs"])
    assert set(report(snapshot, "source_profile.json")["other_domains"]) == {
        "fashion", "beauty", "catalog", "synthetic",
    }
    assert all(path.read_bytes() == content for path, content in original.items())
    with pytest.raises(ValueError, match="cannot be combined"):
        discover([local], {"parquet": alternate}, csv_only=True)
    with pytest.raises(ValueError, match="requires sales_txn.csv"):
        run(sources | {"csv": None}, config, fashion, output, csv_only=True)


def test_comparison_diagnostics(tmp_path):
    pa = pytest.importorskip("pyarrow")
    parquet = pytest.importorskip("pyarrow.parquet")
    from src.data.extended_retail import comparison_difference

    first = tmp_path / "sales_txn.csv"
    second = tmp_path / "sales_txn.parquet"
    first.write_text("date,units\n2024-01-01,1.00\n", encoding="utf-8")
    with closing(sqlite3.connect(":memory:")) as db:
        for rows, expected in (
            ([{"date": "2024-01-01", "value": "1.00"}], "Column names differ"),
            ([{"date": "2024-01-01", "units": "1.00"}] * 2, "Row counts differ"),
            ([{"date": "2024-01-01", "units": "1.0"}], "normalized row values differ"),
            ([{"date": "2024-01-01", "units": "1.00"}], None),
        ):
            parquet.write_table(pa.Table.from_pylist(rows), second)
            difference = comparison_difference(db, first, second)
            if expected:
                assert expected in difference
            else:
                assert difference is None
