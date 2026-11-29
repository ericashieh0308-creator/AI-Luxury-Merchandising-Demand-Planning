from contextlib import closing
import csv as csv_module
import json
from pathlib import Path
import sqlite3

import pytest

from src.data import integration
from src.data.config import ROOT, load_config, load_layered_config
from src.data.integration_discovery import discover
from src.data.integration_fixture import production_schema_fixture


def report(snapshot, name):
    return json.loads((snapshot / name).read_text(encoding="utf-8"))


@pytest.fixture
def production_inputs(tmp_path):
    csv = tmp_path / "sales_txn.csv"
    production_schema_fixture(csv)
    config = load_config(ROOT / "config/integration.toml")
    fashion = load_config(ROOT / "config/ingestion.toml")
    return csv, config, fashion


def test_supplied_schema_is_recognized_and_preserves_unverified_semantics(production_inputs):
    csv, config, fashion = production_inputs
    sources = discover([csv.parent], csv_only=True)
    snapshot = integration.run(sources, config, fashion, csv.parent / "results",
                               csv_only=True, provenance="SIMULATED")
    profile = report(snapshot, "source_profile.json")["extended_retail"]
    preflight = report(snapshot, "ingestion_preflight.json")["primary"]
    assert preflight["schema_profile"] == "extended_retail_v1"
    assert len(preflight["headers"]) == len(preflight["mapping"]) == 25
    assert preflight["sampled_records"] == 2
    assert preflight["null_representations"] == {"null": 2}
    assert not preflight["warnings"]
    assert profile["discount_rate_convention_unverified"]
    assert profile["loaded"] == 2
    assert profile["first"] == "2024-02-01" and profile["last"] == "2024-02-13"
    assert report(snapshot, "reconciliation_report.json")["extended_retail_commercial"]["currency"] == "UNKNOWN"
    assert report(snapshot, "source_governance_report.json")["extended_retail_input_policy"]["comparison_status"].startswith("Unresolved")
    with closing(sqlite3.connect(snapshot / "integration.sqlite")) as db:
        assert db.execute("SELECT sku,revenue,discount_rate FROM extended_observation ORDER BY source_record").fetchall() == [
            ("0001", 12_000_000, None), ("0001", -6_000_000, None),
        ]
        assert db.execute("SELECT state FROM extended_observation ORDER BY source_record").fetchall() == [
            ("positive_sales",), ("return_policy_unverified",),
        ]


def test_partial_bom_override_preserves_defaults_and_wins_over_recognition(production_inputs):
    csv, _, fashion = production_inputs
    with csv.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv_module.reader(handle))
    rows[0][8] = "ALTERNATE_QTY"
    with csv.open("w", encoding="utf-8-sig", newline="") as handle:
        csv_module.writer(handle).writerows(rows)
    override = csv.parent / "integration.local.toml"
    override.write_text('[retail.columns]\nunits = "ALTERNATE_QTY"\n', encoding="utf-8-sig")
    config = load_layered_config(ROOT / "config/integration.toml", override)
    preview = integration.run(discover([csv.parent]), config, fashion, csv.parent / "results", dry_run=True)
    assert preview["mapping"]["units"] == "ALTERNATE_QTY"
    assert preview["mapping"]["day"] == "TXN_DT"
    assert config["retail"]["currency"] == "UNKNOWN"
    assert not (csv.parent / "results").exists()


@pytest.mark.parametrize(("defect", "message"), [
    ("duplicate", "Duplicate source headers"),
    ("unsupported", "Missing mapped fields"),
    ("encoding", "decode"),
    ("configuration", "must be a TOML boolean"),
    ("disk", "Insufficient free disk space"),
])
def test_primary_preflight_fails_before_hashing(production_inputs, monkeypatch, defect, message):
    csv, config, fashion = production_inputs
    if defect == "duplicate":
        csv.write_text("TXN_DT,STORE,PRODUCT_NO,QTY_SOLD, qty_sold\n", encoding="utf-8")
    elif defect == "unsupported":
        csv.write_text("a,b\n1,2\n", encoding="utf-8")
    elif defect == "encoding":
        csv.write_bytes(b"TXN_DT,STORE,PRODUCT_NO,QTY_SOLD\r\n\x81")
    elif defect == "configuration":
        config["retail"]["grain_verified"] = "false"
    else:
        from types import SimpleNamespace
        monkeypatch.setattr(integration.shutil, "disk_usage", lambda _: SimpleNamespace(free=0))

    def unexpected_hash(_: Path):
        pytest.fail("Hashed an input before successful preflight")

    monkeypatch.setattr(integration, "digest", unexpected_hash)
    with pytest.raises(ValueError, match=message):
        integration.run(discover([csv.parent]), config, fashion, csv.parent / "results")


def test_optional_schema_encoding_and_discovery_failures_are_reported(production_inputs):
    csv, config, fashion = production_inputs
    (csv.parent / "retail_sales_ml_apl.csv").write_text("wrong,columns\n", encoding="utf-8")
    (csv.parent / "sephora_catalog.csv").write_bytes(b"\x81")
    for root in (csv.parent / "download1", csv.parent / "download2"):
        root.mkdir()
        (root / "retail_inventory_ml_apl.csv").write_text("x\n", encoding="utf-8")
    snapshot = integration.run(discover([csv.parent]), config, fashion, csv.parent / "results",
                               provenance="SIMULATED")
    issues = report(snapshot, "data_quality_report.json")["optional_preflight_failures"]
    assert set(issues) == {"sales", "catalog", "inventory"}
    assert report(snapshot, "source_profile.json")["extended_retail"]["loaded"] == 2
