"""Inspect one manually acquired cosmetics CSV without emitting user identifiers."""

from collections import Counter
import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

REQUIRED_COLUMNS = {"event_time", "event_type", "product_id", "price"}


def profile(path: Path) -> dict:
    events, issues = Counter(), Counter()
    months = Counter()
    earliest = latest = None
    row_count = 0
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        missing = REQUIRED_COLUMNS - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f"Missing required source columns: {', '.join(sorted(missing))}")
        for row in reader:
            row_count += 1
            events[row["event_type"] or "(missing)"] += 1
            if row["event_type"] != "purchase":
                continue
            if not (row["product_id"] or "").strip():
                issues["missing_product_id"] += 1
            try:
                stamp = datetime.fromisoformat((row["event_time"] or "").removesuffix(" UTC") + (
                    "+00:00" if (row["event_time"] or "").endswith(" UTC") else ""
                ))
                if stamp.utcoffset() is None:
                    raise ValueError("Unspecified timezone")
                stamp = stamp.astimezone(timezone.utc)
                earliest = stamp if earliest is None else min(stamp, earliest)
                latest = stamp if latest is None else max(stamp, latest)
                months[stamp.strftime("%Y-%m")] += 1
            except ValueError:
                issues["invalid_purchase_timestamp"] += 1
            try:
                price = Decimal(row["price"] or "")
                if not price.is_finite() or price < 0:
                    raise InvalidOperation
            except InvalidOperation:
                issues["invalid_purchase_price"] += 1
    return {
        "source_id": "cosmetics", "target_kind": "purchase_event_rows",
        "rows": row_count, "events": dict(events), "purchase_rows_by_utc_month": dict(sorted(months.items())),
        "earliest_purchase": earliest.isoformat() if earliest else None,
        "latest_purchase": latest.isoformat() if latest else None,
        "issues": dict(issues),
    }
