"""Observation-only panels and conservative rolling-window eligibility."""

from collections import defaultdict
from datetime import date, timedelta
import json

from src.inventory.intervals import as_of
from src.validation.quality import leakage_issues

GRAINS = {
    "sku": ("sku",), "sku_store": ("sku", "store"), "segment": ("segment",),
    "category": ("category",), "division": ("division",), "store": ("store",),
    "channel": ("channel",),
}


def series_readiness(weeks, config, cutoff):
    """Only fully observed consecutive weeks enter chronological evaluation."""
    weeks = sorted({date.fromisoformat(week) for week in weeks
                    if date.fromisoformat(week) + timedelta(days=6) <= cutoff})
    runs = []
    for week in weeks:
        if runs and week == runs[-1][-1] + timedelta(weeks=1):
            runs[-1].append(week)
        else:
            runs.append([week])
    longest = max(map(len, runs), default=0)
    terminal = len(runs[-1]) if runs and runs[-1][-1] + timedelta(days=13) > cutoff else 0
    training = config["min_training_weeks"]
    diagnostics = {}
    for horizon in config["horizons"]:
        # Reserve a terminal independent holdout before counting development origins.
        origins = max(0, terminal - training - 2 * horizon + 1)
        diagnostics[str(horizon)] = {
            "development_origins": origins,
            "eligible": origins >= config["min_validation_origins"],
        }
    dates = [(run[0], run[-1]) for run in runs]
    gap_weeks = ((weeks[-1] - weeks[0]).days // 7 + 1 - len(weeks)) if weeks else 0
    return {
        "complete_observed_weeks": len(weeks), "longest_run_weeks": longest,
        "terminal_run_weeks": terminal, "internal_gap_weeks": gap_weeks,
        "at_least_one_year_contiguous": bool(longest >= 53),
        "coverage_runs": [[a.isoformat(), b.isoformat()] for a, b in dates],
        "horizons": diagnostics,
    }


def historical_rows_as_of(rows, origin):
    """Select only observations whose separately verified availability is known.

    Raw exported panels lack an available_date and intentionally fail this gate.
    Training code must never infer publication time from the effective day.
    """
    candidates = [{
        "effective_date": date.fromisoformat(row["max_observation_date"]),
        "available_date": row.get("available_date"),
    } for row in rows]
    excluded = set(leakage_issues(origin, candidates))
    return [row for index, row in enumerate(rows, start=1) if index not in excluded]


def write_fashion_panels(connection, destination, cutoff, statuses, config, trusted_sales, provenance):
    readiness = []
    hierarchy_conflict = connection.execute("""
        SELECT 1 FROM ingestion_exception WHERE code IN (
          'master_conflict_retailer_product_division', 'master_conflict_retailer_product_category',
          'master_conflict_retailer_product_segment'
        ) LIMIT 1
    """).fetchone() is not None
    for period, period_expr in (("daily", "s.day"), ("weekly", "d.week_start")):
        for level, keys in GRAINS.items():
            key_expr = ", ".join("p." + key if key in {"segment", "category", "division"} else "s." + key
                                 for key in keys)
            records = connection.execute(f"""
                SELECT {key_expr}, {period_expr}, MAX(s.day), COUNT(*), COUNT(s.quantity),
                       COUNT(DISTINCT s.day), SUM(s.quantity),
                       SUM(CASE WHEN s.is_return = 0 THEN s.quantity ELSE 0 END),
                       -SUM(CASE WHEN s.is_return = 1 THEN s.quantity ELSE 0 END),
                       SUM(CASE WHEN s.is_return = 0 THEN s.sales ELSE 0 END),
                       COUNT(DISTINCT t.classification), MIN(t.classification), MIN(s.currency)
                FROM retail_sale s JOIN calendar d ON d.day=s.day
                JOIN retailer_product p ON p.sku=s.sku JOIN sales_type t ON t.code=s.sales_type
                WHERE s.day <= ? GROUP BY {key_expr}, {period_expr}
                ORDER BY {key_expr}, {period_expr}
            """, (cutoff.isoformat(),))
            weeks = defaultdict(list)
            with (destination / f"fashion-{period}-{level}.jsonl").open("w", encoding="utf-8") as file:
                for record in records:
                    key = tuple(record[:len(keys)])
                    first, last, count, valid, observed_days, units, gross, returned, sales, types, kind, currency = record[len(keys):]
                    day = date.fromisoformat(first)
                    complete = observed_days == (7 if period == "weekly" else 1)
                    hierarchy_ok = not (hierarchy_conflict and level in {"division", "category", "segment"})
                    usable = trusted_sales and count == valid and all(key) and hierarchy_ok
                    coverage = "observed_records" if complete else "partial_observations"
                    if complete and usable and gross == 0 and returned == 0:
                        coverage = "recorded_zero_units"
                    if period == "weekly":
                        weeks[key]
                        if complete and usable:
                            weeks[key].append(first)
                    # Endpoint snapshots are same-period observations. Never expose them as features.
                    stock = as_of(connection, *key, last, statuses)[0] if level == "sku_store" else "unknown"
                    if stock == "missing":
                        stock = "unknown"
                    payload = {
                        **dict(zip(keys, key, strict=True)), "period_start": first,
                        "max_observation_date": last, "iso_year": day.isocalendar().year,
                        "iso_week": day.isocalendar().week, "weekday": day.isoweekday(),
                        "sales_state": coverage, "observed_days": observed_days,
                        "net_units": units if usable else None,
                        "gross_units": gross if usable else None, "returned_units": returned if usable else None,
                        "average_selling_price_scaled": sales / gross if usable and currency != "UNKNOWN" and gross > 0 else None,
                        "sales_type": kind if types == 1 else "mixed", "currency": currency,
                        "inventory_state": stock, "inventory_observation_date": last if stock != "unknown" else None,
                        "demand_state": "unobserved", "provenance": "DERIVED",
                        "input_provenance": provenance, "point_in_time_features_certified": False,
                    }
                    file.write(json.dumps(payload, ensure_ascii=False) + "\n")
            if period == "weekly":
                for key, values in weeks.items():
                    readiness.append({"level": level, "key": key, **series_readiness(values, config, cutoff)})
    return readiness


def write_beauty_panels(connection, destination, cutoff, config, trusted_events, provenance):
    readiness = []
    for period, period_expr in (("daily", "b.day"), ("weekly", "d.week_start")):
        rows = connection.execute(f"""
            SELECT b.sku,{period_expr},MAX(b.day),COUNT(DISTINCT b.day),
                   SUM(b.event_type='purchase'),AVG(CASE WHEN b.event_type='purchase' THEN b.price END)
            FROM beauty_event b JOIN calendar d ON d.day=b.day
            WHERE b.day <= ? AND b.sku IS NOT NULL GROUP BY 1,2 ORDER BY 1,2
        """, (cutoff.isoformat(),))
        weeks = defaultdict(list)
        with (destination / f"beauty-{period}-sku.jsonl").open("w", encoding="utf-8") as handle:
            for sku, day, last, days, purchases, price in rows:
                complete = days == (7 if period == "weekly" else 1)
                iso = date.fromisoformat(day).isocalendar()
                handle.write(json.dumps({
                    "sku": sku, "period_start": day, "max_observation_date": last, "iso_year": iso.year,
                    "iso_week": iso.week, "weekday": iso.weekday, "purchase_event_rows": purchases,
                    "purchase_price_scaled": price, "currency": "UNKNOWN",
                    "inventory_state": "unknown", "demand_state": "unobserved",
                    "sales_state": "observed_activity" if complete else "partial_observations",
                    "provenance": "DERIVED", "input_provenance": provenance, "point_in_time_features_certified": False,
                }, ensure_ascii=False) + "\n")
                if period == "weekly":
                    weeks[sku]
                    if complete and trusted_events:
                        weeks[sku].append(day)
        for sku, values in weeks.items():
            readiness.append({"level": "sku", "key": sku, **series_readiness(values, config, cutoff)})
    return readiness
