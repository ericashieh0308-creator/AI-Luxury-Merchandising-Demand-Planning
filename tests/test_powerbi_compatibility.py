import json
import shutil

import pytest

from scripts import repair_powerbi
from src.data.pipeline import digest
from src.presentation import powerbi
from src.presentation.data import load_public
from src.presentation.pbip_schema import VERSION
from src.presentation import workflow


@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    root = tmp_path_factory.mktemp("pbir")
    project = root / "PowerBI"
    summary = powerbi.build(project, load_public())
    return project, summary


@pytest.fixture
def project(tmp_path, generated):
    path = tmp_path / "PowerBI"
    shutil.copytree(generated[0], path)
    return path


def modify(path, update):
    content = json.loads(path.read_text(encoding="utf-8"))
    update(content)
    path.write_text(json.dumps(content), encoding="utf-8")


def report(root):
    return root / (powerbi.NAME + ".Report")


def model(root):
    return root / (powerbi.NAME + ".SemanticModel")


def test_missing_version_and_mismatched_envelopes(project, generated):
    definition = report(project) / "definition/version.json"
    assert json.loads(definition.read_text(encoding="utf-8")) == {"$schema": VERSION, "version": "2.0.0"}
    assert generated[1]["official_schema_documents"] == generated[1]["visuals"] + 21
    definition.unlink()
    with pytest.raises(ValueError, match=r"Missing required file: version\.json"):
        powerbi.validate(project)
    shutil.copyfile(report(generated[0]) / "definition/version.json", definition)
    modify(definition, lambda item: item.update(version="3.0.0"))
    with pytest.raises(ValueError, match="Incompatible PBIP, PBIR, or TMDL envelope versions"):
        powerbi.validate(project)


@pytest.mark.parametrize(("target", "mutation", "message"), [
    ("report", lambda doc: doc.pop("layoutOptimization"), "Microsoft schema rejected report.json"),
    ("visual", lambda doc: doc.update(unsupportedProperty=True), "Microsoft schema rejected visual.json"),
    ("theme_reference", lambda doc: doc["resourcePackages"][1]["items"][0].update(path="missing.json"), "Broken report theme"),
    ("model_reference", lambda doc: doc["datasetReference"]["byPath"].update(path="../Missing.SemanticModel"), "semantic model reference"),
    ("editor", lambda doc: doc.update(autodetectRelationships=True), "Unexpected semantic model editor settings"),
    ("visual_field", lambda doc: doc["visual"]["query"]["queryState"]["Values"]["projections"][0]["field"]["Column"].update(
        Property="MissingColumn"), "Broken visual field reference"),
])
def test_native_compatibility_mutations(project, target, mutation, message):
    paths = {
        "report": report(project) / "definition/report.json",
        "visual": report(project) / "definition/pages/Page01/visuals/Detail/visual.json",
        "theme_reference": report(project) / "definition/report.json",
        "model_reference": report(project) / "definition.pbir",
        "editor": model(project) / ".pbi/editorSettings.json",
        "visual_field": report(project) / "definition/pages/Page01/visuals/Detail/visual.json",
    }
    modify(paths[target], mutation)
    with pytest.raises(ValueError, match=message):
        powerbi.validate(project)


@pytest.mark.parametrize("defect", ["variation", "unknown_property", "query_path", "theme", "visual"])
def test_missing_resources_and_unsupported_tmdl(project, defect):
    if defect == "theme":
        (report(project) / "StaticResources/RegisteredResources/IvoryChampagne.json").unlink()
    elif defect == "visual":
        (report(project) / "definition/pages/Page01/visuals/Detail/visual.json").unlink()
    elif defect == "query_path":
        powerbi.configure_expression(project, "C:/Not-The-Project/Data")
    else:
        path = model(project) / "definition/tables/F_finance.tmdl"
        with path.open("a", encoding="utf-8") as handle:
            handle.write("\n\tvariation UnsafeDefault\n" if defect == "variation" else "\n\tbadTomProperty: true\n")
    with pytest.raises(ValueError):
        powerbi.validate(project)


