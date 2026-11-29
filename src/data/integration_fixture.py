"""Create independent fictional inputs for the five Phase 2.2 domains."""

import csv
from datetime import date, timedelta

from src.data.phase2_fixture import make_fixture


def fixture(root, config, phase2):
    make_fixture(root, phase2)
    config["retail"].update(
        currency="USD", unit="each", grain_verified=True, panel_coverage_verified=True,
        return_policy="nonnegative", historical_inventory_verified=True, commercial_semantics_verified=True,
    )
    first = date(2023, 1, 2)
    fields = config["retail"]["columns"]
    with (root / "sales_txn.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fields.values()), lineterminator="\n")
        writer.writeheader()
        for index in range(140 * 7):
            for sku, category, quantity in (
                ("DEMO-001", "Fictional Accessories", index % 14 == 0),
                ("EXT-002", "Fictional Basics", 2),
            ):
                units = int(quantity)
                row = {
                    "day": (first + timedelta(days=index)).isoformat(), "sku": sku, "store": "DEMO-STORE",
                    "units": units, "category": category, "currency": "USD", "unit": "each",
                    "revenue": units * 50, "cogs": units * 20, "inventory": 10, "latest_inventory": 21,
                    "last_sale": "2025-11-01", "active": "yes", "discount_rate": 0,
                }
                writer.writerow({fields[key]: value for key, value in row.items()})
    (root / "sephora_catalog_2026_11.csv").write_text(
        "sku,brand,category,country,currency,price,promotion,attributes\n"
        "DEMO-001,Fictional Beauty,Skincare,US,USD,45.00,no,Demo travel size\n",
        encoding="utf-8",
    )
