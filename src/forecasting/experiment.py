"""Publish private readiness evidence and resumable model experiments."""

from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
import csv
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
from tempfile import NamedTemporaryFile
from time import monotonic

from src.data.config import ROOT
from src.data.integration import ensure_private
from src.data.integration_cache import cache_key
from src.data.pipeline import digest
from src.forecasting.competition import compete
from src.forecasting.snapshot import read_json, validated_snapshot
from src.forecasting.source_audit import audit

LIMITS = {"quick": 2, "standard": 12, "research": 36}
LEVELS = ("sku_store", "sku", "category", "store", "total")
OUTPUTS = {
    "forecasts": "forecast_predictions.csv", "accuracy": "forecast_accuracy.csv",
    "leaderboard": "model_leaderboard.csv", "champion": "champion_model_registry.csv",
    "rolling": "rolling_backtest_results.csv", "holdout": "holdout_evaluation.csv",
    "pattern": "demand_pattern_summary.csv",
}


def atomic_file(path, writer, binary=False):
    options = {"mode": "wb"} if binary else {"mode": "w", "encoding": "utf-8", "newline": ""}
    with NamedTemporaryFile(dir=path.parent, delete=False, **options) as handle:
        staged = Path(handle.name)
        try:
            writer(handle)
        except BaseException:
            handle.close()
            staged.unlink(missing_ok=True)
            raise
    try:
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def json_file(path, value):
    atomic_file(path, lambda handle: json.dump(value, handle, indent=2, allow_nan=False))


def text_file(path, lines):
    atomic_file(path, lambda handle: handle.write("\n".join(lines) + "\n"))


def csv_file(path, rows, mandatory):
    rows = list(rows)
    fields = list(dict.fromkeys([*mandatory, *(key for row in rows for key in row)]))

    def write(handle):
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: json.dumps(value) if isinstance(value, (tuple, list, dict)) else value
                             for key, value in row.items()})

    atomic_file(path, write)


def pack(value):
    return dict(value, panels=[(key, rows) for key, rows in value["panels"].items()])


def load_audit(path, db, manifest, source, progress):
    if path.is_file():
        try:
            cached = json.loads(gzip.decompress(path.read_bytes()))
            cached["panels"] = {tuple(key): values for key, values in cached["panels"]}
            progress("Using cached source evidence and weekly panels.")
            return cached
        except (OSError, ValueError, KeyError):
            progress("Rebuilding unreadable source evidence cache.")
    started = monotonic()
    value = audit(db, manifest, source)
    atomic_file(path, lambda handle: handle.write(gzip.compress(json.dumps(pack(value)).encode())), binary=True)
    progress(f"Source evidence and weekly panels completed in {monotonic()-started:.1f}s.")
    return value


def registries(manifest, audit_result):
    proof = audit_result["production_semantics_configured"]
    result = []
    for name, previous, status, evidence, limitation, use in (
        ("Daily SKU-store grain", "Unverified", "Duplicate conflicts" if audit_result["duplicates"]["duplicate_keys"] else "Candidate key verified in snapshot",
         audit_result["duplicates"], "Key uniqueness does not certify upstream business grain", "Coverage and candidate key diagnostics"),
        ("Assortment coverage", "Unverified", "Configured verification" if proof else "Unresolved",
         "Observed roster and explicit activity fields", "Observed date span is not a certified active assortment window", "Fixed-roster exploratory panels"),
        ("Return semantics", "Three-state code unresolved", "Empirical profiling only", audit_result["states"],
         "Source documentation and sign policy require independent confirmation", "Explicit zero and regular positive sales only when corroborated"),
        ("Currency and unit", "Unverified", "Configured unit" if proof else "Unverified",
         {"currency": manifest["config"]["retail"]["currency"], "unit": manifest["config"]["retail"]["unit"]},
         "No implicit financial or unit certification", "Compare observed quantities in source scale"),
        ("Chronological coverage and positive training history", "Insufficient for previously blocked combinations",
         "Recomputed by series and horizon",
         {"eligible_for_exploration": sum(row["exploratory_eligible"] for row in audit_result["readiness"]),
          "evaluated": len(audit_result["readiness"])},
         "The fixed roster and contiguous weekly windows may exclude valid but incomplete histories",
         "Run only independently eligible 4-, 8-, and 12-week experiments"),
        ("Temporal availability", "Unverified", "Historical exogenous features withheld",
         "Only prior weekly target values are available to models", "No as-of inventory, promotion, or lifecycle certification", "Autoregressive forecasts only"),
    ):
        result.append({"gate": name, "previous_status": previous, "revised_status": status,
                       "evidence": evidence, "limitation": limitation, "permitted_use": use})
    return result


