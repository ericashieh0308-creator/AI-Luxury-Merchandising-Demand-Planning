"""Run matched policy comparisons and explicit synthetic scenario sensitivities."""

from dataclasses import replace
from math import isfinite

from src.finance.planning import finance
from src.inventory.planning import Product, health, simulate, summarize
from src.merchandising.intelligence import segment

POLICIES = ("baseline", "forecast", "optimized")
SENSITIVITY = {
    "demand_plus_10_percent": {"demand": 1.10}, "discount_10_percent": {"discount": 0.10},
    "margin_cost_plus_10_percent": {"cost": 1.10}, "lead_plus_one_week": {"extra_lead": 1},
    "service_target_95_percent": {"service": 0.95}, "holding_rate_30_percent": {"holding": 0.30},
    "budget_minus_10_percent": {"budget": 0.90},
}


def scenario_inputs(products, forecast, weeks, assumptions, settings, actual=None):
    demand, discount, cost, supply, budget = (settings.get(key, default) for key, default in (
        ("demand", 1), ("discount", 0), ("cost", 1), ("supply", 1), ("budget", 1),
    ))
    lead = settings.get("extra_lead", 0)
    if (not all(isfinite(value) for value in (demand, discount, cost, supply, budget))
            or min(demand, supply, budget) < 0 or not 0 <= discount < 1 or cost <= 0
            or type(lead) is not int or lead < 0):
        raise ValueError("Invalid scenario assumptions.")
    products = list(products)
    expected = {key: [max(0, value*demand) for value in values] for key, values in forecast.items()}
    # No randomness. Future simulated paths vary around expected sales on a fixed schedule.
    paths = {key: [round(max(0, value*demand)) for value in values] for key, values in actual.items()} if actual is not None else {
        key: [round(value*(0.80, 1.20, 1.00)[index % 3]) for index, value in enumerate(values)]
        for key, values in expected.items()
    }
    if settings.get("launch"):
        item = replace(products[0], sku="SIM-LAUNCH", category="Synthetic launch", starting_units=0, age_weeks=0)
        products.append(item)
        expected[item.key] = [0 if index < 2 else float(min(index-1, 4)) for index in range(len(weeks))]
        paths[item.key] = [round(value) for value in expected[item.key]]
    list_prices = {item.key: item.price_cents for item in products}
    products = [replace(item, price_cents=round(item.price_cents*(1-discount)),
                        unit_cost_cents=round(item.unit_cost_cents*cost), lead_weeks=item.lead_weeks+lead,
                        supply_units=int(item.supply_units*supply)) for item in products]
    effective = assumptions | {
        "weekly_budget_cents": round(assumptions["weekly_budget_cents"]*budget),
        "service_target": settings.get("service", assumptions["service_target"]),
        "annual_holding_rate": settings.get("holding", assumptions["annual_holding_rate"]),
    }
    return products, expected, paths, effective, list_prices


def comparison(summary, baseline):
    return {
        f"delta_vs_baseline_{key}": summary[key] - baseline[key] if summary[key] is not None and baseline[key] is not None else None
        for key in ("fill_rate", "cycle_service_level", "ending_inventory_value_cents", "holding_cents", "shortage_cents",
                    "gross_profit_cents", "working_capital_cents", "budget_utilization", "total_relevant_cost_cents")
    }


