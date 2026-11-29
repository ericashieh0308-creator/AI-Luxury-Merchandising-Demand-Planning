"""Validate prior outputs and publish a content-addressed private planning package."""

from collections import Counter
from contextlib import ExitStack
import csv
from datetime import date, timedelta
from hashlib import sha256
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from src.ai.planning_copilot import QUESTIONS, build
from src.data.config import ROOT, load_config
from src.data.integration import ensure_private
from src.data.integration_cache import cache_key
from src.data.pipeline import digest
from src.forecasting.experiment import csv_file, json_file, text_file
from src.forecasting.snapshot import InvalidSnapshot, candidate_snapshots, read_json, validated_snapshot
from src.merchandising.intelligence import observed
from src.planning.exceptions import register
from src.planning.scenarios import plan
from src.reporting.planning_reports import render

FORECAST_FILES = (
    "forecast_model_manifest.json", "forecast_predictions.csv", "holdout_evaluation.csv",
    "forecast_accuracy.csv", "champion_model_registry.csv",
)
OBSERVED_FIELDS = ("domain", "input_provenance", "provenance", "analytical_status",
                   "source_snapshot", "level", "entity_key", "store_key", "unit")
PLAN_FIELDS = ("domain", "input_provenance", "provenance", "analytical_status",
               "scenario", "evaluation", "policy", "currency", "unit", "forecast_snapshot")


def rows(path):
    with path.open(encoding="utf-8", newline="") as handle:
        yield from csv.DictReader(handle)


def forecast_folders(root, kind):
    manifests = sorted((root / kind).glob("*/*/forecast_model_manifest.json"),
                       key=lambda path: (path.parent.name == "standard", path.stat().st_mtime_ns), reverse=True)
    return (path.parent for path in manifests)


def number(value):
    value = float(value)
    if not isfinite(value):
        raise ValueError("Forecast inputs require finite numeric values.")
    return value


def forecast_contract(folder, config):
    meta = read_json(folder / FORECAST_FILES[0])
    if meta["input_provenance"] != "SIMULATED" or meta["public_export"] is not False or meta["completed_experiments"] <= 0:
        raise ValueError("Planning requires private, completed Phase 3 synthetic forecasts.")
    snapshot = meta["source_snapshot"]
    product_keys = {(entry["sku"], entry["store"]) for entry in config["product"]}
    expected = set(product_keys)
    output = {"source_snapshot": snapshot, "uncertainty": [], "accuracy": [], "holdout_rows": []}

    def validated(row):
        return (row["level"] == "sku_store" and (row["series_key"], row["store_key"]) in expected
                and int(row["horizon_weeks"]) == 12)

    forecast_models = {}
    for role, file, phase in (("forward", "forecast_predictions.csv", "Forward"),
                               ("holdout", "holdout_evaluation.csv", "Holdout")):
        groups = {key: [] for key in product_keys}
        for row in rows(folder / file):
            if not validated(row):
                continue
            target = date.fromisoformat(row["target_week"])
            origin = date.fromisoformat(row["origin"])
            step = int(row["step"])
            prediction = number(row["prediction"])
            if (row["source_snapshot"] != snapshot or row["input_provenance"] != "SIMULATED"
                    or row["phase"] != phase or row["provenance"] != "FORECAST"
                    or row["analysis_status"] != "Synthetic validation" or target.weekday() != 0
                    or origin.weekday() != 6 or target != origin + timedelta(days=1, weeks=step-1)
                    or (role == "forward" and row["actual"] != "") or prediction < 0):
                raise ValueError("Forecast provenance, chronology, or phase failed validation.")
            actual = number(row["actual"]) if role == "holdout" else None
            if actual is not None and (actual < 0 or not actual.is_integer()):
                raise ValueError("Synthetic holdout demand must be nonnegative whole units.")
            low = number(row["lower"]) if row["lower"] else None
            high = number(row["upper"]) if row["upper"] else None
            if (low is None) != (high is None) or (low is not None and not 0 <= low <= prediction <= high):
                raise ValueError("Invalid forecast bounds.")
            key = row["series_key"], row["store_key"]
            model = (row["model"], row["target"])
            if forecast_models.setdefault(key, model) != model:
                raise ValueError("Forecast and holdout rows must use the same champion and target.")
            groups[key].append((step, row["target_week"], prediction, int(actual) if actual is not None else None))
            evidence = {"sku": key[0], "store": key[1], "week_start": row["target_week"],
                        "prediction": prediction, "forecast_snapshot": snapshot, "input_provenance": "SIMULATED",
                        "provenance": "DERIVED", "unit": "units"}
            if role == "forward":
                output["uncertainty"].append(evidence | {"interval_width": high-low if high is not None else None,
                                                         "lower": low, "upper": high})
            else:
                output["holdout_rows"].append(evidence | {"actual": int(actual)})
        ordered = {key: sorted(group) for key, group in groups.items()}
        calendars = {tuple(row[1] for row in group) for group in ordered.values()}
        if (len(calendars) != 1 or any([row[0] for row in group] != list(range(1,13)) for group in ordered.values())):
            raise ValueError("Missing, duplicate, or misaligned synthetic 12-week series forecasts.")
        output[role] = {"weeks": list(calendars.pop()), "predictions": {key: [row[2] for row in group]
                                                                       for key, group in ordered.items()}}
        if role == "holdout":
            output[role]["actual"] = {key: [row[3] for row in group] for key, group in ordered.items()}
    if date.fromisoformat(output["holdout"]["weeks"][-1]) + timedelta(weeks=1) != date.fromisoformat(output["forward"]["weeks"][0]):
        raise ValueError("Holdout must end in the week before the forward planning path.")
    scores = {}
    for file, name, field in (("forecast_accuracy.csv", "holdout_mae", "mae"),
                               ("champion_model_registry.csv", "development_mae", "selection_mae")):
        seen = set()
        for row in rows(folder / file):
            if validated(row):
                key = row["series_key"], row["store_key"]
                if (key in seen or row["source_snapshot"] != snapshot or row["input_provenance"] != "SIMULATED"
                        or row["analysis_status"] != "Synthetic validation"
                        or forecast_models[key] != (row["model"], row["target"])):
                    raise ValueError("Invalid Phase 3 performance evidence.")
                seen.add(key)
                scores.setdefault(key, {})[name] = number(row[field])
        if seen != product_keys:
            raise ValueError("Missing comparable Phase 3 performance evidence.")
    output["accuracy"] = [{"sku": key[0], "store": key[1], **metrics} for key, metrics in sorted(scores.items())]
    output["holdout_rows"].sort(key=lambda row: (row["sku"], row["store"], row["week_start"]))
    return output