def destination_report(destination, manifest, source, audited):
    provenance = manifest["input_provenance"]
    context = {"input_provenance": provenance, "source_snapshot": manifest["snapshot"],
               "public_export": False, "provenance": "DERIVED"}
    reasons = Counter(reason for row in audited["readiness"] for reason in row["reasons"].split("; ") if reason)
    gates = registries(manifest, audited)
    targets = [
        {"target": "weekly_observed_positive_sales", "status": "Exploratory where eligible", "unit": "Source quantity scale",
         "definition": "Weekly sum of verified usable regular positive quantities and explicit zero records",
         "zero_policy": "Explicit corroborated zeros only; missing, unresolved return rows and incomplete rosters remain unavailable",
         "permitted_use": "Observed-sales forecasting experiments", "limitation": "Sales may be stock constrained"},
        {"target": "weekly_observed_sales_production", "status": "Configured gates met" if audited["production_semantics_configured"] else "Blocked",
         "unit": manifest["config"]["retail"]["unit"], "definition": "Same conservative observed-sales panel after production gates",
         "zero_policy": "No imputation", "permitted_use": "Gated planning evaluation", "limitation": "Requires independent source and operational validation"},
    ]
    if provenance == "SIMULATED":
        for target in targets:
            target["status"] = "Synthetic fixture only"
    json_file(destination / "actual_source_validation.json", context | {
        "loaded_records": source["loaded"], "first": source["first"], "last": source["last"],
        "snapshot_integrity_and_reconciliation": "Passed",
        "source_definition_status": "Synthetic test assumptions" if provenance == "SIMULATED"
        else "Unverified; publisher documentation was inaccessible in the cloud",
        "return_hypotheses": {"-1": "Potential explicit non-transaction state", "0": "Potential regular sale indicator",
                              "1": "Potential return indicator"},
        "raw_return_token_counts": audited["raw_tokens"], "hypothesis_evidence": audited["states"],
        "coverage_counts": audited["observations"] | audited["duplicates"], "gates": gates,
        "csv_parquet_discrepancy": manifest["extended_retail_input_policy"]["comparison_status"],
    })
    for name, rows, mandatory in (
        ("return_semantics_evidence", audited["evidence"], ("raw_indicator", "field", "classification", "records")),
        ("temporal_coverage_audit", audited["temporal"], ("level", "series_key", "store_key")),
        ("assortment_coverage_audit", audited["assortment"], ("level", "series_key", "store_key")),
        ("revised_forecasting_readiness", audited["readiness"], ("level", "series_key", "store_key", "horizon_weeks")),
        ("forecast_target_registry", targets, ("target",)),
        ("readiness_blocker_summary", [{"blocker": key, "series_horizons": count} for key, count in sorted(reasons.items())],
         ("blocker", "series_horizons")),
    ):
        csv_file(destination / f"{name}.csv", [context | row for row in rows], (*mandatory, *context))
    exploratory = sum(row["exploratory_eligible"] for row in audited["readiness"])
    production = sum(row["production_eligible"] for row in audited["readiness"]) if provenance == "OBSERVED" else 0
    text_file(destination / "executive_readiness_resolution.md", [
        "# Executive readiness resolution", "", f"Input provenance is **{provenance}**. This report is private.",
        f"The snapshot reconciled {source['loaded']:,} accepted records from {source['first']} through {source['last']}.",
        f"{exploratory:,} series and horizon combinations meet the observed-sales experiment gates. "
        f"{production:,} actual combinations meet configured production gates.",
        "Return signs were profiled separately from indicator labels. Missing or ambiguous rows were not imputed.",
        "Observed assortment spans are descriptive and do not establish complete active windows. "
        "Potential stockout zeros are a review flag while stock timing remains unverified.",
        "Confirm publisher definitions, accounting policy, stock timing, and permissions before operational use.",
        "", "## Main blockers", "", *[f"- {key} ({count:,})" for key, count in sorted(reasons.items())],
    ])
    return targets


