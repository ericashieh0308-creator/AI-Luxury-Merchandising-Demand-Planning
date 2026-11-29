"""Generate management reports from the same records exported for analytics."""

REPORTS = {
    "weekly_merchandising_performance_report.md": ("Weekly Merchandising Performance Report", "markdown"),
    "weekly_inventory_exception_report.md": ("Weekly Inventory Exception Report", "replenishment"),
    "monthly_demand_planning_report.md": ("Monthly Demand Planning Report", "uncertainty"),
    "monthly_commercial_finance_report.md": ("Monthly Commercial Finance Report", "margin"),
    "executive_planning_brief.md": ("Executive Planning Brief", "budget"),
    "scenario_comparison_report.md": ("Scenario Comparison Report", "delay"),
    "management_action_plan.md": ("Management Action Plan", "review"),
}


def render(outputs, evidence, observed_status, observed_count):
    base = next(row for row in outputs["scenario_comparison"] if row["scenario"] == "base" and row["evaluation"] == "planning")
    if base["fill_rate"] is not None:
        fill = f"{base['fill_rate']:.1%}"
    else:
        fill = "unavailable"
    material = next(row for row in outputs["replenishment_policy_comparison"] if
                    row["scenario"] == "base" and row["evaluation"] == "holdout" and row["policy"] == "optimized")
    monthly = [row for row in outputs["commercial_financial_plan"] if row["scenario"] == "base"
               and row["evaluation"] == "planning" and row["period_type"] == "Month"]
    latest = max(monthly, key=lambda row: row["period"])
    result = {}
    for name, (title, topic) in REPORTS.items():
        response = evidence[topic]
        result[name] = [
            f"# {title}", "", "**Private planning output.** Prescriptive results are simulated.",
            "", "## Executive summary", "", response["answer"],
            "", "## Performance and forecast outlook", "",
            f"Base planning fill rate is {fill}, with {base['lost_units']:,} modeled units lost.",
            f"Base holdout simulation changed total relevant cost by {material['delta_vs_baseline_total_relevant_cost_cents']:,} cents versus the matched baseline.",
            f"The latest planning month ({latest['period']}) has {latest['forecast_revenue_before_availability_cents']:,} cents of pre-availability revenue outlook.",
            "", "## Inventory and financial risk", "",
            f"Base ending modeled inventory investment is {base['working_capital_cents']:,} cents including in-transit inventory.",
            f"The exception register contains {len(outputs['planning_exception_register']):,} review records.",
            "", "## Action and limitations", "", response["recommended_action"], response["evidence_limitations"],
            f"Observed commercial evidence: {observed_status}. Rows of descriptive output: {observed_count:,}.",
            "The inventory investment measure excludes payables and receivables. No order is placed by this workflow.",
            "", "## Supporting evidence", "",
            *[f"- `{ref}`" for ref in response["references"]],
            "- `commercial_financial_plan.csv`", "- `replenishment_policy_comparison.csv`",
            "- `planning_exception_register.csv`",
        ]

    scenario_table = [
        "", "## Scenario scorecard", "",
        "| Scenario | Revenue cents | Gross profit cents | Ending investment cents | Fill rate | Relevant cost cents |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in outputs["scenario_comparison"]:
        if row["evaluation"] == "planning":
            rate = f"{row['fill_rate']:.1%}" if row["fill_rate"] is not None else "Unavailable"
            scenario_table.append(f"| {row['scenario']} | {row['planning_revenue_cents']:,} | {row['gross_profit_cents']:,} | "
                                  f"{row['working_capital_cents']:,} | {rate} | {row['total_relevant_cost_cents']:,} |")
    result["scenario_comparison_report.md"].extend(scenario_table)
    finance_table = [
        "", "## Monthly financial bridge", "",
        "| Month | Revenue cents | COGS cents | Gross profit cents | Gross margin | Purchases cents |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in monthly:
        margin = f"{row['gross_margin']:.1%}" if row["gross_margin"] is not None else "Unavailable"
        finance_table.append(f"| {row['period']} | {row['simulated_revenue_cents']:,} | {row['cogs_cents']:,} | "
                             f"{row['gross_profit_cents']:,} | {margin} | {row['simulated_purchase_cents']:,} |")
    result["monthly_commercial_finance_report.md"].extend(finance_table)
    demand_table = [
        "", "## Monthly demand and availability", "",
        "| Month | Forecast units | Simulated demand | Fulfilled | Lost |",
        "|---|---:|---:|---:|---:|",
    ]
    demand_table.extend(f"| {row['period']} | {row['forecast_units_before_availability']:.1f} | "
                        f"{row['simulated_demand_units']:,} | {row['fulfilled_units']:,} | {row['lost_units']:,} |"
                        for row in monthly)
    result["monthly_demand_planning_report.md"].extend(demand_table)
    actions = ["", "## Priority actions", ""]
    actions.extend(f"- {row['evidence_id']} ({row['severity']}), {row['suggested_owner']}. {row['recommended_action']}"
                   for row in outputs["planning_exception_register"][:12])
    result["management_action_plan.md"].extend(actions)
    return result
