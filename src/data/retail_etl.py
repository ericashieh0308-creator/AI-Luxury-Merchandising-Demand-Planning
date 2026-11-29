"""Stream fashion source rows into the canonical model and reconcile exact totals."""

from collections import Counter
from datetime import date, timedelta
import json

from src.data.master import member, retailer_dimensions
from src.data.retail import INVENTORY, SALES, mapped_rows, normalize_inventory, normalize_sales, signature

COMMON_KEYS = ("sku", "store", "supplier", "channel")
SALE_TOTALS = ("raw_quantity", "raw_sales", "raw_cogs", "transaction_count")
STOCK_TOTALS = ("quantity", "selling_value", "cost")


def calendar(connection, day: str):
    value = date.fromisoformat(day)
    year, week, weekday = value.isocalendar()
    connection.execute("INSERT OR IGNORE INTO calendar VALUES (?, ?, ?, ?, ?)", (
        day, (value - timedelta(days=weekday - 1)).isoformat(), year, week, weekday,
    ))


def ingest(connection, handle, file_id, role, config, quality):
    sales = role == "sales"
    expected = SALES if sales else INVENTORY
    normalize = normalize_sales if sales else normalize_inventory
    table = "retail_sale" if sales else "stock_interval"
    totals_fields = SALE_TOTALS if sales else STOCK_TOTALS
    source_count, loaded = 0, 0
    source_totals = Counter()
    required_keys = (*COMMON_KEYS, "sales_type" if sales else "status")
    classifications = {
        value.casefold(): name for name in ("full_price", "promotion", "markdown", "clearance")
        for value in config[name]
    }
    batch = []
    insert = None
    for line, original in mapped_rows(handle, expected, config[f"{role}_mapping"]):
        source_count += 1
        issue = quality.at(file_id, line)
        if original is None:
            issue("malformed_csv_record", "HIGH", True)
            continue
        row = {name: value.strip() for name, value in original.items()}
        quality.missing.update((file_id, name) for name, value in row.items() if not value)
        if any(not row[field] for field in required_keys):
            issue("missing_business_key", "HIGH", True)
            continue
        try:
            fact = normalize(row, config)
        except ValueError as error:
            issue(str(error), "HIGH", True)
            continue
        source_totals.update({field: fact[field] for field in totals_fields})
        retailer_dimensions(connection, row, issue)
        fields = {
            "file_id": file_id, "line": line, **{key: row[key] for key in COMMON_KEYS},
            **fact, "currency": config["currency"], "signature": signature(original),
            "source_fields": json.dumps(original, ensure_ascii=False),
        }
        if sales:
            calendar(connection, fact["day"])
            fields.update(sales_type=row["sales_type"], return_reason=row["return_reason"] or None)
            classification = classifications.get(row["sales_type"].casefold(), "unknown")
            member(connection, "sales_type", row["sales_type"], {"classification": classification}, issue)
            if classification == "unknown":
                issue("unmapped_sales_type", "MEDIUM")
            if fields.pop("sign_conflict", False):
                issue("return_sign_conflict", "HIGH")
            if fact["raw_sales"] == 0 and fact["raw_quantity"] != 0:
                issue("zero_sales_value_with_units", "LOW")
            if fact["sales"] is not None and abs(fact["cogs"]) > abs(fact["sales"]):
                issue("cogs_exceeds_sales_magnitude", "MEDIUM")
        else:
            fields["status"] = row["status"]
            member(connection, "stock_status", row["status"], {}, issue)
            if fact["quantity"] < 0:
                issue("negative_inventory", "HIGH")
            if fact["quantity"] == 0:
                issue("zero_inventory_record", "LOW")
            if fact["cost"] != fact["quantity"] * fact["unit_cost"] or fact["unit_cost"] < 0:
                issue("inventory_cost_discrepancy", "HIGH")
            if fact["selling_value"] != fact["quantity"] * fact["unit_price"] or fact["unit_price"] < 0:
                issue("inventory_selling_value_discrepancy", "MEDIUM")
        if insert is None:
            insert = f"INSERT INTO {table} ({', '.join(fields)}) VALUES ({', '.join(':' + key for key in fields)})"
        batch.append(fields)
        if len(batch) >= 4096:
            connection.executemany(insert, batch)
            batch.clear()
        loaded += 1
    if batch:
        connection.executemany(insert, batch)

    columns = ", ".join(f"COALESCE(SUM({name}), 0)" for name in totals_fields)
    count, *totals = connection.execute(
        f"SELECT COUNT(*), {columns} FROM {table} WHERE file_id = ?", (file_id,)
    ).fetchone()
    duplicates, = connection.execute(f"""
        SELECT COALESCE(SUM(n - 1), 0) FROM (
            SELECT COUNT(*) AS n FROM {table} WHERE file_id = ?
            GROUP BY signature HAVING n > 1
        )""", (file_id,)).fetchone()
    quality.summarize(f"duplicate_{role}_candidates", "HIGH", duplicates)
    quality.summarize(f"empty_{role}_input", "HIGH", int(count == 0))
    rejected, = connection.execute(
        "SELECT COUNT(*) FROM ingestion_exception WHERE file_id = ? AND rejected = 1", (file_id,)
    ).fetchone()
    expected_totals = {name: source_totals[name] for name in totals_fields}
    database_totals = dict(zip(totals_fields, totals, strict=True))
    return {
        "source_records": source_count, "loaded_records": count, "rejected_records": rejected,
        "duplicate_candidates": duplicates, "normalized_source_totals": expected_totals,
        "database_totals": database_totals,
        "balanced": count == loaded and rejected + count == source_count and database_totals == expected_totals,
        "complete": count > 0 and rejected == 0 and duplicates == 0,
    }
