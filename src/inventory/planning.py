"""Weekly lost-sales simulation with matched policy inputs and stock conservation."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from math import ceil, sqrt
from statistics import fmean, pstdev, NormalDist

from src.optimization.purchasing import allocate


@dataclass(frozen=True)
class Product:
    sku: str
    store: str
    category: str
    unit_cost_cents: int
    price_cents: int
    starting_units: int
    lead_weeks: int
    pack: int
    moq: int
    supply_units: int
    store_limit: int
    priority: int
    order_cost_cents: int
    shortage_cost_cents: int
    age_weeks: int
    baseline_weekly_units: int

    def __post_init__(self):
        if (min(self.unit_cost_cents, self.price_cents, self.lead_weeks, self.pack, self.moq,
                self.store_limit, self.priority, self.baseline_weekly_units) < 1
                or min(self.starting_units, self.supply_units, self.order_cost_cents,
                       self.shortage_cost_cents, self.age_weeks) < 0):
            raise ValueError("Invalid synthetic product assumptions.")

    @property
    def key(self):
        return (self.sku, self.store)


def ratio(numerator, denominator):
    return numerator / denominator if denominator > 0 else None


def replenishment(product, expected, position, strategy, service, annual_rate):
    """Inventory position covers on-hand and outstanding orders. Lost sales are not backlogged."""
    if not expected or any(value < 0 for value in expected) or position < 0:
        raise ValueError("Replenishment requires nonnegative inventory position and forecast history.")
    if not 0.5 <= service < 1 or annual_rate < 0:
        raise ValueError("Invalid service-level or holding-cost assumption.")
    values = [product.baseline_weekly_units] * len(expected) if strategy == "baseline" else expected
    lead_values = (values + [values[-1]] * product.lead_weeks)[:product.lead_weeks]
    lead_demand = sum(lead_values)
    sigma = pstdev(values) if len(values) > 1 else 0
    safety = ceil(NormalDist().inv_cdf(service) * sigma * sqrt(product.lead_weeks))
    reorder = ceil(lead_demand) + safety
    target = reorder + ceil(values[min(product.lead_weeks, len(values)-1)])
    requested = max(0, target - position) if position <= reorder else 0
    if requested:
        requested = ceil(max(requested, product.moq) / product.pack) * product.pack
    eoq = sqrt(2 * fmean(values) * 52 * product.order_cost_cents / (annual_rate * product.unit_cost_cents)) if annual_rate and fmean(values) else None
    return {
        "lead_time_demand": lead_demand,
        "lead_forecast_extension_weeks_assumed": max(0, product.lead_weeks-len(values)),
        "safety_stock_units": safety, "reorder_point_units": reorder,
        "target_stock_units": target, "requested_units": requested, "eoq_units": eoq,
    }


def simulate(products, weeks, expectations, demand, planning, policy):
    """Decisions use the frozen origin forecast before each week's demand is revealed."""
    if (not weeks or len(weeks) != len(set(weeks))
            or weeks != sorted(weeks) or len({product.key for product in products}) != len(products)):
        raise ValueError("Weeks and product-store keys must be unique and chronological.")
    for product in products:
        if (len(expectations[product.key]) != len(weeks) or len(demand[product.key]) != len(weeks)
                or any(value < 0 for value in expectations[product.key])
                or any(type(value) is not int or value < 0 for value in demand[product.key])):
            raise ValueError("Demand and expected paths must align and be nonnegative.")
    stock = {product.key: product.starting_units for product in products}
    pipeline = {product.key: [] for product in products}
    flows, recommendations, decisions = [], [], []
    for index, week in enumerate(weeks):
        requests, receipts, positions, opening_pipeline = {}, {}, {}, {}
        for product in products:
            key = product.key
            opening_pipeline[key] = [
                ((date.fromisoformat(week) + timedelta(weeks=due-index)).isoformat(), quantity)
                for due, quantity in pipeline[key]
            ]
            received = sum(quantity for due, quantity in pipeline[key] if due == index)
            receipts[key] = received
            pipeline[key] = [(due, quantity) for due, quantity in pipeline[key] if due > index]
            stock[key] += received
            positions[key] = stock[key] + sum(quantity for _, quantity in pipeline[key])
            requests[key] = replenishment(product, expectations[key][index:], positions[key], policy,
                                          planning["service_target"], planning["annual_holding_rate"])
        available_storage = planning["storage_units"] - sum(positions.values())
        result = allocate(products, positions, requests, planning["weekly_budget_cents"], available_storage,
                          planning["maximum_solver_nodes"], optimized=policy == "optimized",
                          holding_rate=planning["annual_holding_rate"])
        decisions.append({"week_start": week, **{key: value for key, value in result.items() if key != "orders"}})
        for product in products:
            key = product.key
            quantity = result["orders"].get(key, 0)
            opening = stock[key] - receipts[key]
            if quantity:
                pipeline[key].append((index + product.lead_weeks, quantity))
            realized = demand[key][index]
            served = min(realized, stock[key])
            lost = realized - served
            available = stock[key]
            stock[key] -= served
            if opening + receipts[key] - served != stock[key] or stock[key] < 0:
                raise ValueError("Inventory flow failed conservation.")
            average = (available + stock[key]) / 2
            holding = round(average * product.unit_cost_cents * planning["annual_holding_rate"] / 52)
            ordering = product.order_cost_cents if quantity else 0
            shortage = lost * product.shortage_cost_cents
            identity = {"week_start": week, "sku": product.sku, "store": product.store, "category": product.category}
            recommendations.append(identity | requests[key] | {
                "recommended_order_units": quantity, "unallocated_units": max(0, requests[key]["requested_units"]-quantity),
                "inventory_position_units": positions[key], "order_cost_cents": quantity * product.unit_cost_cents,
                "lead_weeks_assumed": product.lead_weeks, "decision_status": result["status"],
                "review_status": "Human approval required",
            })
            flows.append(identity | {
                "opening_units": opening, "receipt_units": receipts[key], "order_units": quantity,
                "ending_units": stock[key], "in_transit_units": sum(value for _, value in pipeline[key]),
                "opening_pipeline": opening_pipeline[key], "average_units": average, "demand_units": realized, "sold_units": served, "lost_units": lost,
                "price_cents": product.price_cents, "unit_cost_cents": product.unit_cost_cents,
                "holding_cents": holding, "ordering_cents": ordering, "shortage_cents": shortage,
                "total_relevant_cost_cents": holding + ordering + shortage,
            })
    return flows, recommendations, decisions


