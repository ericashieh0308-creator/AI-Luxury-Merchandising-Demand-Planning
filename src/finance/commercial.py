"""Commercial performance at a consistent period, currency and valuation basis."""

from datetime import date
from fractions import Fraction

from src.data.retail import MONEY_SCALE
from src.inventory.intervals import as_of, summarize

CLASSES = ("full_price", "promotion", "markdown", "clearance", "unknown")
GRAINS = {
    "total": "''", "sku": "s.sku", "store": "s.store", "supplier": "s.supplier",
}


def ratio(numerator, denominator):
    return float(numerator / denominator) if numerator is not None and denominator else None


def commercial(connection, start, end, trusted_sales):
    results = {}
    for grain, key in GRAINS.items():
        rows = connection.execute(f"""
            SELECT {key}, s.currency, COUNT(*), SUM(transaction_count), COUNT(s.sales),
                   SUM(CASE WHEN is_return = 0 THEN s.sales ELSE 0 END), SUM(s.sales),
                   SUM(CASE WHEN is_return = 0 THEN quantity ELSE 0 END), SUM(quantity),
                   -SUM(CASE WHEN is_return = 1 THEN quantity ELSE 0 END), SUM(cogs),
                   {', '.join("SUM(CASE WHEN is_return = 0 AND t.classification = '" + name
                             + "' THEN s.sales ELSE 0 END)" for name in CLASSES)}
            FROM retail_sale s JOIN sales_type t ON t.code = s.sales_type
            WHERE s.day >= ? AND s.day < ? GROUP BY 1, 2 ORDER BY 1, 2
        """, (start, end))
        results[grain] = []
        for code, currency, records, transactions, count, gross, net, units, net_units, returned, cogs, *shares in rows:
            signs_verified = count == records and trusted_sales
            money = signs_verified and currency != "UNKNOWN"
            gp = net - cogs if money else None
            results[grain].append({
                "key": code, "currency": currency, "records": records, "reported_transactions": transactions,
                "gross_sales": gross if money else None, "net_sales": net if money else None,
                "gross_units": units if signs_verified else None, "net_units": net_units if signs_verified else None,
                "returned_units": returned if signs_verified else None, "cogs": cogs if money else None,
                "gross_profit": gp, "gross_margin_pct": ratio(gp, net) if money and net > 0 else None,
                "average_selling_price": ratio(gross, units) / MONEY_SCALE if money and units > 0 else None,
                "return_rate": ratio(returned, units) if signs_verified else None,
                **{f"{kind}_sales_share": ratio(value, gross) if money else None
                   for kind, value in zip(CLASSES, shares, strict=True)},
            })
    return results


def inventory_metrics(connection, start, end, cutoff, config, totals, trusted_inventory):
    statuses = config["stock_statuses"]
    summary = summarize(connection, statuses, start, end)
    # Include sales-only keys and stock-only keys when checking the reporting universe.
    keys = list(connection.execute("""
        SELECT sku,store FROM stock_interval WHERE start_day < ? AND source_end >= ?
        UNION SELECT sku,store FROM retail_sale WHERE day >= ? AND day < ?
        ORDER BY 1,2
    """, (end, start, start, end)))
    average = Fraction()
    end_value = 0
    average_ok = point_ok = bool(keys) and trusted_inventory and config["stock_cost_verified"]
    coverage = {}
    for sku, store in keys:
        record = summary.get((sku, store), {})
        days = record.get("days", {})
        state, _, cost = as_of(connection, sku, store, cutoff, statuses)
        for label, count in days.items():
            if count:
                coverage[label] = coverage.get(label, 0) + count
        if not days:
            coverage["missing"] = coverage.get("missing", 0) + (
                date.fromisoformat(end) - date.fromisoformat(start)
            ).days
        if record.get("average") is None:
            average_ok = False
        else:
            average += record["average"]
        if state not in {"zero", "in_stock"} or cost is None:
            point_ok = False
        else:
            end_value += cost
    total = totals[0] if totals else {}
    return {
        "inventory_value": end_value if point_ok else None,
        "time_weighted_average_inventory": float(average) if average_ok else None,
        "inventory_turnover": ratio(total.get("cogs"), average) if average_ok else None,
        "gmroi": ratio(total.get("gross_profit"), average) if average_ok else None,
        "sku_store_count": len(keys), "sku_store_days": coverage,
    }


def reconcile_analytics(connection, groups, start, end):
    database_records, database_transactions, net, units, cogs, gross, gross_units, returned = connection.execute("""
        SELECT COUNT(*), COALESCE(SUM(transaction_count),0), SUM(sales), SUM(quantity), SUM(cogs),
               SUM(CASE WHEN is_return=0 THEN sales ELSE 0 END),
               SUM(CASE WHEN is_return=0 THEN quantity ELSE 0 END),
               -SUM(CASE WHEN is_return=1 THEN quantity ELSE 0 END)
        FROM retail_sale WHERE day >= ? AND day < ?
    """, (start, end)).fetchone()
    expected = {
        "gross_sales": gross, "gross_units": gross_units, "returned_units": returned,
        "net_sales": net, "net_units": units, "cogs": cogs,
        "gross_profit": net - cogs if net is not None and cogs is not None else None,
    }
    result = {}
    for grain, rows in groups.items():
        observed = {
            "records": sum(row["records"] for row in rows),
            "transactions": sum(row["reported_transactions"] for row in rows),
        }
        financial = {
            name: sum(row[name] for row in rows) if rows and all(row[name] is not None for row in rows) else None
            for name in expected
        }
        verified = {name: value == expected[name] if value is not None else None
                    for name, value in financial.items()}
        result[grain] = {
            **observed, "normalized_checks": verified,
            "balanced": observed == {"records": database_records, "transactions": database_transactions}
                        and all(value is not False for value in verified.values()),
        }
    return result
