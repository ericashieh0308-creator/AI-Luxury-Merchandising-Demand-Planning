"""Traceable deterministic exception rules with human review required."""

from collections import defaultdict


def register(outputs, diagnostics, observed_rows):
    alerts = []

    def emit(code, severity, row, reference, owner, action, exposure=None):
        identity = {key: row.get(key) for key in ("scenario", "evaluation", "week_start", "sku", "store", "period")}
        alerts.append(identity | {
            "evidence_id": f"E{len(alerts)+1:05d}", "exception": code, "severity": severity,
            "priority": {"Critical": 1, "High": 2, "Medium": 3}[severity],
            "description": code.replace("_", " ").capitalize(),
            "source_reference": reference, "financial_exposure_cents": exposure,
            "recommended_action": action, "suggested_owner": owner, "review_status": "Human review required",
            "evidence": {key: value for key, value in row.items() if key not in {
                "domain", "input_provenance", "provenance", "analytical_status", "currency", "unit"
            }},
            "domain": row.get("domain", "synthetic_planning"), "analytical_status": "Review only",
            "currency": "USD" if row.get("input_provenance", "SIMULATED") == "SIMULATED" else None,
            "input_provenance": row.get("input_provenance", "SIMULATED"), "provenance": "DERIVED",
        })

    for row in outputs["inventory_risk_register"]:
        if row["potential_stockout"]:
            emit("potential_stockout", "High", row, "inventory_health.csv", "Inventory planner", "Review modeled lead-time coverage.")
        if row["excess_inventory_units"]:
            emit("overstock", "Medium", row, "inventory_health.csv", "Merchandising planner",
                 "Review inventory above the coverage threshold.", row["excess_inventory_cents"])
    for row in outputs["working_capital_analysis"]:
        excess = row["inventory_investment_proxy_cents"] - row["limit_cents"]
        if row["period_type"] == "Month" and excess > 0:
            emit("excess_working_capital", "High", row, "working_capital_analysis.csv", "Commercial finance",
                 "Review inventory and outstanding order commitments.", excess)
    for row in outputs["merchandise_optimization_results"]:
        if not row["feasible"]:
            emit("infeasible_optimization", "Critical", row, "merchandise_optimization_results.csv",
                 "Purchasing planner", "Review infeasible constraints before placing orders.")
        if row["purchase_cents"] > row["budget_cents"]:
            emit("budget_overspend", "Critical", row, "merchandise_optimization_results.csv",
                 "Commercial finance", "Block and revalidate proposed purchases.", row["purchase_cents"]-row["budget_cents"])
    base = next(row for row in outputs["scenario_comparison"] if row["scenario"] == "base" and row["evaluation"] == "planning")
    for row in outputs["scenario_comparison"]:
        if row["evaluation"] != "planning":
            continue
        if row["gross_margin"] is not None and base["gross_margin"] is not None and row["gross_margin"] < base["gross_margin"]-0.02:
            emit("margin_deterioration", "High", row | {"base_gross_margin": base["gross_margin"]},
                 "scenario_comparison.csv", "Commercial finance", "Review price, cost, and availability drivers.",
                 max(0, base["gross_profit_cents"]-row["gross_profit_cents"]))
        if row["assumptions"].get("extra_lead", 0):
            emit("supplier_delay", "High", row, "scenario_comparison.csv", "Supply planner", "Confirm supplier dates and alternatives.")
    by_series = defaultdict(list)
    for row in diagnostics["holdout"]:
        by_series[row["sku"], row["store"]].append(row)
    for row in diagnostics["accuracy"]:
        if row["holdout_mae"] > max(0.01, row["development_mae"]) * 1.20:
            emit("forecast_deterioration", "Medium", row, "forecast_accuracy_evidence.csv",
                 "Demand planner", "Investigate holdout errors and changes in sales patterns.")
        residuals = [item["prediction"]-item["actual"] for item in by_series[row["sku"], row["store"]]]
        actuals = sum(item["actual"] for item in by_series[row["sku"], row["store"]])
        if len(residuals) >= 3 and (min(residuals[-3:]) > 0 or max(residuals[-3:]) < 0) and abs(sum(residuals)) > 0.10 * max(1, actuals):
            emit("persistent_forecast_bias", "Medium", row | {"last_three_errors": residuals[-3:]},
                 "forecast_holdout_evidence.csv", "Demand planner", "Review systematic over- or underforecasting.")
    for row in diagnostics["uncertainty"]:
        if row["interval_width"] is None or row["interval_width"] > max(1, row["prediction"]):
            emit("low_forecast_confidence", "Medium", row, "forecast_uncertainty_evidence.csv", "Demand planner",
                 "Review calibration coverage before setting service inventory.")
    for row in observed_rows:
        if row["level"] == "total" and row.get("negative_inventory_records"):
            emit("invalid_data", "High", row, "observed_commercial_performance.csv", "Data steward",
                 "Check stock field semantics and negative values in the contributing source.")
    return sorted(alerts, key=lambda row: (row["priority"], row["evidence_id"]))
