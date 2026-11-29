"""Reconciled monthly and quarterly merchandise planning in integer cents."""

from collections import defaultdict

from src.inventory.planning import ratio


def open_to_buy(beginning, sales_or_cogs, markdown, ending, committed):
    required_receipts = ending + sales_or_cogs + markdown - beginning
    return required_receipts, required_receipts - committed


def finance(flows, products, list_prices, budget, outlook):
    by_key = {item.key: item for item in products}
    periods = defaultdict(list)
    expected_demand = {
        (week, sku, store): units for week, sku, store, units in outlook
    }
    for row in flows:
        year, month, _ = row["week_start"].split("-")
        periods["Month", f"{year}-{month}"].append(row)
        periods["Quarter", f"{year}-Q{(int(month)-1)//3+1}"].append(row)
    statements, otb = [], []
    for (period_type, name), rows in periods.items():
        grouped = defaultdict(list)
        for row in rows:
            grouped[row["sku"], row["store"]].append(row)
        opening = ending = in_transit = opening_retail = ending_retail = receipts_retail = receipts_cost = 0
        gross_profit = revenue = cogs = markdown = holding = purchasing = forecast_revenue = 0
        opening_commitments_cost = opening_commitments_retail = 0
        for key, transactions in grouped.items():
            first, last = transactions[0], transactions[-1]
            item, list_price = by_key[key], list_prices[key]
            receipts = sum(row["receipt_units"] for row in transactions)
            units = sum(row["sold_units"] for row in transactions)
            if first["opening_units"] + receipts - units != last["ending_units"]:
                raise ValueError("Period inventory flow failed reconciliation.")
            opening += first["opening_units"] * item.unit_cost_cents
            ending += last["ending_units"] * item.unit_cost_cents
            opening_retail += first["opening_units"] * list_price
            ending_retail += last["ending_units"] * list_price
            receipts_retail += receipts * list_price
            receipts_cost += receipts * item.unit_cost_cents
            in_transit += last["in_transit_units"] * item.unit_cost_cents
            # Include only opening commitments scheduled to arrive in the period.
            opening_pipeline = sum(quantity for due, quantity in first["opening_pipeline"]
                                   if first["week_start"] <= due <= last["week_start"])
            opening_commitments_cost += opening_pipeline * item.unit_cost_cents
            opening_commitments_retail += opening_pipeline * list_price
            revenue += units * item.price_cents
            cogs += units * item.unit_cost_cents
            markdown += units * (list_price-item.price_cents)
            holding += sum(row["holding_cents"] for row in transactions)
            purchasing += sum(row["order_units"] for row in transactions) * item.unit_cost_cents
            forecast_revenue += round(sum(expected_demand[row["week_start"], *key]
                                          for row in transactions) * item.price_cents)
        gross_profit = revenue - cogs
        if opening + receipts_cost - cogs != ending or opening_retail + receipts_retail - revenue - markdown != ending_retail:
            raise ValueError("Financial inventory bridge failed reconciliation.")
        period_weeks = len({row["week_start"] for row in rows})
        forecast_units = sum(expected_demand[row["week_start"], row["sku"], row["store"]] for row in rows)
        demand_units = sum(row["demand_units"] for row in rows)
        sold_units = sum(row["sold_units"] for row in rows)
        average_inventory = sum(row["average_units"] * row["unit_cost_cents"] for row in rows) / period_weeks
        label = {"period_type": period_type, "period": name, "valuation_currency": "USD"}
        statements.append(label | {
            "simulated_revenue_cents": revenue, "cogs_cents": cogs, "gross_profit_cents": gross_profit,
            "gross_margin": ratio(gross_profit, revenue), "markdown_expense_cents": markdown,
            "full_price_revenue_cents": sum(row["sold_units"]*row["price_cents"] for row in rows
                                            if row["price_cents"] == list_prices[row["sku"], row["store"]]),
            "discounted_revenue_cents": sum(row["sold_units"]*row["price_cents"] for row in rows
                                            if row["price_cents"] < list_prices[row["sku"], row["store"]]),
            "average_inventory_at_cost_cents": average_inventory,
            "opening_inventory_at_cost_cents": opening, "ending_inventory_at_cost_cents": ending,
            "holding_cost_cents": holding, "in_transit_at_cost_cents": in_transit,
            "working_capital_inventory_proxy_cents": ending + in_transit,
            "purchasing_budget_cents": budget * period_weeks, "simulated_purchase_cents": purchasing,
            "remaining_budget_cents": budget * period_weeks-purchasing,
            "forecast_units_before_availability": forecast_units,
            "simulated_demand_units": demand_units, "fulfilled_units": sold_units,
            "lost_units": demand_units-sold_units, "fill_rate": ratio(sold_units, demand_units),
            "forecast_revenue_before_availability_cents": forecast_revenue,
            "simulation_minus_forecast_cents": revenue - forecast_revenue,
            "gmroi_for_period": ratio(gross_profit, average_inventory),
            "inventory_turnover_for_period": ratio(cogs, average_inventory),
        })
        for basis, begin, sales, reduction, last, commit, receipts in (
            ("Retail list value", opening_retail, revenue, markdown, ending_retail, opening_commitments_retail, receipts_retail),
            ("Cost value", opening, cogs, 0, ending, opening_commitments_cost, receipts_cost),
        ):
            need, amount = open_to_buy(begin, sales, reduction, last, commit)
            if need != receipts:
                raise ValueError("Open-to-buy failed the planned receipts bridge.")
            otb.append(label | {"basis": basis, "opening_cents": begin, "net_sales_or_cogs_cents": sales,
                               "markdown_cents": reduction, "ending_cents": last,
                               "opening_order_commitments_cents": commit,
                               "planned_receipts_cents": need, "open_to_buy_cents": amount})
    return statements, otb
