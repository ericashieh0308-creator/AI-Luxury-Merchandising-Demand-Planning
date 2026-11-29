"""Fail closed at the demo export boundary. Internal reports stay local."""

from collections import Counter
from datetime import date

from src.data.config import ROOT, load_config
from src.data.synthetic import generate


def demo_aggregate(rows: list[dict], quality: dict) -> list[dict]:
    source = load_config(ROOT / "config" / "sources.toml")["public_demo"]
    if not source["public_export"] or not rows or not quality["passed"]:
        raise ValueError("Export requires a passing, authorized synthetic demo")
    if rows != generate(load_config()["demo"]):
        raise ValueError("Public export accepts only the configured synthetic demo")
    totals = Counter()
    for row in rows:
        period = date.fromisoformat(row["timestamp"][:10]).isocalendar()
        totals[period.year, period.week, row["category"], row["currency"], row["scenario_id"]] += row["quantity"]
    return [
        {"iso_year": year, "iso_week": week, "category": category, "currency": currency,
         "scenario_id": scenario, "provenance": "SIMULATED", "units": units}
        for (year, week, category, currency, scenario), units in sorted(totals.items())
    ]
