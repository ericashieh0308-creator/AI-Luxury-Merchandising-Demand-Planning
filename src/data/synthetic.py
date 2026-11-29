"""Deterministic, fictional transactions with explicit complete demo coverage."""

from datetime import timedelta
from random import Random


PRODUCTS = {
    "DEMO-S01": {"category": "Skincare", "brand": "Demo House", "price_minor": 8200},
    "DEMO-F01": {"category": "Fragrance", "brand": "Demo House", "price_minor": 14200},
    "DEMO-C01": {"category": "Cosmetics", "brand": "Demo Atelier", "price_minor": 4800},
}


def generate(settings: dict) -> list[dict]:
    random = Random(settings["seed"])
    rows = []
    for week in range(settings["weeks"]):
        for index, (sku, product) in enumerate(PRODUCTS.items()):
            # Fragrance has measured zero-event weeks in this generated universe.
            if index == 1 and week % 3 == 0:
                continue
            day = settings["start_date"] + timedelta(weeks=week, days=random.randrange(7))
            rows.append({
                "event_id": f"D-{week:03}-{index}",
                "timestamp": f"{day.isoformat()}T12:00:00+00:00",
                "product_id": sku,
                "category": product["category"],
                "currency": settings["currency"],
                "price_minor": product["price_minor"],
                "quantity": random.randint(1, 6),
                "event_type": "purchase",
                "target_kind": "units",
                "provenance": "SIMULATED",
                "source_id": "public_demo",
                "scenario_id": settings["scenario"],
            })
    return rows
