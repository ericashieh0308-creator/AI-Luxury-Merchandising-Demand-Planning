"""Validate normalized transactions without mutating or imputing the input."""

from collections import Counter
from datetime import date, datetime, timedelta


REQUIRED = {
    "event_id", "timestamp", "product_id", "category", "currency", "price_minor",
    "quantity", "event_type", "target_kind", "provenance", "source_id", "scenario_id",
}
SEMANTICS = {
    ("purchase", "units"), ("return", "units"), ("purchase", "purchase_events"),
}


def validate(rows: list[dict], products: dict, settings: dict, sources: set[str]) -> dict:
    issues = []
    seen = set()
    dates = []

    def record(code: str, row: int | None = None, severity: str = "error", **detail):
        issues.append({"code": code, "row": row, "severity": severity, **detail})

    for index, row in enumerate(rows, start=1):
        missing = sorted(REQUIRED - row.keys())
        if missing:
            record("required_columns", index, columns=missing)
            continue
        nullable = {"scenario_id"}
        empty = sorted(key for key in REQUIRED - nullable if row[key] is None or row[key] == "")
        if empty:
            record("missing_values", index, columns=empty)
            continue
        text_fields = REQUIRED - {"quantity", "price_minor", "scenario_id"}
        if any(not isinstance(row[key], str) or row[key] != row[key].strip() for key in text_fields):
            record("data_type", index)
            continue
        if row["scenario_id"] is not None and (
            not isinstance(row["scenario_id"], str)
            or not row["scenario_id"] or row["scenario_id"] != row["scenario_id"].strip()
        ):
            record("scenario_consistency", index)
            continue
        identity = (row["source_id"], row["event_id"])
        if identity in seen:
            record("duplicate_records", index)
        seen.add(identity)
        try:
            timestamp = datetime.fromisoformat(row["timestamp"])
            if timestamp.utcoffset() != timedelta(0) or "T" not in row["timestamp"]:
                raise ValueError("Expected normalized UTC timestamp")
            dates.append(timestamp.date())
            if not settings["coverage_start"] <= timestamp.date() <= settings["coverage_end"]:
                record("date_coverage", index)
        except ValueError:
            record("invalid_timestamp", index)
        product = products.get(row["product_id"])
        if product is None:
            record("product_identifier", index)
        elif product["category"] != row["category"]:
            record("category_consistency", index)
        simulated = row["provenance"] == "SIMULATED"
        if (
            row["source_id"] not in sources
            or row["provenance"] not in {"OBSERVED", "DERIVED", "SIMULATED"}
            or simulated != (row["scenario_id"] is not None)
            or simulated != (row["source_id"] == "public_demo")
        ):
            record("referential_integrity", index)
        if row["currency"] != settings["currency"]:
            record("currency_consistency", index)
        price, quantity = row["price_minor"], row["quantity"]
        if type(price) is not int or type(quantity) is not int:
            record("data_type", index)
            continue
        if price < 0:
            record("negative_price", index)
        if quantity < 1 or (row["target_kind"] == "purchase_events" and quantity != 1):
            record("invalid_quantity", index)
        if (row["event_type"], row["target_kind"]) not in SEMANTICS:
            record("event_semantics", index)
        if price > settings["price_outlier_minor"] or quantity > settings["quantity_outlier_threshold"]:
            record("outlier", index, "warning")

    first = settings["coverage_start"]
    last = settings["coverage_end"]
    expected = {first + timedelta(days=offset) for offset in range((last - first).days + 1)}
    expected_weeks = {(day.isocalendar().year, day.isocalendar().week) for day in expected}
    actual_weeks = {(day.isocalendar().year, day.isocalendar().week) for day in dates}
    missing_weeks = sorted(expected_weeks - actual_weeks)
    if missing_weeks:
        record("missing_periods", severity="warning", iso_weeks=missing_weeks)
    if not rows:
        record("empty_input")
    return {
        "rows": len(rows), "passed": not any(issue["severity"] == "error" for issue in issues),
        "actual_start": min(dates).isoformat() if dates else None,
        "actual_end": max(dates).isoformat() if dates else None,
        "target_counts": dict(Counter(
            row["target_kind"] for row in rows if isinstance(row.get("target_kind"), str)
        )),
        "issues": issues,
    }


def leakage_issues(origin: date, observations: list[dict]) -> list[int]:
    """Return row numbers with unknown availability or post-origin information.

    Future-dated, preannounced covariates can pass. Measurements cannot.
    """
    violations = []
    for index, item in enumerate(observations, start=1):
        available = item.get("available_date")
        effective = item.get("effective_date")
        if (type(available) is not date or type(effective) is not date or available > origin
                or (effective > origin and item.get("known_in_advance") is not True)):
            violations.append(index)
    return violations
