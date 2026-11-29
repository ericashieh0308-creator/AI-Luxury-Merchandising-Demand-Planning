"""Deterministic planning answers built from cited rows and explicit assumptions."""

QUESTIONS = {
    "replenishment": "Which SKUs should we prioritize for replenishment?",
    "excess": "Which categories have the highest excess inventory exposure?",
    "margin": "What is driving the projected gross margin change?",
    "budget": "How should we allocate a limited purchasing budget?",
    "markdown": "Which products require markdown review?",
    "delay": "What happens if supplier lead times increase?",
    "uncertainty": "Which forecasts have the highest uncertainty?",
    "review": "Which recommendations require human review?",
}


def pick(rows, order, count=3):
    return sorted(rows, key=order, reverse=True)[:count]


def build(outputs, forecast):
    def base(name):
        return [row for row in outputs[name] if row["scenario"] == "base" and row["evaluation"] == "planning"]

    allocations = base("purchasing_budget_allocation")
    first = min((row["week_start"] for row in allocations if row["recommended_order_units"]),
                default=min(row["week_start"] for row in allocations))
    rows = [row for row in allocations if row["week_start"] == first and row["recommended_order_units"]]
    funding = pick(rows, lambda row: row["order_cost_cents"])
    limited = [row for row in outputs["purchasing_budget_allocation"] if row["scenario"] == "budget_reduction"
               and row["evaluation"] == "planning"]
    budget_week = min((row["week_start"] for row in limited if row["recommended_order_units"]),
                      default=min(row["week_start"] for row in limited))
    budget_orders = [row for row in limited if row["week_start"] == budget_week and row["recommended_order_units"]]
    budget_row = next(row for row in outputs["merchandise_optimization_results"]
                      if row["scenario"] == "budget_reduction" and row["evaluation"] == "planning"
                      and row["week_start"] == budget_week)
    budget_metrics = {key: budget_row[key] for key in ("scenario", "week_start", "budget_cents",
                                                      "purchase_cents", "budget_utilization", "unallocated_units")}
    stock = base("inventory_health")
    date = max((row["week_start"] for row in stock if row["excess_inventory_cents"] is not None), default=None)
    costs = {}
    for row in stock:
        if row["week_start"] == date and row["excess_inventory_cents"] is not None:
            costs[row["category"]] = costs.get(row["category"], 0) + row["excess_inventory_cents"]
    excess = pick([{"category": category, "week_start": date, "excess_inventory_cents": value}
                   for category, value in costs.items() if value], lambda row: row["excess_inventory_cents"])
    scenarios = {row["scenario"]: row for row in outputs["scenario_comparison"] if row["evaluation"] == "planning"}
    def report_row(name):
        row = scenarios[name]
        return {key: row[key] for key in ("scenario", "gross_profit_cents", "gross_margin", "planning_revenue_cents",
                                         "fill_rate", "shortage_cents", "working_capital_cents", "assumptions")}

    def order_row(row):
        return {key: row[key] for key in ("sku", "store", "week_start", "recommended_order_units",
                                         "order_cost_cents", "review_status")}

    margin = [report_row(name) for name in ("base", "cost_inflation", "markdown_clearance")]
    def margin_text(value):
        return f"{value:.1%}" if value is not None else "unavailable"

    delay = [report_row(name) for name in ("base", "supplier_delay")]
    markdown = [{"sku": row["sku"], "store": row["store"], "category": row["category"],
                 "inventory_age_weeks_assumed": row["inventory_age_weeks_assumed"],
                 "slow_moving_signal": row["slow_moving_signal"], "potential_dead_stock": row["potential_dead_stock"]}
                for row in base("assortment_segmentation") if row["slow_moving_signal"]]
    uncertainty = pick([row for row in forecast if row["interval_width"] is not None],
                       lambda row: row["interval_width"])
    without_intervals = sum(row["interval_width"] is None for row in forecast)
    exception_rows = outputs["planning_exception_register"]
    review = pick([{"exception": row["exception"], "severity": row["severity"], "review_status": row["review_status"],
                    "evidence_id": row["evidence_id"]} for row in exception_rows],
                  lambda row: {"Critical": 3, "High": 2, "Medium": 1}[row["severity"]])

    def answer(text, metrics, reference, assumptions, action, limitation="Synthetic planning assumptions; validate before operational use."):
        return {"answer": text, "supporting_metrics": metrics, "references": [reference],
                "assumptions": assumptions, "data_provenance": "SIMULATED / DERIVED",
                "evidence_limitations": limitation, "recommended_action": action}

    responses = {
        "replenishment": answer(
            ("For the week of " + first + ", review " + ", ".join(
                f"{row['sku']} for {row['recommended_order_units']} units" for row in funding) + ".")
            if funding else "The first optimized review week has no positive purchase recommendations.",
            [order_row(row) for row in funding], "purchasing_budget_allocation.csv",
            ["Base scenario", "Earliest week with a proposed order", "Integer order constraints"],
            "Check supplier commitments and submit proposed quantities for human approval.",
        ),
        "excess": answer(
            f"{excess[0]['category']} has the largest flagged excess at {excess[0]['excess_inventory_cents']:,} cents."
            if excess else "No category had flagged excess in the latest week with quantified forward coverage.",
            excess, "inventory_health.csv", ["Base scenario", "Latest week with quantified forward coverage", "Forward coverage threshold"],
            "Review the last quantified coverage indicators before moving inventory.",
            "The terminal week has insufficient forward coverage; unavailable stock values are not zero.",
        ),
        "margin": answer(
            f"Gross margin is {margin_text(margin[0]['gross_margin'])} in base and "
            f"{margin_text(margin[1]['gross_margin'])} under cost inflation. "
            f"Clearance produces {margin_text(margin[2]['gross_margin'])} gross margin.",
            margin, "scenario_comparison.csv", ["Cost inflation changes unit cost", "Clearance changes price and modeled volume"],
            "Review the scenario profit and volume together; test supplier terms before acting.",
        ),
        "budget": answer(
            f"The reduced-budget scenario allocates {budget_row['purchase_cents']:,} of {budget_row['budget_cents']:,} cents "
            f"for the week of {budget_week}, across {len(budget_orders)} product-store orders.",
            [budget_metrics, *[order_row(row) for row in budget_orders]], "purchasing_budget_allocation.csv",
            ["Budget reduction scenario", "Configured budget, supply, MOQ and case packs"], "Confirm available budget and approve allocations.",
        ),
        "markdown": answer(
            f"{len(markdown)} base scenario items meet the aged slow-moving rule." if markdown else
            "No base scenario item met the aged slow-moving rule.",
            markdown, "assortment_segmentation.csv", ["At least 12 weeks of assumed age with stock", "At most two units sold in the last four weeks"],
            "Validate lot age and profitability before proposing a markdown.",
        ),
        "delay": answer(
            f"Under the delay scenario modeled shortage cost is {delay[1]['shortage_cents']:,} cents, versus {delay[0]['shortage_cents']:,} cents in base.",
            delay, "scenario_comparison.csv", ["Supplier delay adds the configured weeks", "Same simulated demand path as base"],
            "Review lead-time buffers and supplier dates.",
        ),
        "uncertainty": answer(
            f"{uncertainty[0]['sku']} has the widest available interval at {uncertainty[0]['interval_width']:.2f} units."
            if uncertainty else "No calibrated intervals are available for the selected synthetic outlook.",
            uncertainty + [{"forecast_rows_without_bounds": without_intervals}], "forecast_uncertainty_evidence.csv",
            ["Phase 3 forward forecast bounds"], "Escalate wide or unavailable bounds before applying safety stock.",
            "Missing bounds are insufficient evidence and do not imply high confidence.",
        ),
        "review": answer(
            f"All consequential orders require human approval. The simulation generated {len(exception_rows):,} review records.",
            review, "planning_exception_register.csv", ["Deterministic severity rules"],
            "Assign exceptions by suggested role and approve purchase decisions independently.",
        ),
    }

    responses["budget"]["references"].append("merchandise_optimization_results.csv")
    return responses


def respond(question, entries):
    text = question.casefold().strip()
    if text in entries:
        return entries[text]
    for topic, words in (
        ("excess", ("excess", "overstock")), ("margin", ("margin", "profit")), ("budget", ("budget", "allocat")),
        ("markdown", ("markdown",)), ("delay", ("delay", "lead time")), ("uncertainty", ("uncertain", "confidence")),
        ("review", ("human", "review")), ("replenishment", ("replenish", "priorit")),
    ):
        if any(word in text for word in words):
            return entries[topic]
    return {"answer": "The planning evidence does not support an answer to this question.", "supporting_metrics": [],
            "references": [], "assumptions": [], "data_provenance": "No supporting evidence",
            "evidence_limitations": "The deterministic assistant answers supported planning intents.",
            "recommended_action": "Ask about replenishment, excess, margin, budget, markdown, lead time, uncertainty, or review."}
