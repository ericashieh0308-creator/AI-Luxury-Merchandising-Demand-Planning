from contextlib import closing
from datetime import date, timedelta
import json
import sqlite3
from zipfile import ZipFile

import pytest

from src.data.config import ROOT, load_config
from src.data.phase2_fixture import make_fixture
from src.data.pipeline import FASHION_FILES, run
from src.data.retail import normalize_sales
from src.forecasting.readiness import historical_rows_as_of, series_readiness
from src.inventory.intervals import as_of, summarize


@pytest.fixture
def inputs(tmp_path):
    config = load_config(ROOT / "config" / "ingestion.toml")
    config["paths"]["output"] = str(tmp_path / "output")
    make_fixture(tmp_path, config)
    return config, tmp_path


def snapshot(config):
    return run(config, provenance="SIMULATED", progress=lambda _: None)


def read(directory, name):
    return json.loads((directory / name).read_text(encoding="utf-8"))


def test_pipeline_reconciliation_source_isolation_idempotence(inputs):
    config, _ = inputs
    target = snapshot(config)
    report = read(target, "reconciliation.json")
    assert report["input_provenance"] == "SIMULATED" and report["public_export"] is False
    assert all(value["balanced"] for value in report["files"].values())
    assert all(value["balanced"] for value in report["analytical_groups"].values())
    metrics = report["kpis"]["total"][0]
    assert (metrics["records"], metrics["reported_transactions"]) == (141, 141)
    assert (metrics["gross_units"], metrics["returned_units"], metrics["net_units"]) == (280, 1, 279)
    assert (metrics["gross_sales"], metrics["net_sales"], metrics["cogs"], metrics["gross_profit"]) == (
        280_000_000, 279_000_000, 111_600_000, 167_400_000
    )
    assert metrics["gross_margin_pct"] == 0.6
    assert metrics["average_selling_price"] == 100
    assert metrics["return_rate"] == pytest.approx(1 / 280)
    for key in ("full_price", "promotion", "markdown", "clearance"):
        assert metrics[f"{key}_sales_share"] == 0.25
    assert report["inventory"]["time_weighted_average_inventory"] == 4_000_000
    assert report["inventory"]["inventory_turnover"] == pytest.approx(27.9)
    assert report["inventory"]["gmroi"] == pytest.approx(41.85)
    with closing(sqlite3.connect(target / "planning.sqlite")) as db:
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("SELECT sku FROM retailer_product").fetchone() == ("DEMO-001",)
        assert db.execute("SELECT sku,brand FROM beauty_product").fetchone() == ("DEMO-001", "Demo Beauty")
        assert db.execute("SELECT COUNT(*) FROM beauty_event").fetchone() == (5,)
        assert "discard-me" not in "\n".join(db.iterdump())
        assert as_of(db, "DEMO-001", "DEMO-STORE", "2024-05-19", ["Sellable"]) == ("in_stock", 10, 4_000_000)
        assert as_of(db, "DEMO-001", "DEMO-STORE", "2024-05-20", ["Sellable"]) == ("missing", None, None)
    manifest = target / "manifest.json"
    assert snapshot(config) == target
    assert read(target, manifest.name)["snapshot_id"] == target.name
    first_manifest = manifest.read_bytes()
    config["paths"]["output"] = str(target.parent.parent / "fresh")
    fresh = snapshot(config)
    assert fresh.name == target.name
    assert (fresh / "manifest.json").read_bytes() == first_manifest
    for file in target.glob("*.json*"):
        assert file.read_bytes() == (fresh / file.name).read_bytes()
    readiness = read(target, "forecast-readiness.json")
    series = next(item for item in readiness["fashion"] if item["level"] == "sku")
    assert [horizon for horizon, value in series["horizons"].items() if value["eligible"]] == ["4"]
    assert not readiness["as_of_features_certified"]


def test_unknown_semantics_withholds_kpis(inputs):
    config, _ = inputs
    config["fashion"].update(currency="UNKNOWN", return_sign="unverified", interval_end="unverified")
    target = snapshot(config)
    report = read(target, "reconciliation.json")
    assert report["kpis"]["total"][0]["net_sales"] is None
    assert report["kpis"]["total"][0]["net_units"] is None
    assert report["inventory"]["inventory_value"] is None
    assert report["inventory"]["sku_store_days"]["missing"] == 140
    issues = {value["code"] for value in read(target, "quality.json")["issues"]}
    assert {"fashion_currency_unverified", "fashion_return_sign_unverified",
            "inventory_interval_boundaries_unverified"} <= issues


def test_intervals_overlap_gap_zero_negative_and_exclusive(inputs):
    config, directory = inputs
    inventory = directory / FASHION_FILES["inventory"]
    header, reference = inventory.read_text(encoding="utf-8").splitlines()
    row = reference.split(",")
    templates = [
        ("2024-01-01", "2024-01-03", 10, 400),
        ("2024-01-03", "2024-01-04", 0, 0),
        ("2024-01-04", "2024-01-06", -1, -40),
        ("2024-01-05", "2024-01-07", 10, 300),
    ]
    records = []
    for start, end, quantity, cost in templates:
        values = row.copy()
        values[:2] = [start, end]
        values[13:16] = [str(quantity), str(quantity * 100), str(cost)]
        records.append(",".join(values))
    inventory.write_text("\n".join([header, *records]) + "\n", encoding="utf-8")
    config["fashion"]["interval_end"] = "exclusive"
    target = snapshot(config)
    with closing(sqlite3.connect(target / "planning.sqlite")) as db:
        for day, expected in enumerate(["in_stock", "in_stock", "zero", "negative", "overlap",
                                         "in_stock", "missing"], start=1):
            assert as_of(db, "DEMO-001", "DEMO-STORE", f"2024-01-{day:02}", ["Sellable"])[0] == expected
        summary = summarize(db, ["Sellable"], "2024-01-01", "2024-01-08")["DEMO-001", "DEMO-STORE"]
        assert summary["days"] == {"missing": 1, "in_stock": 3, "zero": 1, "negative": 1, "overlap": 1}
        assert summary["priced_days"] == 3
        assert summary["average"] is None
    issues = {item["code"] for item in read(target, "quality.json")["issues"]}
    assert {"inventory_overlap_candidates", "negative_inventory", "zero_inventory_record",
            "inventory_cost_discrepancy", "missing_inventory_sku_store_days"} <= issues


