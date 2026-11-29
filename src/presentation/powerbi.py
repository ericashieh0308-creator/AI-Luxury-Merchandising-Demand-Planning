"""Generate a PBIP project with PBIR visuals and a TMDL import model."""

import csv
import re
from uuid import NAMESPACE_URL, uuid5

from jsonschema import validate as validate_json

from src.forecasting.experiment import json_file
from src.forecasting.snapshot import read_json
from src.presentation.data import SPECS, columns
from src.presentation.design import BURGUNDY, CHAMPAGNE, ESPRESSO, IVORY, PAGES, SAGE, WHITE

NAME = "Luxury_Merchandising"
SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition"
PORTABLE_ROOT = "C:\\PlanningDemo\\Data"
TYPES = {"s": ("string", "type text"), "i": ("int64", "Int64.Type"),
         "n": ("double", "type number"), "b": ("boolean", "type logical"),
         "d": ("dateTime", "type date")}
DIMENSIONS = {"Product": {"sku": "s", "category": "s"}, "Store": {"store": "s"},
              "Scenario": {"scenario": "s"}, "Policy": {"policy": "s"}, "Calendar": {"day": "d"}}
DAY_FIELDS = ("week_start", "target_week", "period")
GRAINS = {
    "assortment": "scenario evaluation policy sku store", "inventory": "scenario evaluation policy sku store week_start",
    "risk": "scenario evaluation policy sku store week_start", "replenishment": "scenario evaluation policy sku store week_start",
    "allocation": "scenario evaluation policy sku store week_start", "optimizer": "scenario evaluation policy week_start",
    "finance": "scenario evaluation policy period_type period", "otb": "scenario evaluation policy period_type period basis",
    "capital": "scenario evaluation policy period_type period", "budget": "scenario evaluation policy period_type period",
    "policy": "scenario evaluation policy", "scenario": "scenario evaluation policy", "sensitivity": "scenario evaluation policy",
    "actions": "evidence_id", "forecast": "level series_key store_key horizon_weeks target_week",
    "accuracy": "level series_key store_key horizon_weeks", "leaderboard": "level series_key store_key horizon_weeks model",
    "holdout": "level series_key store_key horizon_weeks target_week", "patterns": "level series_key store_key horizon_weeks",
    "flows": "scenario evaluation policy sku store week_start",
}


def scoped(table, expression, *predicates):
    return "CALCULATE(" + expression + ", " + ", ".join(f'{table}[{key}] = "{value}"' for key, value in predicates) + ")"


