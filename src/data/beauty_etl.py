"""Stream the cosmetics feed into privacy-minimized local SQLite facts."""

import csv
from collections import Counter
from datetime import datetime, timezone

from src.data.master import MasterCache
from src.data.progress import RecordProgress
from src.data.retail import MONEY_SCALE, number, signature
from src.data.retail_etl import calendar

MONTHS = ("2019-Oct.csv", "2019-Nov.csv", "2019-Dec.csv", "2020-Jan.csv", "2020-Feb.csv")
FIELDS = ("event_time", "event_type", "product_id", "brand", "category_code", "category_id", "price")
EVENTS = {"view", "cart", "remove_from_cart", "purchase"}


def ingest(connection, handle, file_id, quality, *, progress=None):
    reader = csv.DictReader(handle)
    headers = reader.fieldnames or []
    if not {"event_time", "event_type", "product_id", "price"} <= set(headers) or len(headers) != len(set(headers)):
        raise ValueError("Cosmetics CSV schema invalid")
    events = Counter()
    source = 0
    batch = []
    days = set()
    master = MasterCache(connection)
    meter = RecordProgress(f"Historical Beauty file {file_id}", None, progress)
    insert = "INSERT INTO beauty_event VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
    for line, original in enumerate(reader, start=2):
        source += 1
        meter.update(source)
        issue = quality.at(file_id, line)
        if None in original or any(value is None for value in original.values()):
            issue("malformed_csv_record", "HIGH", True)
            continue
        row = {field: original.get(field, "").strip() for field in FIELDS}
        quality.missing.update((file_id, field) for field, value in row.items() if not value)
        try:
            timestamp = datetime.fromisoformat(
                row["event_time"].replace(" UTC", "+00:00")
            )
            if timestamp.utcoffset() is None:
                raise ValueError("timezone missing")
            timestamp = timestamp.astimezone(timezone.utc)
        except (ValueError, OverflowError):
            issue("invalid_beauty_timestamp", "HIGH", True)
            continue
        if row["event_type"] not in EVENTS:
            issue("unknown_beauty_event_type", "HIGH", True)
            continue
        sku = row["product_id"] or None
        if sku is None:
            issue("missing_beauty_product_identifier", "MEDIUM")
        else:
            master.member("beauty_product", sku, {
                field: row[field] or None for field in ("brand", "category_code", "category_id")
            }, issue)
        price = None
        if row["price"]:
            try:
                price = number(row["price"], MONEY_SCALE)
                if price < 0:
                    raise ValueError("negative")
            except ValueError:
                price = None
                issue("invalid_beauty_price", "MEDIUM")
        day = timestamp.date().isoformat()
        if day not in days:
            calendar(connection, day)
            days.add(day)
        batch.append((
            file_id, line, timestamp.isoformat(), day, sku, row["event_type"], price, signature(row),
        ))
        if len(batch) >= 4096:
            connection.executemany(insert, batch)
            batch.clear()
        events[row["event_type"]] += 1
    connection.executemany(insert, batch)
    meter.update(source, final=True)
    stored = dict(connection.execute("""
        SELECT event_type, COUNT(*) FROM beauty_event WHERE file_id = ? GROUP BY event_type
    """, (file_id,)))
    rejected, = connection.execute(
        "SELECT COUNT(*) FROM ingestion_exception WHERE file_id = ? AND rejected = 1", (file_id,)
    ).fetchone()
    quality.summarize("empty_beauty_month", "HIGH", int(not stored))
    return {
        "source_records": source, "loaded_records": sum(stored.values()), "rejected_records": rejected,
        "event_counts": dict(events), "balanced": dict(events) == stored and sum(stored.values()) + rejected == source,
        "complete": bool(stored) and rejected == 0,
    }
