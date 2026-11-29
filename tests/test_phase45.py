import csv
import json
import sqlite3
import subprocess
import sys
from dataclasses import replace

import pytest

from src.ai.planning_copilot import respond
from src.data.config import ROOT, load_config
from src.finance.planning import finance, open_to_buy
from src.inventory.planning import Product, health, replenishment, simulate, summarize
from src.merchandising.intelligence import observed, segment
from src.optimization.purchasing import allocate, validate_orders
from src.planning.scenarios import scenario_inputs
from src.planning.workflow import forecast_contract


SETTINGS = load_config(ROOT / "config/phase45.toml")
PRODUCTS = [Product(**row) for row in SETTINGS["product"]]
WEEKS = ["2025-09-01", "2025-09-08", "2025-09-15", "2025-09-22"]
EXPECTED = {product.key: [4, 8, 4, 8] for product in PRODUCTS}
DEMAND = {product.key: [4, 8, 5, 9] for product in PRODUCTS}


def request(product, units=12, service=0):
    return {"requested_units": units, "target_stock_units": units, "minimum_service_units": service}


def test_optimizer_checks_budget_moq_pack_service_and_node_limit():
    products = [replace(PRODUCTS[0], supply_units=12, store_limit=40), PRODUCTS[1]]
    positions = {item.key: 0 for item in products}
    requests = {item.key: request(item) for item in products}
    budget, storage = 30_000, 12
    result = allocate(products, positions, requests, budget, storage, 1000)
    assert result["status"] == "Optimal"
    assert validate_orders(products, positions, requests, result["orders"], budget, storage)
    assert result["purchase_cents"] <= budget
    assert all(order % item.pack == 0 and (not order or order >= item.moq)
               for item in products for order in [result["orders"][item.key]])
    assert not validate_orders(products, positions, requests, {products[0].key: 5}, budget, storage)
    assert not validate_orders(products, positions, requests, {products[0].key: 12}, budget, storage)
    limited = allocate(products, positions, requests, budget, storage, 1)
    assert limited["status"] == "Node limit without solution" and limited["orders"] == {}
    requests[products[0].key] = request(products[0], service=12)
    failed = allocate(products, positions, requests, budget, storage, 1000)
    assert failed["status"] == "Infeasible" and failed["orders"] == {} and failed["objective_cents"] is None


def test_optimization_can_improve_integer_objective_over_greedy():
    first = replace(PRODUCTS[0], moq=1, pack=1, priority=1, unit_cost_cents=10, price_cents=100,
                    order_cost_cents=0, shortage_cost_cents=0)
    second = replace(PRODUCTS[1], moq=1, pack=1, priority=2, unit_cost_cents=10, price_cents=20,
                     order_cost_cents=0, shortage_cost_cents=0)
    items = [first, second]
    positions = {item.key: 0 for item in items}
    requests = {item.key: request(item, 3) for item in items}
    exact = allocate(items, positions, requests, 30, 3, 100)
    greedy = allocate(items, positions, requests, 30, 3, 100, optimized=False)
    assert exact["orders"][first.key] == 3
    assert exact["objective_cents"] > greedy["objective_cents"]


def test_inventory_formulas_zero_missing_and_aging():
    item = PRODUCTS[0]
    policy = replenishment(item, [4, 6, 8], 0, "forecast", 0.90, 0.24)
    assert policy["lead_time_demand"] == 10
    assert policy["reorder_point_units"] == 10 + policy["safety_stock_units"]
    assert policy["requested_units"] % item.pack == 0
    assert policy["requested_units"] >= item.moq
    flow = {"ending_units": 8, "in_transit_units": 4, "receipt_units": 0, "opening_units": 10,
            "sold_units": 2, "average_units": 9}
    result = health(item, flow, [2, 2], 0.24)
    assert result["weeks_of_supply"] == 4 and result["days_of_inventory"] == 28
    assert result["inventory_position_units"] == 12 and result["available_to_promise_units"] == 8
    assert result["sell_through"] == 0.2
    assert health(item, flow, [0, 0], 0.24)["weeks_of_supply"] is None
    assert health(item, flow, [], 0.24)["health_status"] == "Insufficient forecast history"
    assert health(item, flow | {"ending_units": -1}, [2], 0.24)["weeks_of_supply"] is None


