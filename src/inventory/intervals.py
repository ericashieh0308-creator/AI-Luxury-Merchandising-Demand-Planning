"""Half-open stock intervals with exact coverage and no implicit zero fill."""

from collections import defaultdict
from datetime import date, timedelta
from fractions import Fraction
from heapq import heappop, heappush
from itertools import groupby


def stock_records(connection, statuses, cutoff):
    if not statuses:
        return iter(())
    placeholders = ",".join("?" for _ in statuses)
    return connection.execute(f"""
        SELECT sku, store, start_day, end_exclusive, quantity, cost, unit_cost, currency
        FROM stock_interval WHERE end_exclusive IS NOT NULL AND start_day <= ?
          AND status IN ({placeholders})
        ORDER BY sku, store, start_day, end_exclusive
    """, (cutoff, *statuses))


def classify(active):
    if len(active) != 1:
        return ("overlap" if active else "missing"), None, None
    quantity, cost, unit_cost, currency = next(iter(active.values()))
    if quantity < 0:
        return "negative", None, None
    if cost != quantity * unit_cost or unit_cost < 0 or currency == "UNKNOWN":
        cost = None
    return ("zero" if quantity == 0 else "in_stock"), quantity, cost


def as_of(connection, sku, store, day, statuses):
    if not statuses:
        return classify({})
    placeholders = ",".join("?" for _ in statuses)
    records = connection.execute(f"""
        SELECT quantity,cost,unit_cost,currency FROM stock_interval
        WHERE sku = ? AND store = ? AND start_day <= ? AND end_exclusive > ?
          AND status IN ({placeholders}) LIMIT 2
    """, (sku, store, day, day, *statuses))
    return classify(dict(enumerate(records)))


def summarize(connection, statuses, start, end):
    """Integrate interval intersections with an exclusive analysis end."""
    duration = (date.fromisoformat(end) - date.fromisoformat(start)).days
    if duration <= 0:
        raise ValueError("Invalid inventory reporting window")
    result = {}
    for key, rows in groupby(stock_records(connection, statuses, end), key=lambda row: row[:2]):
        boundaries = defaultdict(list)
        for index, (_, _, first, last, *values) in enumerate(rows):
            first, last = max(first, start), min(last, end)
            if first < last:
                boundaries[first].append((index, values))
                boundaries[last].append((index, None))
        active = {}
        previous = start
        days = defaultdict(int)
        cost_days = priced_days = 0
        for boundary in sorted(boundaries.keys() | {end}):
            length = (date.fromisoformat(boundary) - date.fromisoformat(previous)).days
            state, _, cost = classify(active)
            days[state] += length
            if cost is not None:
                cost_days += cost * length
                priced_days += length
            for index, values in boundaries[boundary]:
                if values is None:
                    del active[index]
                else:
                    active[index] = values
            previous = boundary
        result[key] = {
            "days": dict(days), "priced_days": priced_days, "cost_days": cost_days,
            "average": Fraction(cost_days, duration) if priced_days == duration else None,
        }
    return result


def overlap_candidates(connection):
    """Count newly starting records that overlap an earlier interval at SKU/store grain."""
    count = 0
    for _, rows in groupby(connection.execute("""
        SELECT sku,store,start_day,end_exclusive FROM stock_interval
        WHERE end_exclusive IS NOT NULL ORDER BY sku,store,start_day,end_exclusive
    """), key=lambda row: row[:2]):
        ends = []
        for _, _, first, last in rows:
            while ends and ends[0] <= first:
                heappop(ends)
            count += bool(ends)
            heappush(ends, last)
    return count


def day_after(day: str) -> str:
    return (date.fromisoformat(day) + timedelta(days=1)).isoformat()
