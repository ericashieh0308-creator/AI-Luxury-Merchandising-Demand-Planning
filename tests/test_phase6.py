import csv
from hashlib import sha256
import json
import shutil

import openpyxl
import pytest
from streamlit.testing.v1 import AppTest

from scripts.configure_powerbi import configure
from src.data.config import ROOT
from src.presentation.data import DEMO, load_public
from src.presentation.kpis import calculate, reconcile, scope
from src.presentation.powerbi import NAME, PORTABLE_ROOT, measures, normalize, validate
from src.presentation.scenario import recalculate
from src.presentation.workflow import WORKBOOK_NAME, build


@pytest.fixture(scope="module")
def bundle():
    return load_public()


@pytest.fixture(scope="module")
def products(tmp_path_factory):
    root = tmp_path_factory.mktemp("phase6")
    return build(root / "generated", root / "planning", public_only=True)


def json_at(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_public_file_hash_and_strict_projection(tmp_path, bundle):
    directory = tmp_path / "public"
    shutil.copytree(DEMO, directory)
    (directory / "observed.csv").touch()
    with pytest.raises(ValueError, match="allowlist"):
        load_public(directory)
    (directory / "observed.csv").unlink()
    payload = json_at(directory / "bundle.json")
    payload["tables"]["assortment"][0]["private_path"] = "C:/private/data.csv"
    raw = json.dumps(payload).encode()
    (directory / "bundle.json").write_bytes(raw)
    with pytest.raises(ValueError, match="checksum"):
        load_public(directory)
    manifest = json_at(directory / "manifest.json")
    manifest["sha256"] = sha256(raw).hexdigest()
    (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="columns"):
        load_public(directory)
    assert set(bundle["tables"]) and not bundle["tables"].get("observed")


def test_private_data_stays_disconnected_and_out_of_public(tmp_path):
    planning = tmp_path / "planning" / "test"
    planning.mkdir(parents=True)
    (planning / "planning_model_manifest.json").write_text(json.dumps({
        "public_export": False, "observed_snapshot": "synthetic-test-only", "observed_records": 1,
        "artifacts": ["observed_commercial_performance.csv"],
    }), encoding="utf-8")
    (planning / "observed_commercial_performance.csv").write_text(
        "input_provenance,domain,level,entity_key,records,currency\n"
        "OBSERVED,extended_retail,sku,PRIVATE-TEST-VALUE,12,UNKNOWN\n", encoding="utf-8")
    path = build(tmp_path / "products", planning.parent)
    private_project = path / "private/PowerBI"
    private = json_at(private_project / "model_contract.json")
    assert private["observed_disconnected"]
    assert all("ObservedDescriptive" not in link for link in private["many_to_one"])
    assert "PRIVATE-TEST-VALUE" in (path / "private/private_data.json").read_text(encoding="utf-8")
    assert not (path / "public/PowerBI/Data/ObservedDescriptive.csv").exists()
    for csv_path in (path / "public/PowerBI/Data").glob("*.csv"):
        assert "PRIVATE-TEST-VALUE" not in csv_path.read_text(encoding="utf-8")


def test_canonical_arithmetic_and_missingness(bundle):
    tables = bundle["tables"]
    values = calculate(tables)
    _, policies, *_ = scope(tables)
    assert values["gross_profit"] == values["revenue"] - values["cogs"]
    assert values["fill_delta"] == pytest.approx(
        policies["optimized"]["sold_units"]/policies["optimized"]["demand_units"] -
        policies["baseline"]["sold_units"]/policies["baseline"]["demand_units"]
    )
    assert len(reconcile(tables)) == 12
    assert all(row["reconciled"] for row in reconcile(tables))
    assert any(row["lower"] is None for row in tables["forecast"])


def test_excel_has_auditable_formulas_and_native_objects(products):
    manifest = json_at(products / "presentation_data_manifest.json")
    assert manifest["workbook"]["worksheets"] == 20 and manifest["workbook"]["cached_kpis"] == 12
    path = products / "public" / WORKBOOK_NAME
    workbook = openpyxl.load_workbook(path)
    try:
        assert len(workbook.sheetnames) == 20
        assert len(workbook["03_Planning_Assumptions"].data_validations.dataValidation) == 3
        assert "VolumeFactor" in workbook["17_Commercial_PnL"]["J5"].value
        pnl = workbook["17_Commercial_PnL"]
        assert pnl["T5"].value == "2025 Q3" and pnl["T6"].value == "2025 Q4"
        assert pnl["V5"].value == "=SUM(J5:J5)" and pnl["V6"].value == "=SUM(J6:J7)"
        assert pnl["Z6"].value == "=P7"
        assert workbook["06_ABC_XYZ_Analysis"]["V5"].value == '=IF(U5=0,"",T5/U5)'
        assert workbook["18_Scenario_Analysis"]["W5"].value == "=U5-V5"
        assert workbook["02_Executive_Dashboard"]._charts
    finally:
        workbook.close()


def test_powerbi_validates_grain_relationships_and_portable_paths(products, bundle, tmp_path):
    project = products / "public/PowerBI"
    contract = json_at(project / "model_contract.json")
    assert validate(project)["pages"] == 12
    assert "DIVIDE(" in measures()["Planning Budget Utilization"][1]
    assert 'period_type] = "Month"' in measures()["Modeled Revenue"][1]
    assert "holdout" in measures()["Optimized Holdout Fill Rate"][1]
    assert all(item[2] in contract["dimensions"] for item in contract["many_to_one"])
    destination = tmp_path / "Desktop validation #1"
    assert configure(project, destination).is_file()
    rel = (NAME + ".SemanticModel") + "/definition/expressions.tmdl"
    assert PORTABLE_ROOT in (project / rel).read_text(encoding="utf-8")
    assert "Desktop validation #(#)1" in (destination / rel).read_text(encoding="utf-8")
    table, _, _ = normalize(bundle)
    assert all(row["period_type"] == "Month" for row in table["F_finance"])


def test_scenario_recalculates_distinct_operational_outcomes(bundle):
    base = recalculate(bundle, {})
    changed = recalculate(bundle, {"demand": 1.6, "discount": 0.25, "budget": 0.2, "extra_lead": 2})
    assert base["settings"]["weekly_budget_cents"] != changed["settings"]["weekly_budget_cents"]
    assert base["metrics"] != changed["metrics"]
    assert len({row["demand_units"] for row in changed["metrics"]}) == 1
    assert all(row["purchase_cents"] <= row["budget_cents"] for row in changed["constraints"])


def test_streamlit_all_pages_and_actions(monkeypatch):
    monkeypatch.delenv("PHASE6_PRIVATE_DATA", raising=False)
    app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=35).run()
    assert not app.exception
    for page in app.sidebar.radio[0].options:
        app.sidebar.radio[0].set_value(page).run()
        assert not app.exception, page
        assert app.title[0].value == page
    app.sidebar.radio[0].set_value("Scenario Simulator").run()
    app.slider[0].set_value(30)
    app.button[0].click().run()
    assert not app.exception
    assert any(item.value == "Matched policy outcomes" for item in app.subheader)
    app.sidebar.radio[0].set_value("AI Planning Copilot").run()
    app.text_input[0].set_value("What if the supplier lead time increases?")
    app.button[0].click().run()
    assert not app.exception
    assert any("shortage cost" in item.value for item in app.markdown)


def test_reuses_completed_products_and_guard(products):
    root = products.parent.parent
    messages = []
    assert build(products.parent, root / "missing", public_only=True, progress=messages.append) == products
    assert any("Reusing" in message for message in messages)
    with pytest.raises(ValueError, match="Git-ignored"):
        build(ROOT / "docs", root / "missing", public_only=True)
    with (products / "cross_platform_reconciliation.csv").open(encoding="utf-8", newline="") as handle:
        assert all(row["reconciled"] == "True" for row in csv.DictReader(handle))