def measures():
    monthly = (("scenario", "base"), ("evaluation", "planning"), ("policy", "optimized"), ("period_type", "Month"))
    planned = monthly[:-1]
    holdout = (("scenario", "base"), ("evaluation", "holdout"))
    return {
        "Modeled Revenue": ("F_finance", scoped("F_finance", "SUM(F_finance[simulated_revenue_cents])", *monthly) + " / 100", "$#,0.00"),
        "Modeled COGS": ("F_finance", scoped("F_finance", "SUM(F_finance[cogs_cents])", *monthly) + " / 100", "$#,0.00"),
        "Modeled Gross Profit": ("F_finance", "[Modeled Revenue] - [Modeled COGS]", "$#,0.00"),
        "Modeled Gross Margin": ("F_finance", "DIVIDE([Modeled Gross Profit], [Modeled Revenue])", "0.0%"),
        "Ending Investment": ("F_finance", "VAR LatestMonth = " + scoped("F_finance", "MAX(F_finance[day_key])", *monthly)
                              + " RETURN " + scoped("F_finance", "SUM(F_finance[working_capital_inventory_proxy_cents])",
                              *monthly).removesuffix(")") + ", F_finance[day_key] = LatestMonth) / 100", "$#,0.00"),
        "Cost Open to Buy": ("F_otb", scoped("F_otb", "SUM(F_otb[open_to_buy_cents])", *monthly, ("basis", "Cost value")) + " / 100", "$#,0.00"),
        "Planning Budget Utilization": ("F_optimizer", "DIVIDE(" + scoped("F_optimizer", "SUM(F_optimizer[purchase_cents])", *planned)
                                        + ", " + scoped("F_optimizer", "SUM(F_optimizer[budget_cents])", *planned) + ")", "0.0%"),
        "Holdout Series MAE": ("F_accuracy", "CALCULATE(AVERAGE(F_accuracy[mae]), F_accuracy[horizon_weeks] = 12)", "0.00"),
        **{
            f"{title} Holdout Fill Rate": ("F_policy", "DIVIDE(" +
                scoped("F_policy", "SUM(F_policy[sold_units])", *holdout, ("policy", policy)) + ", " +
                scoped("F_policy", "SUM(F_policy[demand_units])", *holdout, ("policy", policy)) + ")", "0.0%")
            for title, policy in (("Optimized", "optimized"), ("Baseline", "baseline"))
        },
        **{
            f"{title} Holdout Cost": ("F_policy", scoped("F_policy", "SUM(F_policy[total_relevant_cost_cents])",
                                                        *holdout, ("policy", policy)) + " / 100", "$#,0.00")
            for title, policy in (("Optimized", "optimized"), ("Baseline", "baseline"))
        },
        "Fill Rate Change": ("F_policy", "VAR A = [Optimized Holdout Fill Rate] VAR B = [Baseline Holdout Fill Rate] RETURN IF(OR(ISBLANK(A), ISBLANK(B)), BLANK(), A - B)", "0.0%"),
        "Relevant Cost Change": ("F_policy", "VAR A = [Optimized Holdout Cost] VAR B = [Baseline Holdout Cost] RETURN IF(OR(ISBLANK(A), ISBLANK(B)), BLANK(), A - B)", "$#,0.00"),
        "Week Purchase Spend": ("F_optimizer", "DIVIDE(SUM(F_optimizer[purchase_cents]), 100)", "$#,0.00"),
        "Forecast Units": ("F_forecast", "VAR H = SELECTEDVALUE(F_forecast[horizon_weeks], 12) RETURN CALCULATE(SUM(F_forecast[prediction]), F_forecast[horizon_weeks] = H)", "0.00"),
    }


def normalize(bundle, observed=None):
    tables, types, links = {}, {}, []
    categories = {row["sku"]: row["category"] for row in bundle["tables"]["assortment"]}
    values = {key: set() for key in DIMENSIONS}
    for key, records in bundle["tables"].items():
        name = "F_" + key
        types[name] = columns(SPECS[key][1])
        seen = set()
        tables[name] = []
        for row in records:
            grain = tuple(row[col] for col in GRAINS[key].split())
            if grain in seen:
                raise ValueError(f"Duplicate Power BI fact grain: {key}")
            seen.add(grain)
            target = dict(row)
            for label, dim, candidates in (
                ("product_key", "Product", ("sku", "series_key")), ("store_key_dim", "Store", ("store", "store_key")),
                ("scenario_key", "Scenario", ("scenario",)), ("policy_key", "Policy", ("policy",)),
                ("day_key", "Calendar", DAY_FIELDS),
            ):
                source = next((col for col in candidates if col in row), None)
                if source is None:
                    continue
                value = row[source]
                if value and source == "period":
                    value = value + "-01" if re.fullmatch(r"\d{4}-\d{2}", value) else None
                if value is not None:
                    values[dim].add(value)
                pk = next(iter(DIMENSIONS[dim]))
                types[name][label] = DIMENSIONS[dim][pk]
                link = (name, label, dim, pk)
                if link not in links:
                    links.append(link)
                target[label] = value
            tables[name].append(target)
    for name, spec in DIMENSIONS.items():
        types[name] = spec
        field = next(iter(spec))
        tables[name] = [{field: item} | ({"category": categories.get(item, "Unclassified")} if name == "Product" else {})
                        for item in sorted(values[name])]
    if observed is not None:
        types["ObservedDescriptive"] = {
            "domain": "s", "level": "s", "entity_key": "s", "store_key": "s", "currency": "s",
            "records": "i", "parsed_amount_x10000_source_scale": "i", "limitation": "s",
        }
        tables["ObservedDescriptive"] = [{k: row.get(k) for k in types["ObservedDescriptive"]} for row in observed]
    for name, column, dimension, pk in links:
        ids = {row[pk] for row in tables[dimension]}
        if len(ids) != len(tables[dimension]) or any(row[column] not in ids and row[column] is not None for row in tables[name]):
            raise ValueError("Power BI relationship violates many-to-one referential integrity")
    return tables, types, links


