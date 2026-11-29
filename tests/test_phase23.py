import csv
import json
from pathlib import Path
import sqlite3
from contextlib import closing

import pytest

from src.data import integration, integration_discovery
from src.data.config import ROOT, load_config
from src.data.integration_fixture import fixture, production_schema_fixture


@pytest.fixture
def sources(tmp_path):
    folder = tmp_path / "sources"
    folder.mkdir()
    config = load_config(ROOT / "config/integration.toml")
    fashion = load_config(ROOT / "config/ingestion.toml")
    fixture(folder, config, fashion)
    return folder, config, fashion


def report(path, name):
    return json.loads((path / name).read_text(encoding="utf-8"))


def run(sources, mode, output=None, progress=lambda _: None):
    folder, config, fashion = sources
    return integration.run(
        integration_discovery.discover([folder], csv_only=mode == "core", mode=mode),
        config, fashion, output or folder.parent / "output", mode=mode,
        csv_only=mode == "core", provenance="SIMULATED", progress=progress,
    )


def test_core_excludes_optional_files_and_changes(sources, monkeypatch):
    folder, _, _ = sources
    def do_not_probe(*args):
        pytest.fail("Core discovery opened a Beauty archive")

    monkeypatch.setattr(integration_discovery, "archive_members", do_not_probe)
    result = run(sources, "core")
    manifest = report(result, "manifest.json")
    assert {entry["role"] for entry in manifest["inputs"]} == {"csv", "sales", "inventory"}
    profile = report(result, "source_profile.json")["other_domains"]
    assert profile["fashion"]["status"] == "Loaded"
    assert profile["beauty"]["status"] == profile["catalog"]["status"] == "Excluded by mode"
    (folder / "beauty.zip").write_bytes(b"changed optional archive")
    (folder / "sephora_catalog_2026_11.csv").write_bytes(b"changed optional catalog")
    assert run(sources, "core") == result


@pytest.mark.parametrize(("mode", "included"), [("beauty", "beauty"), ("catalog", "catalog")])
def test_optional_only_runs_without_primary(sources, mode, included):
    folder, _, _ = sources
    (folder / "sales_txn.csv").unlink()
    result = run(sources, mode)
    assert report(result, "source_profile.json")["extended_retail"] == {}
    profile = report(result, "source_profile.json")["other_domains"]
    assert profile[included]["status"] in {"Loaded", "Complete file set"}
    assert profile["fashion"]["status"] == "Excluded by mode"
    with closing(sqlite3.connect(result / "integration.sqlite")) as db:
        assert db.execute("SELECT COUNT(*) FROM extended_observation").fetchone() == (0,)


def test_domain_cache_reuses_extended_after_fashion_change(sources, monkeypatch):
    folder, _, _ = sources
    initial = run(sources, "core")
    inventory = folder / "retail_inventory_ml_apl.csv"
    inventory.write_bytes(inventory.read_bytes() + b"\n")
    messages = []
    def do_not_reload(*args, **kwargs):
        pytest.fail("Unchanged Extended Retail was reprocessed")

    monkeypatch.setattr(integration, "ingest", do_not_reload)
    updated = run(sources, "core", progress=messages.append)
    assert updated != initial
    assert "Reusing validated extended snapshot" in messages
    assert report(updated, "return_indicator_profile.json") == report(initial, "return_indicator_profile.json")
    assert (updated / "forecasting_readiness.csv").read_bytes() == (initial / "forecasting_readiness.csv").read_bytes()


def test_interrupted_build_publishes_only_completed_domains(sources, monkeypatch):
    builder = integration.optional_snapshots
    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt()

    monkeypatch.setattr(integration, "optional_snapshots", interrupt)
    with pytest.raises(KeyboardInterrupt):
        run(sources, "core")
    folder, _, _ = sources
    output = folder.parent / "output"
    assert not list(output.glob("*/manifest.json"))
    assert not list(output.glob(".integration-*"))
    assert len(list(output.glob(".source-cache/extended/*/summary.json"))) == 1
    monkeypatch.setattr(integration, "optional_snapshots", builder)
    messages = []
    result = run(sources, "core", progress=messages.append)
    assert (result / "manifest.json").exists()
    assert "Reusing validated extended snapshot" in messages


def test_profile_counts_exact_tokens_and_leaves_unknowns_unmapped(tmp_path):
    source = tmp_path / "sales_txn.csv"
    production_schema_fixture(source)
    with source.open(encoding="utf-8-sig", newline="") as handle:
        header, template, _ = list(csv.reader(handle))
    tokens = ("Return", "No Return", "0.00", "MAYBE", "MAYBE", "NULL")
    with source.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        for index, token in enumerate(tokens, start=1):
            row = template.copy()
            row[0] = f"2024-02-{index:02}"
            row[7] = token
            writer.writerow(row)
    config = load_config(ROOT / "config/integration.toml")
    fashion = load_config(ROOT / "config/ingestion.toml")
    result = run((tmp_path, config, fashion), "core", tmp_path / "output")
    return_report = report(result, "return_indicator_profile.json")
    assert return_report["source_records"] == 6
    assert return_report["unknown_records"] == 2
    values = {entry["source_value"]: entry for entry in return_report["values"]}
    assert values["MAYBE"]["records"] == 2 and values["MAYBE"]["boolean"] is None
    assert values["Return"]["boolean"] is True
    assert values["No Return"]["boolean"] is False
    assert values["0.00"]["boolean"] is False
    assert values["NULL"]["status"] == "Missing"
    assert report(result, "reconciliation_report.json")["extended_retail_commercial"]["gross_margin"] is None
    with closing(sqlite3.connect(result / "integration.sqlite")) as db:
        assert db.execute("SELECT COUNT(*) FROM extended_observation WHERE state='invalid_return_indicator'").fetchone() == (2,)


def test_interrupted_domain_does_not_publish_its_partial_database(sources, monkeypatch):
    extended = integration.ingest

    def interrupt(db, *args, **kwargs):
        db.execute("INSERT INTO extended_product VALUES ('partial', NULL, NULL, NULL)")
        raise KeyboardInterrupt()

    monkeypatch.setattr(integration, "ingest", interrupt)
    with pytest.raises(KeyboardInterrupt):
        run(sources, "core")
    output = sources[0].parent / "output"
    assert not list(output.glob("*/manifest.json"))
    assert not list(output.glob(".source-cache/extended/*/summary.json"))
    assert not list(output.glob(".source-cache/extended/.building-*"))
    monkeypatch.setattr(integration, "ingest", extended)
    result = run(sources, "core")
    with closing(sqlite3.connect(result / "integration.sqlite")) as db:
        assert db.execute("SELECT COUNT(*) FROM extended_product WHERE sku='partial'").fetchone() == (0,)