def review(db, manifest, core_profile, prior):
    duplicate_keys, records = db.execute("""
        SELECT COUNT(*),COALESCE(SUM(records-1),0) FROM (
          SELECT COUNT(*) records FROM extended_observation GROUP BY sku,store,day HAVING COUNT(*)>1
        )
    """).fetchone()
    return {
        "source_snapshot": manifest["snapshot"], "candidate_duplicate_keys": duplicate_keys,
        "duplicate_records_over_first": records, "quarantined_rows": core_profile["rejected"],
        "existing_phase3_audit_found": prior is not None,
        "existing_readiness": prior["counts"] if prior else None,
        "interpretation": "The former combined blocker did not establish duplication. Key conflicts and quarantines are separate from missing usable target history.",
        "production_eligibility_changed": False,
        "production_status": "Withheld pending approved source and operating definitions",
    }


def completed(path, key):
    try:
        manifest = read_json(path / "planning_model_manifest.json")
        return (manifest["run_identity"] == key and manifest["public_export"] is False
                and all((path / name).is_file() for name in manifest["artifacts"]))
    except (OSError, ValueError, KeyError, TypeError):
        return False


def prior_readiness(root, identity):
    for folder in forecast_folders(root, "observed"):
        path = folder / "revised_forecasting_readiness.csv"
        try:
            if read_json(folder / FORECAST_FILES[0])["source_snapshot"] != identity:
                continue
            values = list(rows(path))
            return {"sha256": digest(path), "counts": {
                "series_horizons": len(values),
                "exploratory_eligible": sum(row["exploratory_eligible"] == "True" for row in values),
                "production_eligible": sum(row["production_eligible"] == "True" for row in values),
            }}
        except (OSError, ValueError, KeyError):
            continue
    return None