def model_tasks(audited, manifest, mode):
    counts = Counter()
    tasks, exclusions = [], []
    settings = manifest["config"]["forecast"]
    provenance = manifest["input_provenance"]
    for row in audited["readiness"]:
        key = tuple(row[field] for field in ("level", "series_key", "store_key"))
        horizon = row["horizon_weeks"]
        label = {field: row[field] for field in ("level", "series_key", "store_key", "horizon_weeks")}
        label |= {
            "input_provenance": provenance, "source_snapshot": manifest["snapshot"],
            "analysis_status": "Synthetic validation" if provenance == "SIMULATED"
            else "Production gates configured" if row["production_eligible"] else "Exploratory observed sales",
            "target": "weekly_observed_sales_production" if row["production_eligible"] and provenance == "OBSERVED"
            else "weekly_observed_positive_sales",
        }
        group = (key[0], horizon)
        if not row["exploratory_eligible"]:
            exclusions.append(label | {"reason": row["reasons"] or "Target or coverage gate failed"})
        elif counts[group] >= LIMITS[mode]:
            exclusions.append(label | {"reason": "Portfolio run cap for this level and horizon"})
        else:
            counts[group] += 1
            tasks.append((label, audited["panels"][key], horizon, settings["min_training_weeks"],
                          row["annual_seasonality_eligible"], mode, settings["min_validation_origins"]))
    return tasks, exclusions


def execute_tasks(tasks, directory, workers, progress):
    """Persist each completed fit; interrupted runs reuse committed checkpoints."""
    directory.mkdir(exist_ok=True)
    results, pending = {}, {}
    started = monotonic()
    for index, task in enumerate(tasks):
        key = cache_key(task)
        file = directory / f"{key}.json"
        try:
            snapshot = read_json(file)
            if snapshot["key"] == key and set(snapshot["result"]) == set(OUTPUTS):
                results[index] = snapshot["result"]
                continue
        except (OSError, ValueError, KeyError):
            pass
        pending[index] = (task, file, key)
    progress(f"Forecast experiments: {len(tasks):,} scheduled, {len(results):,} resumed.")

    def save(index, result):
        _, file, key = pending[index]
        json_file(file, {"key": key, "result": result})
        results[index] = result
        completed = len(results)
        newly_completed = completed - (len(tasks)-len(pending))
        if completed % 10 == 0 or completed == len(tasks):
            elapsed = monotonic()-started
            remaining = elapsed*(len(tasks)-completed)/newly_completed if newly_completed else 0
            progress(f"Forecast experiments: {completed/len(tasks):.0%} ({completed}/{len(tasks)}), "
                     f"elapsed {elapsed:.1f}s, ETA {remaining:.0f}s")

    if workers > 1 and len(pending) > 1:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(compete, task): index for index, (task, _, _) in pending.items()}
            try:
                for future in as_completed(futures):
                    save(futures[future], future.result())
            except BaseException:
                for future in futures:
                    future.cancel()
                raise
    else:
        for index, (task, _, _) in pending.items():
            save(index, compete(task))
    return [results[index] for index in sorted(results)]


