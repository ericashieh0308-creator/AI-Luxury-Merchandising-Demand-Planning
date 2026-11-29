"""Build typed presentation tables with a strict public projection."""

import csv
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path

from src.data.config import ROOT, load_config
from src.forecasting.snapshot import read_json

DEMO = ROOT / "dashboard/streamlit/demo"
PUBLIC_FILES = {"bundle.json", "manifest.json"}
PROVENANCE = ["OBSERVED", "DERIVED", "FORECAST", "SIMULATED", "ASSUMPTION"]
COMMON = "scenario evaluation policy"
PRODUCT = "sku store category"
# A suffix gives the physical type. Only these columns may cross the public boundary.
SPECS = {
    "assortment": ("assortment_segmentation", f"{COMMON} {PRODUCT} abc xyz segment lifecycle priority recommendation simulated_revenue_cents:i category_contribution:n sell_through:n"),
    "policy": ("replenishment_policy_comparison", f"{COMMON} demand_units:i sold_units:i lost_units:i fill_rate:n cycle_service_level:n ending_inventory_value_cents:i gross_profit_cents:i planning_revenue_cents:i total_relevant_cost_cents:i holding_cents:i shortage_cents:i working_capital_cents:i budget_utilization:n"),
    "inventory": ("inventory_health", f"{COMMON} {PRODUCT} week_start health_status ending_units:i weeks_of_supply:n days_of_inventory:n excess_inventory_cents:i inventory_position_units:i potential_stockout:b sell_through:n"),
    "risk": ("inventory_risk_register", f"{COMMON} {PRODUCT} week_start potential_stockout:b excess_inventory_cents:i weeks_of_supply:n"),
    "replenishment": ("replenishment_recommendations", f"{COMMON} {PRODUCT} week_start requested_units:i recommended_order_units:i safety_stock_units:i reorder_point_units:i inventory_position_units:i order_cost_cents:i review_status"),
    "allocation": ("purchasing_budget_allocation", f"{COMMON} {PRODUCT} week_start recommended_order_units:i order_cost_cents:i case_pack_units_assumed:i moq_units_assumed:i unallocated_units:i"),
    "optimizer": ("merchandise_optimization_results", f"{COMMON} week_start status feasible:b purchase_cents:i budget_cents:i budget_utilization:n objective_cents:i unallocated_units:i binding_constraints storage_units_used:i storage_units_available:i"),
    "finance": ("commercial_financial_plan", f"{COMMON} period period_type simulated_revenue_cents:i cogs_cents:i gross_profit_cents:i gross_margin:n markdown_expense_cents:i average_inventory_at_cost_cents:n ending_inventory_at_cost_cents:i working_capital_inventory_proxy_cents:i purchasing_budget_cents:i simulated_purchase_cents:i forecast_units_before_availability:n fulfilled_units:i simulated_demand_units:i"),
    "otb": ("open_to_buy_plan", f"{COMMON} period period_type basis opening_cents:i net_sales_or_cogs_cents:i markdown_cents:i ending_cents:i opening_order_commitments_cents:i planned_receipts_cents:i open_to_buy_cents:i"),
    "capital": ("working_capital_analysis", f"{COMMON} period period_type inventory_at_cost_cents:i in_transit_cents:i inventory_investment_proxy_cents:i limit_cents:i"),
    "scenario": ("scenario_comparison", f"{COMMON} planning_revenue_cents:i gross_profit_cents:i gross_margin:n sold_units:i demand_units:i fill_rate:n ending_inventory_value_cents:i working_capital_cents:i total_relevant_cost_cents:i budget_utilization:n"),
    "sensitivity": ("sensitivity_analysis", f"{COMMON} planning_revenue_cents:i gross_profit_cents:i fill_rate:n working_capital_cents:i total_relevant_cost_cents:i delta_vs_base_fill_rate:n delta_vs_base_gross_profit_cents:i delta_vs_base_total_relevant_cost_cents:i"),
    "actions": ("planning_exception_register", "evidence_id scenario evaluation week_start sku store period exception severity priority:i description suggested_owner review_status recommended_action financial_exposure_cents:i source_reference"),
    "forecast": ("forecast_predictions", "level series_key store_key horizon_weeks:i target_week origin model step:i prediction:n lower:n upper:n interval_status demand_pattern"),
    "accuracy": ("forecast_accuracy", "level series_key store_key horizon_weeks:i model demand_pattern mae:n rmse:n wape:n mase:n bias:n interval_coverage:n mae_fva_vs_naive:n"),
    "leaderboard": ("model_leaderboard", "level series_key store_key horizon_weeks:i model demand_pattern mae:n wape:n selection_origins:i selected:b"),
    "holdout": ("holdout_evaluation", "level series_key store_key horizon_weeks:i target_week model actual:n prediction:n naive_prediction:n lower:n upper:n"),
    "patterns": ("demand_pattern_summary", "level series_key store_key horizon_weeks:i pattern adi:n cv2:n zero_sales_frequency:n positive_sales_frequency:n"),
    "budget": ("budget_variance_analysis", f"{COMMON} period period_type purchasing_budget_cents:i simulated_purchase_cents:i remaining_budget_cents:i simulation_minus_forecast_cents:i"),
}
FORECAST_TABLES = {"forecast", "accuracy", "leaderboard", "holdout", "patterns"}
WEEKLY_TABLES = {"inventory", "risk", "replenishment", "allocation", "optimizer"}
PRIVATE_SPEC = ("observed_commercial_performance", "domain level entity_key store_key first_day last_day currency unit records:i parsed_amount_x10000_source_scale:i recorded_inventory_quantity:i limitation")