def test_repair_reuses_phase6_input_and_leaves_artifacts_untouched(tmp_path, monkeypatch):
    prior = tmp_path / "phase6" / "previous"
    (prior / "private").mkdir(parents=True)
    old = prior / "public/PowerBI"
    old.mkdir(parents=True)
    marker = old / "old.pbip"
    marker.write_text("previous portable project", encoding="utf-8")
    excel = prior / "public/Luxury_Merchandising_Demand_Planning.xlsx"
    excel.write_bytes(b"prior workbook")
    private = prior / "private/private_data.json"
    private.write_text(json.dumps({
        "data_class": "PRIVATE_LOCAL", "public_export": False, "source_snapshot": "private-fixture",
        "observed": [{"domain": "extended_retail", "entity_key": "PRIVATE-FIXTURE", "currency": "UNKNOWN"}],
    }), encoding="utf-8")
    (prior / "presentation_data_manifest.json").write_text(json.dumps({
        "private_generated": True, "identity": {"private_snapshot": "private-fixture"},
        "artifacts": {"private/private_data.json": digest(private)},
    }), encoding="utf-8")

    def unexpected(*args, **kwargs):
        pytest.fail("Repair should neither call the Excel build nor reload planning inputs")

    monkeypatch.setattr(workflow.workbook, "build", unexpected)
    monkeypatch.setattr(repair_powerbi, "local_observed", unexpected)
    options = (prior.parent, tmp_path / "planning", tmp_path / "repaired", tmp_path / "local")
    package, projects = repair_powerbi.repair(*options)
    repeated, fresh = repair_powerbi.repair(*options)
    assert repeated == package and fresh["public"] != projects["public"]
    assert set(projects) == {"public", "private"}
    assert marker.read_text(encoding="utf-8") == "previous portable project"
    assert excel.read_bytes() == b"prior workbook"
    assert (package / "private/PowerBI/Data/ObservedDescriptive.csv").is_file()
    assert not (package / "public/PowerBI/Data/ObservedDescriptive.csv").exists()
    assert powerbi.validate(fresh["public"].parent)["measures"] == 16
    (report(package / "public/PowerBI") / "definition/version.json").unlink()
    with pytest.raises(ValueError, match="Missing required file"):
        repair_powerbi.repair(*options)


@pytest.mark.parametrize(("file", "mutation", "message"), [
    ("Page01/visuals/Metric1/visual.json", lambda d: d["position"].update(height=55), "KPI card container"),
    ("Page01/visuals/Metric1/visual.json", lambda d: d["visual"]["objects"]["categoryLabels"][0]["properties"].update(
        show=powerbi.literal("true")), "Duplicate KPI label"),
    ("Page01/visuals/Cost/visual.json", lambda d: d["visual"]["query"]["queryState"].pop("Y"), "visual query roles"),
    ("Page01/visuals/Cost/visual.json", lambda d: d.pop("filterConfig"), "matched base holdout"),
    ("Page01/visuals/Detail/visual.json", lambda d: d["visual"]["query"]["queryState"]["Values"]["projections"][-1][
        "field"]["Column"].update(Property="total_relevant_cost_cents"), "Incorrect financial display units"),
    ("Page01/visuals/Decision/visual.json", lambda d: d["position"].update(x=1270), "clips the canvas"),
    ("pages.json", lambda d: d.update(activePageName="MissingPage"), "Invalid navigation"),
])
def test_premium_report_regressions(project, file, mutation, message):
    modify(report(project) / "definition/pages" / file, mutation)
    with pytest.raises(ValueError, match=message):
        powerbi.validate(project)


def test_premium_preserves_financial_precision_and_forecast_scope(project):
    import csv
    from decimal import Decimal

    with (project / "Data/F_policy.csv").open(encoding="utf-8", newline="") as handle:
        holdout = {row["policy"]: row for row in csv.DictReader(handle)
                   if row["scenario"] == "base" and row["evaluation"] == "holdout"}
    assert set(holdout) == {"baseline", "forecast", "optimized"}
    for row in holdout.values():
        assert Decimal(row["total_relevant_cost_usd"]) * 100 == int(row["total_relevant_cost_cents"])
    assert holdout["forecast"]["fill_rate"] == holdout["optimized"]["fill_rate"]
    assert holdout["forecast"]["total_relevant_cost_usd"] == holdout["optimized"]["total_relevant_cost_usd"]
    decision = report(project) / "definition/pages/Page01/visuals/Decision/visual.json"
    assert "tie on fill rate and relevant cost" in decision.read_text(encoding="utf-8")
    definition = model(project) / "definition/relationships.tmdl"
    relations = definition.read_text(encoding="utf-8")
    for fact in ("forecast", "accuracy", "leaderboard", "holdout"):
        assert f"fromColumn: F_{fact}.horizon_weeks\n\ttoColumn: ForecastHorizon.horizon_weeks" in relations

    amounts = project / "Data/F_policy.csv"
    with amounts.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        fields = reader.fieldnames
    rows[0]["total_relevant_cost_usd"] = rows[0]["total_relevant_cost_cents"]
    with amounts.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    with pytest.raises(ValueError, match="Incorrect financial display units"):
        powerbi.validate(project)
