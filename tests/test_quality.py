from datetime import date

import pytest

from src.data.synthetic import PRODUCTS
from src.validation.quality import leakage_issues, validate


@pytest.mark.parametrize(("change", "code"), [
    ({"quantity": None}, "missing_values"),
    ({"quantity": True}, "data_type"),
    ({"quantity": 0}, "invalid_quantity"),
    ({"timestamp": "2024-02-30T12:00:00+00:00"}, "invalid_timestamp"),
    ({"timestamp": "2026-01-01T12:00:00+00:00"}, "date_coverage"),
    ({"price_minor": -1}, "negative_price"),
    ({"price_minor": 100_000}, "outlier"),
    ({"currency": "EUR"}, "currency_consistency"),
    ({"product_id": "UNKNOWN"}, "product_identifier"),
    ({"category": "Unknown"}, "category_consistency"),
    ({"source_id": "unknown"}, "referential_integrity"),
    ({"scenario_id": None}, "referential_integrity"),
    ({"event_type": "cart"}, "event_semantics"),
    ({"target_kind": "purchase_events", "quantity": 2}, "invalid_quantity"),
])
def test_bad_rows_and_non_destructive_outliers(demo, change, code):
    rows, config, sources = demo
    rows[0].update(change)
    report = validate(rows, PRODUCTS, config["validation"], sources)
    assert any(issue["code"] == code for issue in report["issues"])
    assert report["passed"] == (code == "outlier")
    assert all(rows[0][key] == value for key, value in change.items())


def test_missing_duplicate_and_calendar(demo):
    rows, config, sources = demo
    rows = [dict(rows[-1]), dict(rows[-1]), {}]
    report = validate(rows, PRODUCTS, config["validation"], sources)
    assert {issue["code"] for issue in report["issues"]} == {
        "duplicate_records", "required_columns", "missing_periods"
    }


def test_leakage():
    origin = date(2025, 2, 1)
    future = date(2025, 2, 8)
    assert leakage_issues(origin, [
        {"available_date": origin, "effective_date": origin},
        {"available_date": origin, "effective_date": future, "known_in_advance": True},
        {"available_date": origin, "effective_date": future},
        {"available_date": future, "effective_date": origin},
        {},
    ]) == [3, 4, 5]