def test_policies_keep_demand_matched_and_first_order_blind_to_actuals():
    inputs = SETTINGS["planning"]
    for policy in ("baseline", "forecast", "optimized"):
        flows, ordering, decisions = simulate(PRODUCTS, WEEKS, EXPECTED, DEMAND, inputs, policy)
        changed = {key: [1000, *values[1:]] for key, values in DEMAND.items()}
        _, counterfactual, _ = simulate(PRODUCTS, WEEKS, EXPECTED, changed, inputs, policy)
        assert ordering[:len(PRODUCTS)] == counterfactual[:len(PRODUCTS)]
        assert summarize(flows, PRODUCTS)["demand_units"] == sum(map(sum, DEMAND.values()))
        assert all(row["opening_units"] + row["receipt_units"] - row["sold_units"] == row["ending_units"] for row in flows)
        assert all(row["sold_units"]+row["lost_units"] == row["demand_units"] for row in flows)
        assert all(row["purchase_cents"] <= row["budget_cents"] for row in decisions)
        assert all(row["review_status"] == "Human approval required" for row in ordering)


def test_financial_and_open_to_buy_reconciliation_and_segmentation():
    items, expected, demand, config, prices = scenario_inputs(PRODUCTS, EXPECTED, WEEKS, SETTINGS["planning"],
                                                             {"discount": 0.2}, DEMAND)
    flows, _, _ = simulate(items, WEEKS, expected, demand, config, "optimized")
    outlook = [(day, *key, values[index]) for key, values in expected.items() for index, day in enumerate(WEEKS)]
    statements, otb = finance(flows, items, prices, config["weekly_budget_cents"], outlook)
    assert {row["period_type"] for row in statements} == {"Month", "Quarter"}
    assert all(row["simulated_revenue_cents"]-row["cogs_cents"] == row["gross_profit_cents"] for row in statements)
    assert all(row["discounted_revenue_cents"] == row["simulated_revenue_cents"] for row in statements)
    assert {row["basis"] for row in otb} == {"Cost value", "Retail list value"}
    for row in otb:
        assert row["planned_receipts_cents"]-row["opening_order_commitments_cents"] == row["open_to_buy_cents"]
    assert open_to_buy(100, 80, 12, 45, 10) == (37, 27)
    assortment = segment(items, flows, expected)
    assert all(row["abc"] in {"A", "B", "C"} and row["xyz"] == "X" for row in assortment)
    assert sum(row["category_contribution"] for row in assortment) == pytest.approx(1.0)


def test_scenario_assumptions_are_isolated():
    base, original, _, plans, _ = scenario_inputs(PRODUCTS, EXPECTED, WEEKS, SETTINGS["planning"], {}, DEMAND)
    shifted, updated, _, reduced, _ = scenario_inputs(
        PRODUCTS, EXPECTED, WEEKS, SETTINGS["planning"], {"extra_lead": 2, "demand": 1.2, "budget": 0.5}, DEMAND,
    )
    assert shifted[0].lead_weeks == base[0].lead_weeks+2
    assert updated[base[0].key][0] == original[base[0].key][0]*1.2
    assert reduced["weekly_budget_cents"]*2 == plans["weekly_budget_cents"]
    assert EXPECTED[base[0].key] == [4, 8, 4, 8]


def test_unsupported_copilot_request_and_synthetic_observed_guard():
    result = respond("Who is the actual supplier?", {})
    assert not result["supporting_metrics"] and not result["references"]
    with sqlite3.connect(":memory:") as db, pytest.raises(ValueError, match="actual source"):
        observed(db, {"input_provenance": "SIMULATED"})


