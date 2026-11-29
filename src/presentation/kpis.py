"""Canonical KPI definitions and reconciliation against approved Python outputs."""

from statistics import fmean


def ratio(a, b):
    return a / b if b else None


def scope(tables):
    base = lambda row: row["scenario"] == "base" and row["evaluation"] == "planning" and row["policy"] == "optimized"
    finance = [row for row in tables["finance"] if base(row) and row["period_type"] == "Month"]
    holdout = {row["policy"]: row for row in tables["policy"] if row["scenario"] == "base" and row["evaluation"] == "holdout"}
    otb = [row for row in tables["otb"] if base(row) and row["period_type"] == "Month" and row["basis"] == "Cost value"]
    decisions = [row for row in tables["optimizer"] if base(row)]
    accuracy = [row for row in tables["accuracy"] if row["horizon_weeks"] == 12]
    return finance, holdout, otb, decisions, accuracy


REGISTRY = [
    ("revenue", "Modeled fulfilled sales", "SUM(simulated_revenue_cents)", "finance", "Month", "USD cents", "Base planning optimized"),
    ("cogs", "Cost of fulfilled units", "SUM(cogs_cents)", "finance", "Month", "USD cents", "Base planning optimized"),
    ("gross_profit", "Revenue less COGS", "Revenue - COGS", "finance", "Month", "USD cents", "Base planning optimized"),
    ("gross_margin", "Ratio of gross profit to revenue", "Gross profit / revenue", "finance", "Month", "Ratio", "Base planning optimized"),
    ("fill_rate", "Units served divided by demand", "SUM(sold_units) / SUM(demand_units)", "policy", "Policy horizon", "Ratio", "Base holdout optimized"),
    ("relevant_cost", "Holding, ordering and shortage costs", "SUM(total_relevant_cost_cents)", "policy", "Policy horizon", "USD cents", "Base holdout optimized"),
    ("investment", "Ending stock plus in-transit commitments", "Latest monthly working capital proxy", "finance", "Month", "USD cents", "Latest base planning month optimized"),
    ("otb", "Cost receipts less opening committed orders", "SUM(ending + COGS - opening - committed)", "otb", "Month and valuation basis", "USD cents", "Base planning cost value optimized"),
    ("budget_utilization", "Purchase spend divided by approved funding", "SUM(purchase_cents) / SUM(budget_cents)", "optimizer", "Week", "Ratio", "Base planning optimized"),
    ("accuracy_mae", "Equal-weight mean 12-week SKU-store holdout MAE", "AVERAGE(mae)", "accuracy", "Series and horizon", "Units", "12-week SKU-store holdouts"),
    ("fill_delta", "Optimized fill rate minus rate-based baseline", "Optimized fill rate - baseline fill rate", "policy", "Policy horizon", "Percentage-point fraction", "Base holdout"),
    ("cost_delta", "Optimized relevant cost minus rate-based baseline", "Optimized relevant cost - baseline relevant cost", "policy", "Policy horizon", "USD cents", "Base holdout"),
]


BI_MEASURES = dict(zip((row[0] for row in REGISTRY), (
    "Modeled Revenue", "Modeled COGS", "Modeled Gross Profit", "Modeled Gross Margin",
    "Optimized Holdout Fill Rate", "Optimized Holdout Cost", "Ending Investment", "Cost Open to Buy",
    "Planning Budget Utilization", "Holdout Series MAE", "Fill Rate Change", "Relevant Cost Change",
), strict=True))

def registry():
    names = ("metric", "definition", "formula", "source_table", "grain", "unit", "filter_context")
    return [dict(zip(names, row, strict=True)) | {
        "provenance": "DERIVED from SIMULATED planning and forecast outputs",
        "missing_value_behavior": "Blank when unavailable or the denominator is zero",
    } for row in REGISTRY]


def calculate(tables):
    finance, comparison, otb, decisions, accuracy = scope(tables)
    revenue = sum(row["simulated_revenue_cents"] for row in finance)
    cogs = sum(row["cogs_cents"] for row in finance)
    selected, baseline = comparison["optimized"], comparison["baseline"]
    fill = ratio(selected["sold_units"], selected["demand_units"])
    base = ratio(baseline["sold_units"], baseline["demand_units"])
    if not finance or not otb or not decisions:
        raise ValueError("Incomplete canonical KPI scope")
    return {
        "revenue": revenue, "cogs": cogs, "gross_profit": revenue-cogs, "gross_margin": ratio(revenue-cogs, revenue),
        "fill_rate": fill, "relevant_cost": selected["total_relevant_cost_cents"],
        "investment": max(finance, key=lambda row: row["period"])["working_capital_inventory_proxy_cents"],
        "otb": sum(row["ending_cents"]+row["net_sales_or_cogs_cents"]-row["opening_cents"]-
                   row["opening_order_commitments_cents"] for row in otb),
        "budget_utilization": ratio(sum(row["purchase_cents"] for row in decisions), sum(row["budget_cents"] for row in decisions)),
        "accuracy_mae": fmean(row["mae"] for row in accuracy if row["mae"] is not None) if any(
            row["mae"] is not None for row in accuracy
        ) else None,
        "fill_delta": fill-base if fill is not None and base is not None else None,
        "cost_delta": selected["total_relevant_cost_cents"]-baseline["total_relevant_cost_cents"],
    }


def reconcile(tables):
    from math import isclose
    finance, comparison, otb, decisions, accuracy = scope(tables)
    latest = max(finance, key=lambda row: row["period"])
    selected, baseline = comparison["optimized"], comparison["baseline"]
    expected = {
        "revenue": sum(row["simulated_revenue_cents"] for row in finance),
        "cogs": sum(row["cogs_cents"] for row in finance),
        "gross_profit": sum(row["gross_profit_cents"] for row in finance),
        "gross_margin": ratio(sum(row["gross_profit_cents"] for row in finance),
                              sum(row["simulated_revenue_cents"] for row in finance)),
        "fill_rate": selected["fill_rate"], "relevant_cost": selected["total_relevant_cost_cents"],
        "investment": latest["ending_inventory_at_cost_cents"] + next(row["in_transit_cents"] for row in tables["capital"]
            if row["period"] == latest["period"] and row["scenario"] == "base" and row["policy"] == "optimized"),
        "otb": sum(row["open_to_buy_cents"] for row in otb),
        "budget_utilization": ratio(sum((row["budget_utilization"] or 0) * row["budget_cents"] for row in decisions),
                                    sum(row["budget_cents"] for row in decisions)),
        "accuracy_mae": fmean(row["mae"] for row in accuracy if row["mae"] is not None) if any(
            row["mae"] is not None for row in accuracy
        ) else None,
        "fill_delta": selected["fill_rate"]-baseline["fill_rate"] if None not in (selected["fill_rate"], baseline["fill_rate"]) else None,
        "cost_delta": selected["total_relevant_cost_cents"]-baseline["total_relevant_cost_cents"],
    }
    values = calculate(tables)
    comparisons = []
    for row in registry():
        key = row["metric"]
        left, right = values[key], expected[key]
        ok = left == right or (left is not None and right is not None and isclose(left, right, rel_tol=1e-10))
        comparisons.append({"metric": key, "unit": row["unit"], "definition": row["definition"],
                            "canonical_python": left, "source_recomputed": right, "reconciled": ok,
                            "validation_scope": "Python values and static Excel/DAX formula mapping"})
    if not all(row["reconciled"] for row in comparisons):
        raise ValueError("Presentation KPIs do not reconcile.")
    return comparisons