def columns(spec):
    return dict((field.partition(":")[0], field.partition(":")[2] or "s") for field in spec.split())


def typed(value, kind):
    if value is None or value == "":
        return None
    if kind == "i":
        return int(value)
    if kind == "n":
        result = float(value)
        if not isfinite(result):
            raise ValueError("Nonfinite presentation value")
        return result
    if kind == "b":
        if value not in {"True", "False", True, False}:
            raise ValueError("Invalid presentation flag")
        return value in {"True", True}
    return str(value)


def parse_table(folder, spec, provenance):
    name, schema = spec
    types = columns(schema)
    with (folder / f"{name}.csv").open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if not set(types) <= set(reader.fieldnames or ()) and name != PRIVATE_SPEC[0]:
            # Some optional measures are absent if every record has an empty optional field.
            raise ValueError(f"Missing required presentation columns: {name}")
        return [{key: typed(row.get(key), kind) for key, kind in types.items()} for row in reader
                if row.get("input_provenance") == provenance]


def compile_bundle(planning, forecast):
    manifest = read_json(planning / "planning_model_manifest.json")
    forecast_manifest = read_json(forecast / "forecast_model_manifest.json")
    if (manifest.get("public_export") is not False or manifest.get("planning_input_provenance") != "SIMULATED"
            or forecast_manifest.get("public_export") is not False
            or forecast_manifest.get("input_provenance") != "SIMULATED"
            or manifest.get("forecast_snapshot") != forecast_manifest.get("source_snapshot")):
        raise ValueError("Planning and synthetic forecast identities do not match")
    tables = {key: parse_table(forecast if key in FORECAST_TABLES else planning, spec, "SIMULATED")
              for key, spec in SPECS.items()}
    # A portfolio-sized, documented view of the full local computations.
    for key in FORECAST_TABLES:
        tables[key] = [row for row in tables[key] if row["level"] == "sku_store"]
    for key in WEEKLY_TABLES:
        tables[key] = [row for row in tables[key] if row["evaluation"] == "planning"]
    for key in ("finance", "otb", "capital", "budget"):
        tables[key] = [row for row in tables[key] if row["evaluation"] == "planning" and row["period_type"] == "Month"]
    assumptions = load_config(ROOT / "config/phase45.toml")
    answer = read_json(planning / "copilot_evidence_registry.json")
    return {"version": 1, "data_class": "SYNTHETIC_ONLY", "tables": tables,
            "assumptions": {"planning": assumptions["planning"], "product": assumptions["product"]},
            "copilot": {"questions": answer["questions"], "answers": answer["answers"]}}