def plan(config, data):
    products = [Product(**entry) for entry in config["product"]]
    outputs = {name: [] for name in (
        "assortment_segmentation", "inventory_health", "inventory_risk_register", "replenishment_recommendations",
        "replenishment_policy_comparison", "inventory_simulation_results", "merchandise_optimization_results",
        "optimization_constraint_summary", "purchasing_budget_allocation", "open_to_buy_plan",
        "working_capital_analysis", "commercial_financial_plan", "budget_variance_analysis",
        "scenario_comparison", "sensitivity_analysis",
    )}
    specs = [("planning", name, values) for name, values in config["scenario"].items()]
    specs.extend(("sensitivity", name, values) for name, values in SENSITIVITY.items())
    specs.append(("holdout", "base", {}))
    for purpose, scenario, settings in specs:
        panel = data["holdout" if purpose == "holdout" else "forward"]
        weeks, forecast, demand = panel["weeks"], panel["predictions"], panel.get("actual")
        items, expected, matched, effective, list_prices = scenario_inputs(
            products, forecast, weeks, config["planning"], settings, demand,
        )
        policies = POLICIES if purpose != "sensitivity" else ("optimized",)
        baseline = None
        for policy in policies:
            label = {"domain": "synthetic_planning", "input_provenance": "SIMULATED", "provenance": "SIMULATED",
                     "analytical_status": "Policy simulation; human approval required", "scenario": scenario,
                     "evaluation": purpose, "policy": policy, "currency": "USD", "unit": "units",
                     "forecast_snapshot": data["source_snapshot"]}
            flows, recommendations, decisions = simulate(items, weeks, expected, matched, effective, policy)
            summary = summarize(flows, items)
            summary["working_capital_cents"] = sum(
                (row["ending_units"]+row["in_transit_units"])*row["unit_cost_cents"]
                for row in flows if row["week_start"] == weeks[-1]
            )
            summary["budget_utilization"] = (summary["purchasing_cents"]/(effective["weekly_budget_cents"]*len(weeks))
                                             if effective["weekly_budget_cents"] else None)
            summary["gross_margin"] = (summary["gross_profit_cents"]/sum(row["sold_units"]*row["price_cents"] for row in flows)
                                       if summary["sold_units"] else None)
            summary["service_target_assumed"] = effective["service_target"]
            summary["planning_revenue_cents"] = sum(row["sold_units"]*row["price_cents"] for row in flows)
            if baseline is None:
                baseline = summary
            if purpose != "sensitivity":
                outputs["replenishment_policy_comparison"].append(label | summary | comparison(summary, baseline))
                outputs["inventory_simulation_results"].extend(label | row for row in flows)
            if policy != "optimized":
                continue
            target = "sensitivity_analysis" if purpose == "sensitivity" else "scenario_comparison"
            outputs[target].append(label | summary | {"assumptions": settings})
            if purpose == "sensitivity":
                continue
            outputs["replenishment_recommendations"].extend(label | row for row in recommendations)
            outputs["merchandise_optimization_results"].extend(label | row for row in decisions)
            outputs["optimization_constraint_summary"].extend(label | {
                key: row[key] for key in ("week_start", "status", "feasible", "budget_cents", "purchase_cents",
                                         "storage_units_available", "storage_units_used", "binding_constraints",
                                         "unallocated_units", "budget_utilization")
            } for row in decisions)
            for row in recommendations:
                item = next(product for product in items if product.key == (row["sku"], row["store"]))
                outputs["purchasing_budget_allocation"].append(label | row | {
                    "moq_units_assumed": item.moq, "case_pack_units_assumed": item.pack,
                    "supply_limit_units_assumed": item.supply_units, "store_limit_units_assumed": item.store_limit,
                })
            outputs["assortment_segmentation"].extend(label | row for row in segment(items, flows, expected))
            item_by_key = {item.key: item for item in items}
            index = {week: i for i, week in enumerate(weeks)}
            for row in flows:
                key = row["sku"], row["store"]
                outlook = expected[key][index[row["week_start"]]+1:]
                result = health(item_by_key[key], row, outlook, effective["annual_holding_rate"])
                record = label | {field: row[field] for field in ("week_start", "sku", "store", "category", "ending_units")} | result
                outputs["inventory_health"].append(record)
                if result.get("potential_stockout") or result.get("excess_inventory_units"):
                    outputs["inventory_risk_register"].append(record)
            outlook = [(week, *key, values[i]) for key, values in expected.items() for i, week in enumerate(weeks)]
            statements, otb = finance(flows, items, list_prices, effective["weekly_budget_cents"], outlook)
            outputs["commercial_financial_plan"].extend(label | row for row in statements)
            outputs["open_to_buy_plan"].extend(label | row for row in otb)
            for row in statements:
                period = {"period": row["period"], "period_type": row["period_type"]}
                outputs["working_capital_analysis"].append(label | period | {
                    "inventory_at_cost_cents": row["ending_inventory_at_cost_cents"],
                    "in_transit_cents": row["in_transit_at_cost_cents"],
                    "inventory_investment_proxy_cents": row["working_capital_inventory_proxy_cents"],
                    "limit_cents": effective["working_capital_limit_cents"],
                })
                outputs["budget_variance_analysis"].append(label | period | {key: row[key] for key in (
                    "purchasing_budget_cents", "simulated_purchase_cents", "remaining_budget_cents",
                    "simulated_revenue_cents", "forecast_revenue_before_availability_cents", "simulation_minus_forecast_cents",
                )} | {"actual_status": "Simulation only"})
    base = next(row for row in outputs["scenario_comparison"] if row["scenario"] == "base" and row["evaluation"] == "planning")
    outputs["sensitivity_analysis"] = [row | {
        key.replace("delta_vs_baseline_", "delta_vs_base_"): value for key, value in comparison(row, base).items()
    } for row in outputs["sensitivity_analysis"]]
    return outputs
