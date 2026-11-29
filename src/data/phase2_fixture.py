"""Generate schema-compatible fictional extracts for tests and a local demo."""

import csv
from datetime import date, timedelta
import io
from zipfile import ZipFile, ZipInfo

from src.data.beauty_etl import MONTHS
from src.data.pipeline import FASHION_FILES
from src.data.retail import INVENTORY, SALES

START = date(2024, 1, 1)


def encode(columns, rows):
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def make_fixture(root, config):
    config["paths"].update(fashion=str(root), cosmetics=str(root / "beauty.zip"))
    # Fixture contracts are independent of user-configured production header mappings.
    config["fashion"].update(
        currency="USD", return_sign="positive_magnitude", interval_end="inclusive",
        stock_cost_verified=True, stock_statuses=["Sellable"], date_formats=["%Y-%m-%d"],
        analysis_cutoff=START + timedelta(days=139), sales_mapping={}, inventory_mapping={},
        true_return=["yes"], false_return=["no"], full_price=["Full Price"],
        promotion=["Promotion"], markdown=["Markdown"], clearance=["Clearance"],
    )

    def base(sku, category):
        return {
            "sku": sku, "description": f"[{sku}] Synthetic item", "supplier": "DEMO-SUPPLIER",
            "division": "Demo Fashion", "category": category, "subcategory": category,
            "segment": "Demo Core", "store": "DEMO-STORE", "channel": "Demo Retail",
        }

    sales = []
    for offset in range(140):
        sales.append(dict(
            base("DEMO-001", "Accessories"), day=(START + timedelta(days=offset)).isoformat(),
            sales_type=("Full Price", "Promotion", "Markdown", "Clearance")[offset % 4],
            is_return="no", return_reason="", quantity=2, sales="200", cogs="80", transaction_count=1,
        ))
    sales.append(dict(sales[0], is_return="yes", return_reason="Demo return",
                      quantity=1, sales="100", cogs="40"))
    inventory = [
        dict(base("DEMO-001", "Accessories"), start=START.isoformat(), end="9999-12-31",
             status="Sellable", store_type="Demo Shop", quantity=10, cost="400",
             selling_value="1000", unit_price="100", unit_cost="40"),
    ]
    for role, mapping, rows in (("sales", SALES, sales), ("inventory", INVENTORY, inventory)):
        mapped = [{mapping[key]: value for key, value in row.items()} for row in rows]
        (root / FASHION_FILES[role]).write_text(encode(list(mapping.values()), mapped), encoding="utf-8", newline="")
    with ZipFile(root / "beauty.zip", "w") as archive:
        months = ("2019-10", "2019-11", "2019-12", "2020-01", "2020-02")
        for name, month in zip(MONTHS, months, strict=True):
            beauty = dict(event_time=f"{month}-01 11:00:00 UTC", event_type="purchase", price="25.50",
                          product_id="DEMO-001", brand="Demo Beauty", category_code="beauty", category_id="1",
                          user_id="discard-me", user_session="discard-me-too")
            archive.writestr(ZipInfo(f"monthly/{name}"), encode(list(beauty), [beauty]))
