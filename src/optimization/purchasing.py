"""Exact bounded integer allocation by branch-and-bound, with a transparent heuristic."""

from math import ceil, isfinite


def objective(product, units, position, request, holding_rate):
    protected = min(units, max(0, request["target_stock_units"] - position))
    carrying = round(units * product.unit_cost_cents * holding_rate / 52)
    return (
        protected * product.priority * (max(0, product.price_cents-product.unit_cost_cents) + product.shortage_cost_cents)
        - carrying - (product.order_cost_cents if units else 0)
    )


def validate_orders(products, positions, requests, orders, budget, storage):
    if set(orders) - {item.key for item in products} or budget < 0 or storage < 0:
        return False
    for item in products:
        units = orders.get(item.key, 0)
        required = requests[item.key].get("minimum_service_units", 0)
        if (type(units) is not int or units < required or units < 0 or units % item.pack
                or (units and units < item.moq) or units > min(item.supply_units, requests[item.key]["requested_units"])
                or positions[item.key] + units > item.store_limit):
            return False
    return (sum(orders.get(item.key, 0) * item.unit_cost_cents for item in products) <= budget
            and sum(orders.values()) <= storage)


def allocate(products, positions, requests, budget, storage, node_limit, *, optimized=True, holding_rate=0.24):
    if (not products or node_limit < 1 or not isfinite(holding_rate) or holding_rate < 0
            or len({item.key for item in products}) != len(products)):
        raise ValueError("Invalid solver inputs.")
    choices = []
    for item in products:
        needed = requests[item.key].get("minimum_service_units", 0)
        cap = min(item.supply_units, requests[item.key]["requested_units"], item.store_limit - positions[item.key],
                  budget // item.unit_cost_cents, storage)
        start = max(item.pack, ceil(max(item.moq, needed) / item.pack) * item.pack)
        options = ([0] if not needed and cap >= 0 else []) + list(range(start, cap + 1, item.pack))
        choices.append([(quantity, objective(item, quantity, positions[item.key], requests[item.key], holding_rate))
                        for quantity in options])
    if not all(choices):
        return report("Infeasible", {}, None, 0, budget, storage, products, requests, positions, False)
    nodes = 0
    limited = False
    best, value = None, None
    if optimized:
        maxima = [0] * (len(choices) + 1)
        for index in range(len(choices) - 1, -1, -1):
            choices[index].sort(key=lambda pair: (-pair[1], pair[0]))
            maxima[index] = maxima[index + 1] + max(score for _, score in choices[index])

        def search(index, remaining_budget, remaining_space, score, order):
            nonlocal nodes, limited, best, value
            if nodes >= node_limit:
                limited = True
                return
            nodes += 1
            if value is not None and score + maxima[index] <= value:
                return
            if index == len(products):
                best, value = order.copy(), score
                return
            item = products[index]
            for quantity, benefit in choices[index]:
                spend = quantity * item.unit_cost_cents
                if quantity <= remaining_space and spend <= remaining_budget:
                    order[item.key] = quantity
                    search(index+1, remaining_budget-spend, remaining_space-quantity, score+benefit, order)
                if limited:
                    return

        search(0, budget, storage, 0, {})
        status = "Feasible node limit" if limited and best is not None else "Node limit without solution" if limited else (
            "Optimal" if best is not None else "Infeasible"
        )
    else:
        best, value, remaining_space, remaining_budget = {}, 0, storage, budget
        ranking = sorted(range(len(products)), key=lambda index: (-products[index].priority, products[index].key))
        for index in ranking:
            item = products[index]
            usable = [(quantity, score) for quantity, score in choices[index]
                      if quantity <= remaining_space and quantity*item.unit_cost_cents <= remaining_budget]
            if not usable:
                best, value = None, None
                break
            quantity, benefit = max(usable, key=lambda pair: pair[0])
            best[item.key] = quantity
            value += benefit
            remaining_space -= quantity
            remaining_budget -= quantity*item.unit_cost_cents
        status = "Heuristic feasible" if best is not None else "Heuristic found no feasible solution"
    feasible = best is not None
    if feasible and not validate_orders(products, positions, requests, best, budget, storage):
        return report("Independent validation failed", {}, None, nodes, budget, storage, products, requests, positions, False)
    return report(status, best or {}, value, nodes, budget, storage, products, requests, positions, feasible)


def report(status, orders, value, nodes, budget, storage, products, requests, positions, feasible):
    spend = sum(orders.get(item.key, 0) * item.unit_cost_cents for item in products)
    units = sum(orders.values())
    binding = []
    if feasible:
        if spend == budget:
            binding.append("budget")
        if units == storage:
            binding.append("storage")
        for item in products:
            ordered = orders.get(item.key, 0)
            if ordered and ordered == item.supply_units:
                binding.append(f"supply:{item.sku}:{item.store}")
            if positions[item.key] + ordered == item.store_limit:
                binding.append(f"store_limit:{item.sku}:{item.store}")
    return {
        "status": status, "feasible": feasible, "objective_cents": value, "nodes": nodes,
        "budget_cents": budget, "purchase_cents": spend, "budget_utilization": spend/budget if budget > 0 else None,
        "storage_units_available": storage, "storage_units_used": units,
        "unallocated_units": sum(max(0, request["requested_units"]-orders.get(key, 0)) for key, request in requests.items()),
        "binding_constraints": "; ".join(binding), "orders": orders,
    }