def text(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")


def table_tmdl(name, types, declared):
    content = [f"table {name}"]
    for label, (table, dax, fmt) in declared.items():
        if table == name:
            content.extend(("", f"\tmeasure '{label}' = {dax}", f"\t\tformatString: {fmt}"))
    transforms = []
    for name_col, kind in types.items():
        native, m_type = TYPES[kind]
        content.extend(("", f"\tcolumn {name_col}", f"\t\tdataType: {native}",
                        "\t\tsummarizeBy: none", f"\t\tsourceColumn: {name_col}"))
        if kind == "d":
            content.append("\t\tformatString: yyyy-MM-dd")
        transforms.append('{"' + name_col + '", ' + m_type + '}')
    content.extend(("", f"\tpartition {name} = m", "\t\tmode: import", "\t\tsource =",
                    "\t\t\t\tlet",
                    f'\t\t\t\t    Source = Csv.Document(File.Contents(DataRoot & "\\{name}.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),',
                    "\t\t\t\t    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),",
                    '\t\t\t\t    Typed = Table.TransformColumnTypes(Headers, {' + ", ".join(transforms) + '}, "en-US")',
                    "\t\t\t\tin", "\t\t\t\t    Typed", ""))
    return "\n".join(content)


def field(table, prop, measure=False):
    heading = prop if measure else prop.replace("_", " ").title()
    return {"field": {"Measure" if measure else "Column": {"Expression": {"SourceRef": {"Entity": table}},
                                                           "Property": prop}},
            "queryRef": f"{table}.{prop}", "nativeQueryRef": heading}


def literal(value):
    return {"expr": {"Literal": {"Value": value}}}


def visual(path, name, role, rectangle, bindings=None, title=None, paragraph=None):
    (path / name).mkdir(parents=True, exist_ok=True)
    x, y, w, h = rectangle
    box = {"visualType": role, "drillFilterOtherVisuals": True}
    if bindings:
        box["query"] = {"queryState": {key: {"projections": refs} for key, refs in bindings.items()}}
    if title:
        box["visualContainerObjects"] = {"title": [{"properties": {
            "show": literal("true"), "text": literal("'" + title.replace("'", "''") + "'"), "fontSize": literal("16D"),
        }}]}
    if paragraph:
        box["objects"] = {"general": [{"properties": {"paragraphs": [{"textRuns": [{
            "value": paragraph[0], "textStyle": {"fontSize": f"{paragraph[1]}pt"},
        }]}]}}]}
    if role == "slicer":
        box["objects"] = {"data": [{"properties": {"mode": literal("'Dropdown'")}}]}
    json_file(path / name / "visual.json", {
        "$schema": f"{SCHEMA}/visualContainer/1.7.0/schema.json", "name": name,
        "position": {"x": x, "y": y, "width": w, "height": h, "z": y*10+x, "tabOrder": y*10+x},
        "visual": box,
    })


COLUMNS = {
    "policy": "scenario evaluation policy demand_units sold_units fill_rate total_relevant_cost_cents",
    "assortment": "scenario sku category abc xyz segment simulated_revenue_cents priority",
    "forecast": "series_key horizon_weeks target_week model prediction lower upper interval_status",
    "accuracy": "series_key horizon_weeks model mae wape bias interval_coverage",
    "inventory": "scenario sku week_start ending_units weeks_of_supply excess_inventory_cents health_status",
    "risk": "scenario sku week_start potential_stockout excess_inventory_cents",
    "replenishment": "scenario sku week_start requested_units recommended_order_units safety_stock_units review_status",
    "optimizer": "scenario week_start status budget_cents purchase_cents budget_utilization unallocated_units",
    "finance": "scenario period simulated_revenue_cents cogs_cents gross_profit_cents gross_margin working_capital_inventory_proxy_cents",
    "scenario": "scenario evaluation planning_revenue_cents gross_profit_cents fill_rate total_relevant_cost_cents",
    "actions": "scenario severity description suggested_owner review_status recommended_action",
    "otb": "scenario period basis planned_receipts_cents open_to_buy_cents",
    "sensitivity": "scenario delta_vs_base_gross_profit_cents delta_vs_base_fill_rate delta_vs_base_total_relevant_cost_cents",
    "allocation": "scenario sku week_start recommended_order_units order_cost_cents unallocated_units",
}


def build(project, bundle, observed=None):
    model = project / (NAME + ".SemanticModel")
    report = project / (NAME + ".Report")
    for path in (model / "definition/tables", report / "definition/pages", project / "Data"):
        path.mkdir(parents=True, exist_ok=True)
    tables, types, links = normalize(bundle, observed)
    declared = measures()
    json_file(project / (NAME + ".pbip"), {"version": "1.0", "artifacts": [{"report": {"path": report.name}}],
                                          "settings": {"enableAutoRecovery": True}})
    json_file(model / "definition.pbism", {"version": "4.0", "settings": {}})
    json_file(report / "definition.pbir", {"version": "4.0", "datasetReference": {"byPath": {"path": "../" + model.name}}})
    definition = model / "definition"
    text(definition / "database.tmdl", "database\n\tcompatibilityLevel: 1601\n")
    text(definition / "model.tmdl", "model Model\n\tculture: en-US\n\tdefaultPowerBIDataSourceVersion: powerBI_V3\n"
         "\tsourceQueryCulture: en-US\n\n" +
         "".join(f"ref table {name}\n" for name in tables))
    configure_expression(project, PORTABLE_ROOT)
    text(definition / "relationships.tmdl", "\n".join(
        f"relationship {uuid5(NAMESPACE_URL, '.'.join(link))}\n\tfromColumn: {link[0]}.{link[1]}\n"
        f"\ttoColumn: {link[2]}.{link[3]}\n" for link in links))
    for name, data in tables.items():
        text(definition / "tables" / f"{name}.tmdl", table_tmdl(name, types[name], declared))
        with (project / "Data" / f"{name}.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=types[name])
            writer.writeheader()
            writer.writerows({key: str(value).lower() if type(value) is bool else value
                              for key, value in row.items()} for row in data)
    theme = {"name": "Ivory and Champagne", "dataColors": [SAGE, CHAMPAGNE, BURGUNDY, ESPRESSO],
             "background": IVORY, "foreground": ESPRESSO, "tableAccent": SAGE,
             "textClasses": {"title": {"fontSize": 16, "fontFace": "Segoe UI", "color": ESPRESSO},
                             "label": {"fontSize": 12, "fontFace": "Segoe UI", "color": ESPRESSO},
                             "callout": {"fontSize": 34, "fontFace": "Segoe UI", "color": ESPRESSO}}}
    resources = report / "StaticResources/RegisteredResources"
    resources.mkdir(parents=True, exist_ok=True)
    json_file(resources / "IvoryChampagne.json", theme)
    json_file(project / "IvoryChampagne.json", theme)
    json_file(report / "definition/report.json", {
        "$schema": f"{SCHEMA}/report/1.2.0/schema.json",
        "themeCollection": {"baseTheme": {"name": "CY24SU10", "reportVersionAtImport": "5.60", "type": "SharedResources"},
                            "customTheme": {"name": "IvoryChampagne.json", "reportVersionAtImport": "5.60", "type": "RegisteredResources"}},
        "resourcePackages": [{"name": "SharedResources", "type": "SharedResources", "items": [
            {"name": "CY24SU10", "path": "BaseThemes/CY24SU10.json", "type": "BaseTheme"}]},
            {"name": "RegisteredResources", "type": "RegisteredResources", "items": [
                {"name": "IvoryChampagne.json", "path": "IvoryChampagne.json", "type": "CustomTheme"}]}],
    })
    p = report / "definition/pages"
    ordering = []
    cues = (
        "Compare matched holdout policies and check the forward investment separately.",
        "Review modeled productivity by product and category before reallocating assortment.",
        "Prioritize high-value segments and review aged stock before pricing actions.",
        "Review the forward trajectory and use the table to inspect uncertainty.",
        "Check model error and bias before using a forecast in a service decision.",
        "Review weeks of supply alongside stock and timing evidence.",
        "Investigate potential stockouts and excess exposures before reallocating units.",
        "Check lead-time assumptions and order eligibility before approval.",
        "Review feasibility, budget usage and product allocations together.",
        "Use the monthly P&L and separate retail and cost open-to-buy bases.",
        "Review price, demand, cost and service effects against the base scenario.",
        "Assign an owner and review all consequential purchasing decisions.",
    )
    for index, (title, key) in enumerate(PAGES, start=1):
        page = f"Page{index:02d}"
        ordering.append(page)
        directory = p / page
        directory.mkdir()
        json_file(directory / "page.json", {"$schema": f"{SCHEMA}/page/1.3.0/schema.json",
                                             "name": page, "displayName": f"{index:02d} {title}", "displayOption": "FitToPage",
                                             "height": 720, "width": 1280})
        container = directory / "visuals"
        visual(container, "Heading", "textbox", (30, 18, 1190, 49), paragraph=(title, 26))
        visual(container, "Provenance", "textbox", (30, 69, 1190, 40),
               paragraph=(("SIMULATED | " + cues[index-1] + " Monetary detail uses cents."), 12))
        fact = "F_" + key
        filters = [(dim, column) for source, _, dim, column in links if source == fact]
        for i, (dim, column) in enumerate(filters[:5]):
            visible = "category" if index == 3 and dim == "Product" else column
            visual(container, f"Slicer{i+1}", "slicer", (30+i*243, 114, 228, 66),
                   {"Values": [field(dim, visible)]}, title={"Calendar": "Date", "Product": "Category" if visible == "category" else "Product"}.get(dim, dim))
        if key in {"forecast", "accuracy"}:
            visual(container, "Horizon", "slicer", (760, 114, 228, 66), {"Values": [field(fact, "horizon_weeks")]}, title="Horizon (weeks)")
        dashboard = ("Optimized Holdout Fill Rate", "Optimized Holdout Cost", "Modeled Gross Margin", "Ending Investment")
        if index == 1:
            for i, label in enumerate(dashboard):
                visual(container, f"Metric{i+1}", "card", (30+i*310, 188, 291, 105),
                       {"Values": [field(declared[label][0], label, True)]}, title=label)
        top = 306 if index == 1 else 190
        height = 258 if index in {9, 10, 11} else (378 if index == 1 else 493)
        if index == 4:
            visual(container, "Trajectory", "lineChart", (30, 190, 1210, 235), {
                "Category": [field("Calendar", "day")],
                "Y": [field("F_forecast", "Forecast Units", True)],
            }, title="Weekly forecast in selected scope")
            top, height = 440, 243
        visual(container, "Detail", "tableEx", (30, top, 1210, height),
               {"Values": [field(fact, col) for col in COLUMNS[key].split()]}, title="Synthetic planning evidence")
        extra = {9: "allocation", 10: "otb", 11: "sensitivity", 2: "observed" if observed is not None else None}.get(index)
        if extra == "observed":
            # The private descriptive domain is a separate disconnected query.
            value = read_json(container / "Detail/visual.json")
            value["position"]["height"] = 230
            json_file(container / "Detail/visual.json", value)
            visual(container, "Observed", "tableEx", (30, 431, 1210, 252), {"Values": [
                field("ObservedDescriptive", col) for col in types["ObservedDescriptive"]]}, title="Private observed extract in source scale")
        elif extra:
            visual(container, "Supporting", "tableEx", (30, 459, 1210, 224),
                   {"Values": [field("F_" + extra, col) for col in COLUMNS[extra].split()]}, title=extra.upper() + " detail")
    json_file(p / "pages.json", {"$schema": f"{SCHEMA}/pagesMetadata/1.0.0/schema.json",
                                 "pageOrder": ordering, "activePageName": ordering[0]})
    json_file(project / "model_contract.json", {
        "dimensions": DIMENSIONS, "columns": types, "many_to_one": links, "fact_grains": GRAINS,
        "measures": {key: {"table": row[0], "dax": row[1], "format": row[2]} for key, row in declared.items()},
        "observed_disconnected": observed is not None,
    })
    return validate(project)


def configure_expression(project, root):
    path = project / (NAME + ".SemanticModel") / "definition/expressions.tmdl"
    value = str(root).replace('"', '""').replace("#", "#(#)")
    text(path, f'expression DataRoot = "{value}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n')


def validate(project):
    contract = read_json(project / "model_contract.json")
    shape = {
        "type": "object", "required": ["$schema", "name", "position", "visual"],
        "properties": {
            "$schema": {"const": f"{SCHEMA}/visualContainer/1.7.0/schema.json"},
            "name": {"type": "string"},
            "position": {"type": "object", "required": ["x", "y", "width", "height", "z", "tabOrder"],
                         "additionalProperties": {"type": "number"}},
            "visual": {"type": "object", "required": ["visualType"], "properties": {
                "visualType": {"enum": ["textbox", "slicer", "card", "tableEx", "lineChart"]},
            }},
        },
    }
    report = project / (NAME + ".Report")
    model = project / (NAME + ".SemanticModel")
    pages = report / "definition/pages"
    definitions = read_json(pages / "pages.json")
    if (len(set(definitions["pageOrder"])) != 12 or definitions["activePageName"] not in definitions["pageOrder"]
            or read_json(report / "definition.pbir")["datasetReference"]["byPath"]["path"] != "../" + model.name):
        raise ValueError("Invalid navigation or semantic model reference")
    relationships = (model / "definition/relationships.tmdl").read_text(encoding="utf-8")
    if "bothDirections" in relationships or relationships.count("relationship ") != len(contract["many_to_one"]):
        raise ValueError("Unexpected relation cardinality or direction")
    for table, columns_ in contract["columns"].items():
        tmdl = (model / "definition/tables" / f"{table}.tmdl").read_text(encoding="utf-8")
        if f'DataRoot & "\\{table}.csv"' not in tmdl:
            raise ValueError("Broken Power Query path")
        with (project / "Data" / f"{table}.csv").open(encoding="utf-8", newline="") as handle:
            if set(next(csv.reader(handle))) != set(columns_):
                raise ValueError("Broken Power Query column mapping")
    for name, item in contract["measures"].items():
        tmdl = (model / "definition/tables" / f"{item['table']}.tmdl").read_text(encoding="utf-8")
        if f"measure '{name}' = {item['dax']}" not in tmdl:
            raise ValueError("Missing TMDL measure")
        for entity, column in re.findall(r"(\w+)\[(\w+)\]", item["dax"]):
            if column not in contract["columns"].get(entity, {}):
                raise ValueError("Unresolved DAX field")
    count = 0
    for page in definitions["pageOrder"]:
        metadata = read_json(pages / page / "page.json")
        if (metadata["name"], metadata["width"], metadata["height"]) != (page, 1280, 720):
            raise ValueError("Invalid page schema or canvas")
        boxes = []
        for path in (pages / page / "visuals").glob("*/visual.json"):
            value = read_json(path)
            validate_json(value, shape)
            if value["$schema"] != f"{SCHEMA}/visualContainer/1.7.0/schema.json" or value["name"] != path.parent.name:
                raise ValueError("Invalid PBIR visual identity")
            position = value["position"]
            x, y, w, h = (position[key] for key in ("x", "y", "width", "height"))
            if min(x, y) < 0 or min(w, h) <= 0 or x+w > 1280 or y+h > 720 or any(
                a < x+w and x < a+c and b < y+h and y < b+d for a, b, c, d in boxes
            ):
                raise ValueError("Visual layout overlaps or clips the canvas")
            boxes.append((x, y, w, h))
            for binding in value["visual"].get("query", {}).get("queryState", {}).values():
                for projection in binding["projections"]:
                    kind, ref = next(iter(projection["field"].items()))
                    entity = ref["Expression"]["SourceRef"]["Entity"]
                    key = ref["Property"]
                    if (kind == "Measure" and contract["measures"].get(key, {}).get("table") != entity
                            or kind == "Column" and key not in contract["columns"].get(entity, {})):
                        raise ValueError("Broken visual field reference")
            count += 1
    return {"pages": 12, "visuals": count, "relationships": len(contract["many_to_one"]), "measures": len(contract["measures"])}
