"""Build an in-memory SQLite model from validated synthetic rows."""

from datetime import timedelta
import sqlite3

from src.data.config import ROOT


def build_demo(connection: sqlite3.Connection, rows: list[dict], products: dict, settings: dict):
    connection.executescript((ROOT / "sql" / "schema.sql").read_text(encoding="utf-8"))
    with connection:
        first = settings["start_date"]
        dates = []
        for offset in range(settings["weeks"] * 7):
            day = first + timedelta(days=offset)
            iso = day.isocalendar()
            dates.append((day.isoformat(), iso.year, iso.week))
        connection.executemany("INSERT INTO dim_date VALUES (?, ?, ?)", dates)
        connection.executemany("INSERT INTO dim_brand VALUES (?)", sorted({(p["brand"],) for p in products.values()}))
        connection.executemany(
            "INSERT INTO dim_category VALUES (?)", sorted({(p["category"],) for p in products.values()})
        )
        connection.execute("INSERT INTO dim_source VALUES (?)", ("public_demo",))
        connection.execute("INSERT INTO dim_scenario VALUES (?)", (settings["scenario"],))
        connection.executemany("INSERT INTO dim_product VALUES (?, ?, ?)", [
            (sku, product["brand"], product["category"]) for sku, product in products.items()
        ])
        connection.executemany(
            """INSERT INTO fact_sales (
                source_id, event_id, date_key, timestamp_utc, product_id, scenario_id,
                currency, price_minor, quantity, event_type, target_kind, provenance
            ) VALUES (
                :source_id, :event_id, substr(:timestamp, 1, 10), :timestamp, :product_id, :scenario_id,
                :currency, :price_minor, :quantity, :event_type, :target_kind, :provenance
            )""",
            rows,
        )