def run(forecast_folder, snapshot_root, forecast_root, output, *, fixture_only=False, progress=print):
    ensure_private(output)
    started = monotonic()
    settings_path = ROOT / "config/phase45.toml"
    config = load_config(settings_path)
    data = forecast_contract(forecast_folder, config)
    with ExitStack() as stack:
        actual = None
        if not fixture_only:
            for path in candidate_snapshots(snapshot_root):
                try:
                    actual = stack.enter_context(validated_snapshot(path, "OBSERVED"))
                    break
                except InvalidSnapshot as error:
                    progress(f"Observed snapshot {path.name} skipped: {error}")
        reality = actual[1]["snapshot"] if actual else None
        prior = prior_readiness(forecast_root, reality) if actual else None
        groups = ("planning", "inventory", "finance", "optimization", "merchandising", "ai", "reporting")
        modules = sorted(path for group in groups for path in (ROOT / "src" / group).glob("*.py"))
        implementation = sha256("".join(digest(path) for path in modules).encode()).hexdigest()
        identity = {
            "forecast_snapshot": data["source_snapshot"],
            "forecast_inputs": {name: digest(forecast_folder / name) for name in FORECAST_FILES},
            "observed_snapshot": reality, "observed_database": actual[3] if actual else None,
            "prior_observed_readiness": prior["sha256"] if prior else None,
            "assumptions_sha256": digest(settings_path), "implementation_sha256": implementation,
        }
        key = cache_key(identity)
        destination = output / key
        if completed(destination, key):
            progress("Reusing completed planning, evidence, and reporting artifacts.")
            return destination
        status = "Valid actual core snapshot; descriptive metrics only" if actual else "No actual core snapshot assessed"
        observed_rows = observed(actual[0], actual[1]) if actual else []
        actual_review = review(*actual[:3], prior) if actual else {
            "production_status": "Actual source was unavailable for this run",
            "production_eligibility_changed": False,
        }
    progress(f"Observed commercial analysis: {status}.")
    progress("Running matched replenishment policies, optimization, finance and sensitivities.")
    outputs = plan(config, data)
    diagnostics = {"holdout": data["holdout_rows"], "accuracy": data["accuracy"], "uncertainty": data["uncertainty"]}
    outputs["planning_exception_register"] = register(outputs, diagnostics, observed_rows)
    evidence = build(outputs, data["uncertainty"])
    business = next(row for row in outputs["replenishment_policy_comparison"]
                    if row["evaluation"] == "holdout" and row["policy"] == "optimized")
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output, prefix=".planning-") as temporary:
        staged = Path(temporary) / "snapshot"
        staged.mkdir()
        csv_file(staged / "observed_commercial_performance.csv", observed_rows, OBSERVED_FIELDS)
        for name, values in outputs.items():
            fields = ("evidence_id", "exception", "severity", "review_status") if name == "planning_exception_register" else PLAN_FIELDS
            csv_file(staged / f"{name}.csv", values, fields)
        csv_file(staged / "forecast_uncertainty_evidence.csv", data["uncertainty"],
                 ("sku", "store", "week_start", "forecast_snapshot", "interval_width", "input_provenance", "provenance"))
        csv_file(staged / "forecast_accuracy_evidence.csv", [
            row | {"forecast_snapshot": data["source_snapshot"], "input_provenance": "SIMULATED", "provenance": "DERIVED"}
            for row in data["accuracy"]
        ], ("sku", "store", "holdout_mae", "development_mae"))
        csv_file(staged / "forecast_holdout_evidence.csv", data["holdout_rows"],
                 ("sku", "store", "week_start", "actual", "prediction", "forecast_snapshot"))
        json_file(staged / "copilot_evidence_registry.json", {
            "engine": "Deterministic analytical rules", "public_export": False,
            "questions": QUESTIONS, "answers": evidence,
        })
        json_file(staged / "actual_readiness_review.json", {"public_export": False, **actual_review})
        for name, lines in render(outputs, evidence, status, len(observed_rows)).items():
            text_file(staged / name, lines)
        json_file(staged / "planning_model_manifest.json", identity | {
            "run_identity": key, "public_export": False, "approval_required": True,
            "observed_status": status, "observed_records": len(observed_rows),
            "planning_input_provenance": "SIMULATED", "operational_assumption_provenance": "ASSUMPTION",
            "forecast_input_provenance": "FORECAST", "assumptions": config,
            "csv_parquet_discrepancy": actual[1]["extended_retail_input_policy"]["comparison_status"] if actual else
                "Previously reported discrepancy remains unresolved",
            "solver_status_counts": dict(Counter(row["status"] for row in outputs["merchandise_optimization_results"])),
            "simulated_holdout_change": {key: value for key, value in business.items() if key.startswith("delta_vs_baseline_")},
            "artifacts": sorted(path.name for path in staged.iterdir()),
        })
        try:
            staged.rename(destination)
        except OSError:
            if not completed(destination, key):
                raise
    progress(f"Planning and executive reports completed in {monotonic()-started:.1f}s.")
    return destination