def model_reports(path, results, exceptions, manifest, mode, workers, database_hash):
    outputs = defaultdict(list)
    for result in results:
        for name, values in result.items():
            outputs[name].extend(values if isinstance(values, list) else [values])
    base = ("level", "series_key", "store_key", "horizon_weeks", "source_snapshot", "input_provenance", "analysis_status", "target")
    performance = ("mae", "rmse", "wape", "mase", "bias", "interval_coverage", "mae_fva_vs_naive")
    windows = ("model", "parameters", "phase", "origin", "training_start_week", "training_end_week",
               "target_week", "step", "actual", "prediction", "residual", "lower", "upper", "interval_status")
    fields = {
        "forecasts": windows, "rolling": windows, "holdout": (*windows, "naive_prediction"),
        "accuracy": ("model", "demand_pattern", *performance),
        "leaderboard": ("model", "parameters", "selection_origins", "selected", *performance),
        "champion": ("model", "parameters", "holdout_first_week", "selection_mae", "calibration_blocks"),
        "pattern": ("pattern", "adi", "cv2", "zero_sales_frequency", "positive_sales_frequency"),
    }
    for name, filename in OUTPUTS.items():
        # Window records carry explicit FORECAST provenance. Summaries are derived.
        rows = [{"provenance": "DERIVED"} | row for row in outputs[name]]
        csv_file(path / filename, rows, (*base, "provenance", *fields[name]))
    csv_file(path / "forecast_exception_report.csv", exceptions, (*base, "reason"))
    for name, fields in (
        ("forecast_bias_summary.csv", ("model", "demand_pattern", "bias")),
        ("forecast_value_added.csv", ("model", "demand_pattern", "mae_fva_vs_naive")),
        ("forecast_uncertainty.csv", ("model", "origin", "target_week", "prediction", "lower", "upper",
                                      "interval_status", "provenance")),
    ):
        rows = outputs["forecasts"] if name == "forecast_uncertainty.csv" else outputs["accuracy"]
        csv_file(path / name, [{key: row.get(key) for key in (*base, *fields)} for row in rows], (*base, *fields))
    planning = []
    for result in results:
        forward = result["forecasts"]
        signal = {key: result["champion"].get(key) for key in base}
        planning.append(signal | {
            "provenance": "DERIVED",
            "expected_horizon_sales_in_source_scale": sum(row["prediction"] for row in forward),
            "planning_action": "Review observed-sales outlook with the forecast status and holdout evidence",
            "stock_and_financial_action": "Withheld pending approved inventory and accounting inputs",
        })
    csv_file(path / "forecast_planning_signals.csv", planning, (*base, "provenance",
             "expected_horizon_sales_in_source_scale", "planning_action", "stock_and_financial_action"))
    json_file(path / "forecast_model_manifest.json", {
        "source_snapshot": manifest["snapshot"], "database_sha256": database_hash,
        "input_provenance": manifest["input_provenance"], "experiment_mode": mode, "workers": workers,
        "deterministic": True, "randomness": "None", "settings": manifest["config"]["forecast"],
        "completed_experiments": len(results), "excluded_series_horizons": len(exceptions),
        "parameter_and_origin_records": "rolling_backtest_results.csv",
        "public_export": False, "production_training_automatically_deployed": False,
        "provenance_classes": ["OBSERVED", "DERIVED", "FORECAST", "SIMULATED", "ASSUMPTION"],
    })
    text_file(path / "executive_forecasting_report.md", [
        "# Executive forecasting report", "",
        f"Input provenance is **{manifest['input_provenance']}**. Completed {len(results):,} private experiments.",
        f"{len(exceptions):,} series and horizon combinations were withheld or outside the portfolio run cap.",
        "Development MAE selects the champion. Independent holdout accuracy is reported separately.",
        "Positive bias indicates overforecasting. Positive Forecast Value Added indicates improvement over naive MAE.",
        "Promotion, inventory, and other fields with unverified historical availability are excluded.",
        "Use observed-sales forecasts only within their indicated analysis status. Calibrated intervals are empirical.",
        "Review the horizon totals and follow-up actions in the forecast planning signals file.",
        "Inventory orders, financial savings, and stockout improvements require independent operational validation.",
    ])


def run(snapshot, output, provenance, mode="standard", workers=1, progress=print):
    if not 1 <= workers <= 8:
        raise ValueError("Worker count must be between 1 and 8.")
    ensure_private(output)
    paths = sorted((ROOT / "src/forecasting").glob("*.py")) + [ROOT / "src/data/extended_retail.py"]
    implementation = sha256("".join(digest(path) for path in paths).encode()).hexdigest()
    with validated_snapshot(snapshot, provenance) as (db, manifest, source, database_hash):
        key = cache_key((manifest["snapshot"], database_hash, implementation))
        root = output / provenance.lower() / key
        root.mkdir(parents=True, exist_ok=True)
        audited = load_audit(root / "weekly_evidence.json.gz", db, manifest, source, progress)
    destination = root / mode
    destination.mkdir(exist_ok=True)
    destination_report(destination, manifest, source, audited)
    tasks, exclusions = model_tasks(audited, manifest, mode)
    results = execute_tasks(tasks, destination / ".checkpoints", workers, progress)
    model_reports(destination, results, exclusions, manifest, mode, workers, database_hash)
    return destination, len(results)
