import csv
from datetime import date, timedelta
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

from src.data.config import ROOT, load_config
from src.data.integration import run as integrate
from src.data.integration_discovery import discover
from src.data.integration_fixture import production_schema_fixture
from src.forecasting import experiment
from src.forecasting.competition import compete, interval_width, metrics, partitions
from src.forecasting.models import Model, predict
from src.forecasting.snapshot import candidate_snapshots, validated_snapshot
from src.forecasting.source_audit import audit, token


def weekly(values):
    start = date(2022, 1, 3)
    return [((start + timedelta(weeks=index)).isoformat(), value) for index, value in enumerate(values)]


def task(values, mode="quick"):
    return ({"level": "sku", "series_key": "Synthetic sample", "input_provenance": "SIMULATED"},
            weekly(values), 4, 12, False, mode, 3)


@pytest.mark.parametrize(("raw", "expected"), [
    ("-1", "-1"), ("-1.00", "-1"), ("0", "0"), ("1", "1"), ("Unknown", "Unknown"), (None, "Missing"),
])
def test_return_tokens_are_distinct(raw, expected):
    assert token(raw) == expected


@pytest.fixture
def source(tmp_path):
    folder = tmp_path / "input"
    folder.mkdir()
    path = folder / "sales_txn.csv"
    production_schema_fixture(path)
    with path.open(encoding="utf-8-sig", newline="") as handle:
        header, template, _ = csv.reader(handle)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        for offset in range(35*7):
            if offset == 7:
                continue  # Absent day is distinguishable from explicit zero.
            row = template.copy()
            row[0] = (date(2023, 1, 2) + timedelta(days=offset)).isoformat()
            row[4] = "Synthetic category"
            row[11:13] = ["0", "0"]
            if offset == 1:
                row[7:11] = ["1", "-1", "-20", "-8"]
                row[19] = "Return"
            elif offset % 14 == 0:
                row[7:11] = ["0", "1", "20", "8"]
            else:
                row[7:11] = ["-1", "0", "0", "0"]
            writer.writerow(row)
    config = load_config(ROOT / "config/integration.toml")
    fashion = load_config(ROOT / "config/ingestion.toml")
    root = tmp_path / "phase22"
    result = integrate(discover([folder], csv_only=True, mode="core"), config, fashion, root,
                       csv_only=True, mode="core", provenance="SIMULATED", progress=lambda _: None)
    return result, root


def test_snapshot_audit_preserves_observed_zero_and_missing_dates(source):
    path, _ = source
    with validated_snapshot(path, "SIMULATED") as (db, manifest, profile, _):
        result = audit(db, manifest, profile)
    assert result["states"]["-1"]["records"] == result["states"]["-1"]["supporting"]
    assert result["states"]["1"]["supporting"] == 1
    assert result["observations"]["explicit_zero_rows"] > 0
    row = next(row for row in result["temporal"] if row["level"] == "sku_store")
    assert row["absent_days"] == 1
    assert row["usable_target_days"] == row["observed_days"] - 1
    assert row["terminal_run_weeks"] == 33
    assert any(value == 0 for _, value in result["panels"][("sku_store", "0001", "DEMO-STORE")])
    assert any(row["exploratory_eligible"] for row in result["readiness"])
    assert not any(row["production_eligible"] for row in result["readiness"])
    assert any(row["field"] == "discount_rate" and row["classification"] == "Zero" for row in result["evidence"])


def test_contradictory_sentinel_never_becomes_a_sales_zero(source):
    path, _ = source
    with validated_snapshot(path, "SIMULATED") as (db, manifest, profile, _):
        # Use a throwaway SQLite copy to alter evidence without modifying the snapshot.
        with sqlite3.connect(":memory:") as copy:
            db.backup(copy)
            copy.execute("UPDATE extended_observation SET revenue=1000 WHERE source_record=4")
            result = audit(copy, manifest, profile)
    assert result["states"]["-1"]["contradictory_or_incomplete"] == 1
    assert not any(row["exploratory_eligible"] for row in result["readiness"])


def test_holdout_perturbation_cannot_change_champion_or_holdout_forecasts():
    values = [((index % 8) * 2 + index % 3) for index in range(126)]
    result = compete(task(values, "standard"))
    changed = compete(task(values[:-4] + [1000]*4, "standard"))
    assert result["champion"] == changed["champion"]
    assert result["leaderboard"] == changed["leaderboard"]
    assert [row["prediction"] for row in result["holdout"]] == [row["prediction"] for row in changed["holdout"]]
    assert result["accuracy"]["mae"] != changed["accuracy"]["mae"]
    assert all(row["training_end_week"] < row["target_week"] for row in result["rolling"])
    assert all(row["lower"] is not None for row in result["holdout"])