def validate_bundle(bundle):
    if set(bundle) != {"version", "data_class", "tables", "assumptions", "copilot"}:
        raise ValueError("Unexpected public bundle fields")
    if bundle["version"] != 1 or bundle["data_class"] != "SYNTHETIC_ONLY" or set(bundle["tables"]) != set(SPECS):
        raise ValueError("Invalid public bundle version or table allowlist")
    settings = load_config(ROOT / "config/phase45.toml")
    products = settings["product"]
    if bundle["assumptions"] != {"planning": settings["planning"], "product": products}:
        raise ValueError("Public model assumptions do not match the versioned fixture")
    from src.ai.planning_copilot import QUESTIONS
    copilot = bundle["copilot"]
    citations = {spec[0] + ".csv" for spec in SPECS.values()} | {"forecast_uncertainty_evidence.csv"}
    if (set(copilot) != {"questions", "answers"} or copilot["questions"] != QUESTIONS
            or set(copilot["answers"]) != set(QUESTIONS)):
        raise ValueError("Unexpected public Copilot evidence registry")
    for answer in copilot["answers"].values():
        if answer["data_provenance"] != "SIMULATED / DERIVED" or not set(answer["references"]) <= citations:
            raise ValueError("Unsupported public evidence provenance or reference")
    identifiers = {row["sku"] for row in products} | {"SIM-LAUNCH"}
    for name, table in bundle["tables"].items():
        expected = columns(SPECS[name][1])
        for row in table:
            if set(row) != set(expected):
                raise ValueError(f"Unexpected columns in {name}")
            if any(row.get(key) is not None and row[key] not in identifiers for key in ("sku", "series_key")):
                raise ValueError("Unexpected public product identifier")
            if any(row.get(key) not in {None, "DEMO-STORE"} for key in ("store", "store_key")):
                raise ValueError("Unexpected public store identifier")
            for field, kind in expected.items():
                value = row[field]
                if value is not None and (type(value) not in {"s": {str}, "i": {int}, "n": {float, int}, "b": {bool}}[kind]
                        or (type(value) is float and not isfinite(value))):
                    raise ValueError(f"Invalid public value type: {field}")


def encoded(value):
    return (json.dumps(value, ensure_ascii=True, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


def load_public(path=DEMO):
    if {entry.name for entry in path.iterdir()} != PUBLIC_FILES or any(entry.is_symlink() for entry in path.iterdir()):
        raise ValueError("Public file allowlist failed")
    manifest = read_json(path / "manifest.json")
    payload = (path / "bundle.json").read_bytes()
    if manifest != {"version": 1, "approved_for": "Synthetic public demonstration",
                    "generated_from": "Isolated repository fixtures", "sha256": sha256(payload).hexdigest()}:
        raise ValueError("Public bundle checksum or origin marker failed")
    bundle = json.loads(payload)
    validate_bundle(bundle)
    return bundle


def write_public_fixture(directory, bundle):
    validate_bundle(bundle)
    directory.mkdir(parents=True, exist_ok=True)
    if {entry.name for entry in directory.iterdir()} - PUBLIC_FILES or any(
        entry.is_symlink() for entry in directory.iterdir()
    ):
        raise ValueError("Public fixture output directory failed the allowlist")
    payload = encoded(bundle)
    (directory / "bundle.json").write_bytes(payload)
    (directory / "manifest.json").write_bytes(encoded({
        "version": 1, "approved_for": "Synthetic public demonstration",
        "generated_from": "Isolated repository fixtures", "sha256": sha256(payload).hexdigest(),
    }))
