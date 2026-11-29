"""Value and variability segmentation without joining independent sources."""

from collections import defaultdict
from statistics import fmean, pstdev

from src.inventory.planning import ratio


def segment(products, flows, expected):
    grouped = defaultdict(list)
    categories = defaultdict(int)
    for row in flows:
        grouped[row["sku"], row["store"]].append(row)
        categories[row["category"]] += row["sold_units"] * row["price_cents"]
    revenue = {key: sum(row["sold_units"] * row["price_cents"] for row in rows) for key, rows in grouped.items()}
    total = sum(revenue.values())
    running = 0
    items = {item.key: item for item in products}
    result = []
    for key in sorted(revenue, key=lambda key: (-revenue[key], key)):
        item = items[key]
        rows = grouped[key]
        values = expected[key]
        variability = ratio(pstdev(values), fmean(values)) if len(values) >= 4 else None
        abc = ("A" if running/total < 0.80 else "B" if running/total < 0.95 else "C") if total else None
        if revenue[key] <= 0:
            abc = None
        xyz = ("X" if variability <= 0.50 else "Y" if variability <= 1 else "Z") if variability is not None else None
        running += revenue[key]
        final = rows[-1]
        recent = sum(row["sold_units"] for row in rows[-4:])
        aged = item.age_weeks >= 12 and final["ending_units"] > 0
        dead = aged and recent == 0
        slow = aged and recent <= 2
        lifecycle = "New launch scenario" if item.age_weeks == 0 else "Aged exposure" if aged else "Established assumption"
        result.append({
            "sku": key[0], "store": key[1], "category": item.category, "abc": abc, "xyz": xyz,
            "segment": abc + xyz if abc and xyz else None, "expected_sales_cv": variability,
            "simulated_revenue_cents": revenue[key], "category_contribution": ratio(categories[item.category], total),
            "assortment_concentration_hhi": sum((value/total)**2 for value in revenue.values()) if total else None,
            "revenue_per_planned_week_cents": revenue[key] / len(rows),
            "sold_units_per_week": sum(row["sold_units"] for row in rows) / len(rows),
            "sell_through": ratio(sum(row["sold_units"] for row in rows), rows[0]["opening_units"] +
                                 sum(row["receipt_units"] for row in rows)),
            "lifecycle": lifecycle, "inventory_age_weeks_assumed": item.age_weeks,
            "slow_moving_signal": slow, "potential_dead_stock": dead,
            "priority": "High" if dead or abc == "A" else "Medium" if slow else "Routine",
            "recommendation": "Review aged stock and markdown options" if slow else "Monitor weekly commercial performance",
        })
    return result


def observed(db, manifest):
    """Keep raw source-scale diagnostics distinct from gated recognized KPIs."""
    if manifest.get("input_provenance") != "OBSERVED":
        raise ValueError("Observed commercial analysis requires an actual source snapshot.")
    snapshot = manifest["snapshot"]
    common = {"source_snapshot": snapshot, "input_provenance": "OBSERVED", "provenance": "DERIVED",
              "analytical_status": "Private descriptive evidence", "unit": "Source quantity scale"}
    results = []
    for dimension, expression in (
        ("sku_store", "o.sku, o.store"), ("sku", "o.sku, ''"), ("category", "p.category, ''"),
        ("store", "o.store, ''"), ("total", "'All extended retail', ''"),
    ):
        for key, store, count, first, last, zero, positive, negative, amount, stockout, markdown in db.execute(f"""
            SELECT {expression},COUNT(*),MIN(o.day),MAX(o.day),SUM(o.units=0),
                   SUM(o.units>0),SUM(o.units<0),SUM(o.revenue),SUM(o.inventory<0),SUM(o.discount>0)
            FROM extended_observation o JOIN extended_product p USING(sku)
            GROUP BY 1,2 ORDER BY 1,2
        """):
            results.append(common | {
                "domain": "extended_retail", "level": dimension, "entity_key": key, "store_key": store,
                "records": count, "first_day": first, "last_day": last,
                "zero_quantity_records": zero, "positive_quantity_records": positive,
                "negative_quantity_records": negative, "parsed_amount_x10000_source_scale": amount,
                "negative_inventory_records": stockout, "positive_discount_amount_records": markdown,
                "currency": manifest["config"]["retail"]["currency"],
                "limitation": "Raw parsed amounts. Net sales, margin, stockout events and causal promotion effects withheld.",
            })
    for sku, store, day, stock, lifecycle, days_since in db.execute("""
        SELECT sku,store,day,inventory,lifecycle,days_since FROM (
            SELECT sku,store,day,inventory,
                   json_extract(raw_fields,'$.IS_PHASING_OUT') lifecycle,
                   json_extract(raw_fields,'$.DAYS_SINCE_SALE') days_since,
                   COUNT(*) OVER (PARTITION BY sku,store,day) same_day,
                   ROW_NUMBER() OVER (PARTITION BY sku,store ORDER BY day DESC,source_record) position
            FROM extended_observation
        ) WHERE position=1 AND same_day=1 ORDER BY sku,store
    """):
        results.append(common | {
            "domain": "extended_retail", "level": "latest_recorded_stock", "entity_key": sku, "store_key": store,
            "last_day": day, "recorded_inventory_quantity": stock,
            "recorded_phasing_out_token": lifecycle, "recorded_days_since_sale_source_text": days_since,
            "limitation": "Last unique recorded stock field; as-of semantics, historical availability and ATP unverified.",
        })
    for value, count in db.execute("""
        SELECT j.value,COUNT(*) FROM extended_observation o JOIN json_each(o.raw_fields) j
        WHERE j.key='IS_RETURN' GROUP BY j.value ORDER BY j.value
    """):
        results.append(common | {"domain": "extended_retail", "level": "return_indicator", "entity_key": value,
                                 "records": count, "limitation": "Source token; business definition unverified."})
    for level, expression in (("sku", "s.sku"), ("category", "p.category"), ("store", "s.store"),
                              ("sales_type", "t.classification"), ("total", "'All fashion retail'")):
        for key, currency, count, first, last, qty, sales, positive_returns in db.execute(f"""
            SELECT {expression},s.currency,COUNT(*),MIN(day),MAX(day),SUM(raw_quantity),SUM(raw_sales),SUM(is_return)
            FROM retail_sale s JOIN retailer_product p USING(sku)
            JOIN sales_type t ON t.code=s.sales_type GROUP BY 1,2 ORDER BY 1,2
        """):
            results.append(common | {
                "domain": "fashion", "level": level, "entity_key": key, "records": count,
                "first_day": first, "last_day": last, "currency": currency,
                "parsed_quantity_source_scale": qty, "parsed_amount_x10000_source_scale": sales,
                "return_indicator_records": positive_returns,
                "limitation": "Source-scale observations. Return sign, stock timing and commercial definitions require review.",
            })
    return results