def test_windows_are_chronological_and_calibration_is_separate():
    development, calibration, holdout = partitions(160, 8, 12, "standard")
    assert len(calibration) >= 9
    assert max(development) + 8 <= min(calibration)
    assert all(a+8 <= b for a, b in zip(calibration, calibration[1:]))
    assert max(calibration) + 8 <= holdout
    with pytest.raises(ValueError, match="Insufficient"):
        partitions(20, 8, 12, "quick")
    assert interval_width([1]*8) is None
    assert interval_width([2]*9) == 2


def test_metrics_keep_undefined_values_and_handle_negative_actuals():
    result = metrics([0, 0, None], [3, 1, 9], 0)
    assert result["mae"] == 2 and result["wape"] is None and result["mase"] is None
    result = metrics([-2, 4], [0, 6], 2, [(-2, 1), (5, 7)])
    assert result["wape"] == pytest.approx(4/6) and result["bias"] == 2
    assert result["interval_coverage"] == 0.5
    assert all(value is None for value in metrics([None], [5]).values())


@pytest.mark.parametrize("name,parameters", [
    ("croston", (0.2,)), ("sba", (0.2,)), ("tsb", (0.2,)),
    ("seasonal_naive", (52,)), ("sarima", (52,)), ("holt", (0.3, 0.15)),
    ("ets_damped", (0.3, 0.15, 0.9)), ("gradient_boosted_stumps", (8, 0.2)),
    ("baseline_ensemble", (0.5, 4)),
])
def test_models_are_deterministic_and_nonnegative(name, parameters):
    values = [index % 11 if index % 3 == 0 else 0 for index in range(110)]
    model = Model(name, parameters)
    first = predict(model, values, 12)
    assert first == predict(model, values, 12)
    assert len(first) == 12 and all(value >= 0 for value in first)
    with pytest.raises(ValueError, match="nonnegative"):
        predict(model, [-1], 4)


def test_snapshot_reuse_checkpoints_and_publication(source, tmp_path, monkeypatch):
    snapshot, root = source
    assert candidate_snapshots(root) == []
    with pytest.raises(ValueError, match="provenance"):
        with validated_snapshot(snapshot, "OBSERVED"):
            pass
    output = tmp_path / "forecasts"
    path, completed = experiment.run(snapshot, output, "SIMULATED", "quick", progress=lambda _: None)
    assert completed > 0
    builder = experiment.compete

    def unexpected(_):
        pytest.fail("Completed experiment was trained again")

    monkeypatch.setattr(experiment, "compete", unexpected)
    second, count = experiment.run(snapshot, output, "SIMULATED", "quick", progress=lambda _: None)
    assert second == path and count == completed
    manifest = experiment.read_json(path / "forecast_model_manifest.json")
    assert not manifest["public_export"] and manifest["input_provenance"] == "SIMULATED"
    with (path / "forecast_predictions.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert all(row["provenance"] == "FORECAST" and not row["actual"] for row in rows)
    assert not {"discount", "inventory", "discontinued"} & rows[0].keys()
    checkpoint = next((path / ".checkpoints").glob("*.json"))
    checkpoint.write_text("{partial", encoding="utf-8")
    monkeypatch.setattr(experiment, "compete", builder)
    assert experiment.run(snapshot, output, "SIMULATED", "quick", progress=lambda _: None)[1] == completed
    assert experiment.read_json(checkpoint)["result"]
    with pytest.raises(ValueError, match="Git-ignored"):
        experiment.run(snapshot, ROOT / "docs", "SIMULATED", "quick")

def test_fixture_cli_reuses_snapshot_evidence_and_checkpoints(tmp_path):
    command = [sys.executable, "-m", "scripts.forecast_phase3", "--fixture-only",
               "--mode", "quick", "--output", str(tmp_path)]
    first = subprocess.run(command, cwd=ROOT, check=True, capture_output=True, text=True).stdout
    second = subprocess.run(command, cwd=ROOT, check=True, capture_output=True, text=True).stdout
    assert "24 scheduled, 0 resumed" in first
    assert "Reusing the completed private snapshot" in second
    assert "Using cached source evidence and weekly panels" in second
    assert "24 scheduled, 24 resumed" in second
