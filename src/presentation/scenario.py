"""Use the existing planning engine to recalculate interactive scenario assumptions."""

from src.inventory.planning import Product, simulate, summarize
from src.planning.scenarios import POLICIES, scenario_inputs


def recalculate(bundle, assumptions):
    config = bundle["assumptions"]
    products = [Product(**row) for row in config["product"]]
    rows = [row for row in bundle["tables"]["forecast"] if row["horizon_weeks"] == 12]
    panel = {}
    for item in products:
        records = sorted((row for row in rows if (row["series_key"], row["store_key"]) == item.key),
                         key=lambda row: row["target_week"])
        if len(records) != 12:
            raise ValueError("Each simulator product requires exactly twelve aligned forward weeks.")
        weeks = [row["target_week"] for row in records]
        if panel and weeks != next(iter(panel.values()))[0]:
            raise ValueError("Simulator dates do not align.")
        panel[item.key] = (weeks, [row["prediction"] for row in records])
    items, expected, paths, effective, _ = scenario_inputs(
        products, {key: data[1] for key, data in panel.items()}, weeks, config["planning"], assumptions,
    )
    metrics, orders, constraints, ledger = [], [], [], []
    for policy in POLICIES:
        flows, buys, decisions = simulate(items, weeks, expected, paths, effective, policy)
        summary = summarize(flows, items)
        revenue = sum(row["sold_units"]*row["price_cents"] for row in flows)
        budget = effective["weekly_budget_cents"]*len(weeks)
        metrics.append(summary | {
            "policy": policy, "revenue_cents": revenue,
            "gross_margin": summary["gross_profit_cents"]/revenue if revenue else None,
            "working_capital_cents": sum((row["ending_units"]+row["in_transit_units"])*row["unit_cost_cents"]
                                         for row in flows if row["week_start"] == weeks[-1]),
            "budget_utilization": summary["purchasing_cents"]/budget if budget else None,
        })
        ledger.extend({"policy": policy, **row} for row in flows)
        orders.extend({"policy": policy, **row} for row in buys)
        constraints.extend({"policy": policy, **row} for row in decisions)
    return {"metrics": metrics, "orders": orders, "constraints": constraints, "settings": effective, "flows": ledger}