def summarize(flows, products):
    demand = sum(row["demand_units"] for row in flows)
    sold = sum(row["sold_units"] for row in flows)
    final_week = max(row["week_start"] for row in flows)
    final = [row for row in flows if row["week_start"] == final_week]
    periods = len({row["week_start"] for row in flows})
    active = [row for row in flows if row["demand_units"]]
    by_key = defaultdict(list)
    for row in flows:
        by_key[row["sku"], row["store"]].append(row)
    cycles = []
    for rows in by_key.values():
        receipts = [index for index, row in enumerate(rows) if row["receipt_units"]]
        for start, end in zip(receipts, receipts[1:]):
            cycle = rows[start:end]
            if any(row["demand_units"] for row in cycle):
                cycles.append(not any(row["lost_units"] for row in cycle))
    purchase = sum(row["order_units"] * row["unit_cost_cents"] for row in flows)
    return {
        "demand_units": demand, "sold_units": sold, "lost_units": demand - sold,
        "fill_rate": ratio(sold, demand),
        "cycle_service_level": ratio(sum(cycles), len(cycles)), "complete_demand_cycles": len(cycles),
        "weekly_review_service_level": ratio(sum(row["lost_units"] == 0 for row in active), len(active)),
        "average_inventory_units": sum(row["average_units"] for row in flows) / periods,
        "ending_inventory_units": sum(row["ending_units"] for row in final),
        "ending_inventory_value_cents": sum(row["ending_units"] * row["unit_cost_cents"] for row in final),
        "gross_profit_cents": sum(row["sold_units"] * (row["price_cents"]-row["unit_cost_cents"]) for row in flows),
        "purchasing_cents": purchase,
        **{key: sum(row[key] for row in flows) for key in (
            "holding_cents", "ordering_cents", "shortage_cents", "total_relevant_cost_cents"
        )},
    }


def health(product, flow, outlook, annual_rate):
    """ATP is current available units with no outstanding customer commitments assumed."""
    if (flow["ending_units"] < 0 or flow["in_transit_units"] < 0
            or flow["receipt_units"] < 0 or annual_rate < 0
            or any(value is None or value < 0 for value in outlook)):
        return {"health_status": "Invalid inventory or target", "weeks_of_supply": None}
    average = fmean(outlook) if outlook else None
    cover = ratio(flow["ending_units"], average) if average is not None else None
    excess = max(0, flow["ending_units"] - ceil((average or 0) * (product.lead_weeks + 2))) if average is not None else None
    return {
        "health_status": "Insufficient forecast history" if not outlook else "Zero forecast demand" if not average else "Evaluated",
        "weeks_of_supply": cover, "days_of_inventory": cover * 7 if cover is not None else None,
        "inventory_position_units": flow["ending_units"] + flow["in_transit_units"],
        "available_to_promise_units": flow["ending_units"],
        "potential_stockout": flow["ending_units"] < sum(outlook[:product.lead_weeks]) if len(outlook) >= product.lead_weeks else None,
        "lead_time_coverage_weeks": min(len(outlook), product.lead_weeks),
        "excess_inventory_units": excess, "excess_inventory_cents": excess * product.unit_cost_cents if excess is not None else None,
        "inventory_age_weeks_assumed": product.age_weeks,
        "sell_through": ratio(flow["sold_units"], flow["opening_units"] + flow["receipt_units"]),
        "turnover_for_week": ratio(flow["sold_units"], flow["average_units"]),
    }