def test_cli_reuses_completed_forecasts_and_planning_package(tmp_path):
    root = tmp_path / "phase3"
    output = tmp_path / "phase45"
    command = [sys.executable, "-m", "scripts.plan_phase45", "--fixture-only", "--forecast-root",
               str(root), "--output", str(output)]
    cold = subprocess.run(command, cwd=ROOT, check=True, capture_output=True, text=True).stdout
    warm = subprocess.run(command, cwd=ROOT, check=True, capture_output=True, text=True).stdout
    assert "Running the Phase 3 fixture workflow" in cold
    assert "Reusing completed planning" in warm and "Running the Phase 3 fixture workflow" not in warm
    path = next(output.glob("*/planning_model_manifest.json")).parent
    manifest = json.loads((path / "planning_model_manifest.json").read_text(encoding="utf-8"))
    assert manifest["approval_required"] and not manifest["public_export"] and manifest["observed_records"] == 0
    registry = json.loads((path / "copilot_evidence_registry.json").read_text(encoding="utf-8"))
    assert len(registry["answers"]) == 8
    for result in registry["answers"].values():
        assert all((path / filename).exists() for filename in result["references"])
        assert result["data_provenance"] == "SIMULATED / DERIVED"
    assert len(list(path.glob("*.md"))) == 7
    with (path / "replenishment_policy_comparison.csv").open(encoding="utf-8", newline="") as handle:
        comparison = [row for row in csv.DictReader(handle) if row["evaluation"] == "holdout"]
    assert len(comparison) == 3 and len({row["demand_units"] for row in comparison}) == 1
    assert all(row["input_provenance"] == "SIMULATED" for row in comparison)
    assert "unresolved" in manifest["csv_parquet_discrepancy"]
    forecast = next((root / "simulated").glob("*/*/forecast_model_manifest.json")).parent
    csv_path = forecast / "forecast_predictions.csv"
    value = csv_path.read_text(encoding="utf-8")
    csv_path.write_text(value.replace("SIMULATED", "OBSERVED"), encoding="utf-8")
    with pytest.raises(ValueError, match="provenance"):
        forecast_contract(forecast, SETTINGS)


def test_descriptive_queries_keep_closed_source_domains():
    # These two rows are test data and are never exported as actual evidence.
    with sqlite3.connect(":memory:") as db:
        for name in ("002_enterprise.sql", "003_extended_retail.sql"):
            db.executescript((ROOT / "sql/migrations" / name).read_text(encoding="utf-8"))
        db.execute("INSERT INTO extended_product VALUES ('A','Category','Division',NULL)")
        db.execute("INSERT INTO extended_store VALUES ('S',NULL)")
        db.execute("""INSERT INTO extended_observation VALUES (
            2,'2025-01-01','A','S',1,10000,NULL,NULL,NULL,5,NULL,'positive_sales',
            '{"IS_RETURN":"0","IS_PHASING_OUT":"Y","DAYS_SINCE_SALE":"14"}'
        )""")
        db.execute("INSERT INTO input_file VALUES (1,'fashion','sales','test.csv','test','SIMULATED')")
        db.execute("INSERT INTO calendar VALUES ('2025-01-01','2024-12-30',2025,1,3)")
        db.execute("INSERT INTO retailer_product VALUES ('A',NULL,NULL,'Category',NULL,NULL)")
        db.execute("INSERT INTO retailer_store VALUES ('S',NULL)")
        db.execute("INSERT INTO retailer_supplier VALUES ('Supplier')")
        db.execute("INSERT INTO retailer_channel VALUES ('Store')")
        db.execute("INSERT INTO sales_type VALUES ('Type','markdown')")
        db.execute("""INSERT INTO retail_sale VALUES (
            1,2,'2025-01-01','A','S','Supplier','Store','Type',0,NULL,
            2,20000,10000,1,NULL,NULL,NULL,'UNKNOWN','signature','{}'
        )""")
        result = observed(db, {"input_provenance": "OBSERVED", "snapshot": "test",
                               "config": {"retail": {"currency": "UNKNOWN"}}})
    same_key = [row for row in result if row["level"] == "sku" and row["entity_key"] == "A"]
    assert {row["domain"] for row in same_key} == {"extended_retail", "fashion"}
    assert sorted(row["parsed_amount_x10000_source_scale"] for row in same_key) == [10000, 20000]
    assert all("gross_profit" not in row for row in result)
    latest = next(row for row in result if row["level"] == "latest_recorded_stock")
    assert latest["recorded_phasing_out_token"] == "Y" and latest["recorded_days_since_sale_source_text"] == "14"