def test_returns_and_sign_conflict(inputs):
    config, _ = inputs
    settings = config["fashion"] | {"return_sign": "signed"}
    row = {"day": "2024-01-01", "is_return": "yes", "quantity": "-2", "sales": "-200.125",
           "cogs": "-50", "transaction_count": "3"}
    result = normalize_sales(row, settings)
    assert (result["quantity"], result["sales"], result["cogs"]) == (-2, -2_001_250, -500_000)
    assert normalize_sales(row | {"quantity": "2"}, settings)["sign_conflict"]


def test_rows_rejected_and_duplicates_kept(inputs):
    config, directory = inputs
    sales = directory / FASHION_FILES["sales"]
    lines = sales.read_text(encoding="utf-8").splitlines()
    lines.extend([lines[1], lines[2].replace("2024-01-02", "bad-date")])
    sales.write_text("\n".join(lines) + "\n", encoding="utf-8")
    target = snapshot(config)
    results = read(target, "reconciliation.json")
    report = results["files"][sales.name]
    assert (report["source_records"], report["loaded_records"], report["rejected_records"]) == (143, 142, 1)
    assert report["duplicate_candidates"] == 1 and report["balanced"] and not report["complete"]
    assert results["kpis"]["total"][0]["net_sales"] is None


def test_schema_failure_has_no_committed_snapshot(inputs):
    config, directory = inputs
    sales = directory / FASHION_FILES["sales"]
    sales.write_text("bad,header\n", encoding="utf-8")
    with pytest.raises(ValueError, match="CSV schema invalid"):
        snapshot(config)
    assert list((directory / "output").iterdir()) == []


def test_loose_cosmetics_discovery(inputs):
    config, directory = inputs
    with ZipFile(directory / "beauty.zip") as archive:
        for name in archive.namelist():
            (directory / name.rsplit("/", 1)[-1]).write_bytes(archive.read(name))
    config["paths"]["cosmetics"] = str(directory)
    assert read(snapshot(config), "manifest.json")["files"][-1]["checksum_scope"] == "csv"


def test_point_in_time_and_holdout_guards():
    origin = date(2024, 2, 1)
    records = [
        {"max_observation_date": "2024-01-31", "available_date": origin},
        {"max_observation_date": "2024-02-02", "available_date": origin},
        {"max_observation_date": "2024-01-31", "available_date": date(2024, 2, 2)},
        {"max_observation_date": "2024-01-31"},
    ]
    assert historical_rows_as_of(records, origin) == records[:1]
    start = date(2024, 1, 1)
    weeks = [(start + timedelta(weeks=week)).isoformat() for week in range(20)]
    forecast = load_config(ROOT / "config" / "ingestion.toml")["forecast"]
    result = series_readiness(weeks, forecast, date(2024, 5, 19))
    assert result["horizons"]["4"] == {"development_origins": 5, "eligible": True}
    assert result["horizons"]["8"]["eligible"] is False
    assert result["at_least_one_year_contiguous"] is False
    assert series_readiness(weeks[:-1], forecast, date(2024, 5, 19))["terminal_run_weeks"] == 0


def test_multiple_statuses_do_not_sum_and_hierarchy_conflicts_are_flagged(inputs):
    config, directory = inputs
    inventory = directory / FASHION_FILES["inventory"]
    original = inventory.read_text(encoding="utf-8").splitlines()[1]
    with inventory.open("a", encoding="utf-8") as handle:
        handle.write(original.replace("Sellable", "Held").replace(",Accessories,", ",Other,", 1) + "\n")
    config["fashion"]["stock_statuses"].append("Held")
    target = snapshot(config)
    with closing(sqlite3.connect(target / "planning.sqlite")) as db:
        assert as_of(db, "DEMO-001", "DEMO-STORE", "2024-01-01", ["Held", "Sellable"]) == ("overlap", None, None)
        assert as_of(db, "DEMO-001", "DEMO-STORE", "2024-01-01", ["Sellable"])[1] == 10
    assert read(target, "reconciliation.json")["inventory"]["inventory_value"] is None
    assert "master_conflict_retailer_product_category" in {
        item["code"] for item in read(target, "quality.json")["issues"]
    }
    row = json.loads((target / "fashion-weekly-category.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert row["net_units"] is None


def test_custom_mapping_and_ambiguous_dates(inputs):
    config, directory = inputs
    sales = directory / FASHION_FILES["sales"]
    sales.write_text(sales.read_text(encoding="utf-8").replace("Transaction Date", "Business Day"), encoding="utf-8")
    config["fashion"]["sales_mapping"] = {"day": "Business Day"}
    assert read(snapshot(config), "reconciliation.json")["files"][sales.name]["loaded_records"] == 141
    from src.data.retail import parse_date
    with pytest.raises(ValueError, match="ambiguous"):
        parse_date("01/02/2024", ["%m/%d/%Y", "%d/%m/%Y"])
