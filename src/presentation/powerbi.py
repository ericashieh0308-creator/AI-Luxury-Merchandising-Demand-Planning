"""Generate a PBIP project with PBIR visuals and a TMDL import model."""

import csv
from pathlib import Path
from hashlib import sha256
from datetime import date
from decimal import Decimal
from math import isfinite
import re
from uuid import NAMESPACE_URL, uuid5


from src.forecasting.experiment import json_file
from src.forecasting.snapshot import read_json
from src.data.pipeline import digest
from src.presentation.data import SPECS, columns
from src.presentation.pbip_schema import EDITOR, PAGE, PAGES as PAGES_SCHEMA, PBIP, PBIR, PBISM, REPORT, THEME, VERSION, VISUAL, SCHEMA_DIR, validate_file
from src.presentation.design import CHAMPAGNE, ESPRESSO, IVORY, SAGE, WHITE

NAME = "Luxury_Merchandising"
PROJECT_FORMAT = "PBIP-1.0-PBIR-4.0-Enhanced-2.0.0-TMDL-4.0"
PORTABLE_ROOT = "C:\\PlanningDemo\\Data"
TYPES = {"s": ("string", "type text"), "i": ("int64", "Int64.Type"),
         "n": ("double", "type number"), "b": ("boolean", "type logical"),
         "d": ("dateTime", "type date")}
DIMENSIONS = {"Product": {"sku": "s", "category": "s"}, "Store": {"store": "s"},
              "Scenario": {"scenario": "s"}, "Policy": {"policy": "s"}, "Calendar": {"day": "d"}}
MODEL_DIMENSIONS = DIMENSIONS | {"ForecastHorizon": {"horizon_weeks": "i"}}
RATIOS = {"fill_rate", "cycle_service_level", "budget_utilization", "gross_margin", "wape",
          "interval_coverage", "zero_sales_frequency", "positive_sales_frequency", "category_contribution", "sell_through", "delta_vs_base_fill_rate"}
HEADINGS = {"sku": "SKU", "series_key": "SKU", "abc": "Value class", "xyz": "Variability class",
            "mae": "MAE", "rmse": "RMSE", "wape": "WAPE", "mase": "MASE",
            "mae_fva_vs_naive": "MAE gain vs. naive", "bias": "Signed bias",
            "cogs_usd": "COGS (USD)", "simulated_revenue_usd": "Modeled revenue (USD)",
            "working_capital_inventory_proxy_usd": "Inventory investment (USD)",
            "prediction": "Forecast units", "actual": "Historical units", "lower": "Lower bound",
            "upper": "Upper bound", "parsed_amount_source_units": "Amount (source units)",
            "horizon_weeks": "Horizon (weeks)", "week_start": "Week starting", "day": "Date",
            "day_key": "Date", "scenario_label": "Scenario", "policy_label": "Policy",
            "adi": "Average demand interval", "cv2": "Squared coefficient of variation",
            "source_reference": "Evidence file", "net_sales_or_cogs_usd": "Sales or COGS (USD)"}
POLICY_LABELS = {"baseline": "Baseline", "forecast": "Forecast-driven", "optimized": "Optimized"}


def money_fields(fields):
    return {key: key.removesuffix("_cents") + "_usd" for key in fields if key.endswith("_cents")}


def display_fields(rows, fields):
    for source, target in money_fields(fields).items():
        fields[target] = "n"
        for row in rows:
            value = row[source]
            row[target] = None if value is None else Decimal(str(value)) / 100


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
        types[name] = dict(spec)
        field = next(iter(spec))
        tables[name] = [{field: item} | ({"category": categories.get(item, "Unclassified")} if name == "Product" else {})
                        for item in sorted(values[name])]
    types["Policy"]["policy_label"] = "s"
    for row in tables["Policy"]:
        row["policy_label"] = POLICY_LABELS[row["policy"]]
    types["ForecastHorizon"] = MODEL_DIMENSIONS["ForecastHorizon"]
    horizon_tables = [name for name, fields in types.items() if name.startswith("F_") and "horizon_weeks" in fields]
    horizons = {row["horizon_weeks"] for name in horizon_tables for row in tables[name]}
    tables["ForecastHorizon"] = [{"horizon_weeks": item} for item in sorted(horizons)]
    links.extend((name, "horizon_weeks", "ForecastHorizon", "horizon_weeks") for name in horizon_tables)
    if observed is not None:
        types["ObservedDescriptive"] = {
            "domain": "s", "level": "s", "entity_key": "s", "store_key": "s", "currency": "s",
            "records": "i", "parsed_amount_x10000_source_scale": "i", "limitation": "s",
        }
        tables["ObservedDescriptive"] = [{k: row.get(k) for k in types["ObservedDescriptive"]} for row in observed]
        types["ObservedDescriptive"]["parsed_amount_source_units"] = "n"
        for row in tables["ObservedDescriptive"]:
            amount = row["parsed_amount_x10000_source_scale"]
            row["parsed_amount_source_units"] = None if amount is None else Decimal(amount) / 10000
    for name, fields in types.items():
        display_fields(tables[name], fields)
        if "scenario" in fields:
            fields["scenario_label"] = "s"
            for row in tables[name]:
                scenario = row["scenario"]
                row["scenario_label"] = scenario.replace("_", " ").capitalize() if scenario else None
        if name.startswith("F_") and "policy" in fields:
            fields["policy_label"] = "s"
            for row in tables[name]:
                row["policy_label"] = POLICY_LABELS[row["policy"]]
        if name == "F_finance":
            fields["quarter"] = "s"
            for row in tables[name]:
                year, month = row["period"].split("-")
                row["quarter"] = f"{year} Q{(int(month) - 1) // 3 + 1}"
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
    names = ", ".join('"' + name + '"' for name in types)
    for name_col, kind in types.items():
        native, m_type = TYPES[kind]
        content.extend(("", f"\tcolumn {name_col}", f"\t\tdataType: {native}",
                        "\t\tsummarizeBy: none", f"\t\tsourceColumn: {name_col}"))
        fmt = column_format(name_col, kind)
        if fmt:
            content.append(f"\t\tformatString: {fmt}")
        if name_col.endswith("_cents") or name_col == "parsed_amount_x10000_source_scale":
            content.append("\t\tisHidden")
        transforms.append('{"' + name_col + '", ' + m_type + '}')
    content.extend(("", f"\tpartition {name} = m", "\t\tmode: import", "\t\tsource =",
                    "\t\t\t\tlet",
                    f'\t\t\t\t    Source = Csv.Document(File.Contents(DataRoot & "\\{name}.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),',
                    "\t\t\t\t    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),",
                    '\t\t\t\t    Blanks = Table.ReplaceValue(Headers, "", null, Replacer.ReplaceValue, {' + names + '}),',
                    '\t\t\t\t    Typed = Table.TransformColumnTypes(Blanks, {' + ", ".join(transforms) + '}, "en-US")',
                    "\t\t\t\tin", "\t\t\t\t    Typed", ""))
    return "\n".join(content)


def column_format(column, kind):
    if column.endswith("_usd"):
        return "$#,0.00;($#,0.00);$0.00"
    if column in RATIOS:
        return "0.0%"
    return {"d": "mmm d, yyyy", "i": "#,0", "n": "#,0.00##"}.get(kind)


def field(table, prop, measure=False, aggregate=None):
    heading = prop if measure else HEADINGS.get(prop, prop.removesuffix("_usd").replace("_", " ").capitalize())
    if prop.endswith("_usd") and prop not in HEADINGS:
        heading += " (USD)"
    expression = {"Measure" if measure else "Column": {
        "Expression": {"SourceRef": {"Entity": table}}, "Property": prop}}
    query = f"{table}.{prop}"
    if aggregate:
        name, code = {"sum": ("Sum", 0), "average": ("Avg", 1), "count": ("CountNonNull", 5)}[aggregate]
        expression = {"Aggregation": {"Expression": expression, "Function": code}}
        query = f"{name}({query})"
    return {"field": expression, "queryRef": query, "nativeQueryRef": heading, "displayName": heading}


def literal(value):
    return {"expr": {"Literal": {"Value": value}}}


def quoted(value):
    return "'" + value.replace("'", "''") + "'"


def categorical_filters(table, filters):
    return {"filters": [
        {"name": f"Scope{idx}", "field": field(table, column)["field"], "type": "Categorical",
         "howCreated": "User", "filter": {"Version": 2, "From": [{"Name": "f", "Entity": table, "Type": 0}],
           "Where": [{"Condition": {"In": {"Expressions": [{"Column": {
               "Expression": {"SourceRef": {"Source": "f"}}, "Property": column}}],
               "Values": [[{"Literal": {"Value": f"{item}L" if isinstance(item, int) else quoted(item)}}]
                          for item in values]}}}]}}
        for idx, (column, values) in enumerate(filters.items(), 1)
    ]}


def visual(path, name, role, rectangle, bindings=None, title=None, paragraph=None, scope=None, sort=None):
    (path / name).mkdir(parents=True, exist_ok=True)
    x, y, w, h = rectangle
    box = {"visualType": role, "drillFilterOtherVisuals": role not in {"textbox", "card"}}
    if bindings:
        box["query"] = {"queryState": {key: {"projections": refs} for key, refs in bindings.items()}}
    if sort:
        projection, direction = sort
        box["query"]["sortDefinition"] = {"sort": [{"field": projection["field"], "direction": direction}],
                                          "isDefaultSort": False}
    if title:
        box["visualContainerObjects"] = {"title": [{"properties": {
            "show": literal("true"), "text": literal(quoted(title)),
            "fontSize": literal("14D" if role in {"card", "slicer"} else "16D"),
        }}]}
    if paragraph:
        value, size = paragraph
        style = {"fontSize": f"{size}pt", "fontFamily": "Segoe UI", "color": ESPRESSO}
        if name == "Heading":
            style["fontWeight"] = "bold"
        box["objects"] = {"general": [{"properties": {"paragraphs": [{"textRuns": [
            {"value": value, "textStyle": style}]}]}}]}
    if role == "slicer":
        box["objects"] = {"data": [{"properties": {"mode": literal("'Dropdown'")}}],
                          "header": [{"properties": {"show": literal("false")}}]}
    if role == "card":
        box["objects"] = {"labels": [{"properties": {"fontSize": literal("34D"),
                                                      "labelDisplayUnits": literal("1D")}}],
                          "categoryLabels": [{"properties": {"show": literal("false")}}]}
    json_file(path / name / "visual.json", {
        "$schema": VISUAL, "name": name,
        "position": {"x": x, "y": y, "width": w, "height": h, "z": y*10+x, "tabOrder": y*10+x},
        "visual": box,
        **({"filterConfig": categorical_filters(*scope)} if scope else {}),
    })


DASHBOARD_PAGES = (
    ("Executive Overview", "SIMULATED   |   Base holdout policies use matched demand. Margin and investment use the optimized base plan."),
    ("Sales and Assortment", "SIMULATED   |   Base planning revenue and assortment mix. Any private observed extract is shown separately."),
    ("ABC-XYZ Segmentation", "SIMULATED   |   Base planning assortment by commercial value and demand variability."),
    ("Demand Forecasting", "SYNTHETIC FORECAST   |   Holdout actuals are synthetic historical observations. Intervals use development residuals."),
    ("Forecast Performance", "SYNTHETIC HOLDOUT   |   Select a horizon. Blank metrics are unavailable. The leaderboard uses development folds."),
    ("Inventory Health", "SIMULATED   |   Potential stockouts are modeled risks. Coverage may be unavailable at the end of the horizon."),
    ("Replenishment Planning", "SIMULATED   |   Compare modeled inventory position and reorder thresholds. Purchasing requires human approval."),
    ("Purchasing Optimization", "SIMULATED   |   Weekly solver evidence uses the base plan. Policy results use matched base holdout demand."),
    ("Financial Planning and Open-to-Buy", "SIMULATED USD   |   Base plan. Quarter totals sum available months. Inventory investment is a period-end balance."),
    ("Scenario and Sensitivity Analysis", "SIMULATED   |   Scenario outcomes and one-at-a-time sensitivities are conditional on planning assumptions."),
    ("Management Actions and Planning Copilot", "SIMULATED   |   Review the evidence, assign ownership, and obtain approval before making purchasing decisions."),
    ("Data Quality and Governance", "GOVERNANCE   |   Readiness and publication restrictions apply across the portfolio."),
)

BINDING_ROLES = {
    "textbox": (set(), set()), "slicer": ({"Values"}, set()), "card": ({"Values"}, set()),
    "tableEx": ({"Values"}, set()), "lineChart": ({"Category", "Y"}, {"Series"}),
    "clusteredBarChart": ({"Category", "Y"}, {"Series"}),
    "clusteredColumnChart": ({"Category", "Y"}, {"Series"}),
    "pivotTable": ({"Rows", "Columns", "Values"}, set()),
}
LEFT, RIGHT = (24, 624), (660, 596)
BASE_PLAN = {"scenario": ("base",), "evaluation": ("planning",), "policy": ("optimized",)}
BASE_HOLDOUT = {"scenario": ("base",), "evaluation": ("holdout",)}


def render_page(path, index, bundle, observed, declared):
    def detail(name, table, fields, title, pos=(24, 437, 1232, 259), scope=None, order=None):
        refs = [field(table, column) for column in fields.split()]
        visual(path, name, "tableEx", pos, {"Values": refs}, title=title,
               scope=(table, scope) if scope else None,
               sort=(field(table, order), "Ascending") if order else None)

    def chart(name, table, category, metrics, title, side=LEFT, *, row=(176, 247),
              role="clusteredBarChart", scope=None, order=None, series=None):
        x, width = side
        y, height = row
        cat = field(table, category)
        values = [field(table, column, aggregate=operator) for column, operator in metrics]
        bindings = {"Category": [cat], "Y": values}
        if series:
            bindings["Series"] = [field(table, series)]
        visual(path, name, role, (x, y, width, height), bindings, title=title,
               scope=(table, scope) if scope else None,
               sort=(values[0], "Descending") if order == "value" else (cat, "Ascending"))

    def slicer(name, table, column, title, x=24):
        visual(path, name, "slicer", (x, 110, 244, 62), {"Values": [field(table, column)]}, title=title)

    def note(name, message, pos, size=14):
        visual(path, name, "textbox", pos, paragraph=(message, size))

    if index == 1:
        cards = (("Optimized Holdout Fill Rate", "Optimized fill rate"),
                 ("Optimized Holdout Cost", "Optimized cost"),
                 ("Modeled Gross Margin", "Plan gross margin"),
                 ("Ending Investment", "Ending investment"))
        for i, (measure, label) in enumerate(cards):
            visual(path, f"Metric{i+1}", "card", (24 + i*311, 111, 299, 110),
                   {"Values": [field(declared[measure][0], measure, True)]}, title=label)
        t = "F_policy"
        chart("Service", t, "policy_label", [("fill_rate", "average")], "Holdout fill rate by policy",
              row=(233, 222), scope=BASE_HOLDOUT)
        chart("Cost", t, "policy_label", [("total_relevant_cost_usd", "sum")], "Holdout relevant cost by policy",
              RIGHT, row=(233, 222), scope=BASE_HOLDOUT)
        detail("Detail", t, "policy_label demand_units sold_units fill_rate total_relevant_cost_usd",
               "Matched holdout evidence", (24, 468, 744, 228), BASE_HOLDOUT)
        policies = {r["policy"]: r for r in bundle["tables"]["policy"]
                    if r["evaluation"] == "holdout" and r["scenario"] == "base"}
        tie = all(policies["forecast"][k] == policies["optimized"][k]
                  for k in ("fill_rate", "total_relevant_cost_cents"))
        insight = ("Forecast-driven and optimized policies tie on fill rate and relevant cost."
                   if tie else "Compare the forecast-driven and optimized results on both service and cost.")
        note("Decision", insight + " Review the forward inventory commitment before releasing orders.",
             (786, 477, 470, 174), 16)
    elif index in {2, 3}:
        t = "F_assortment"
        slicer("CategoryFilter", "Product", "category", "Product category")
        if index == 2:
            chart("CategoryMix", t, "category", [("simulated_revenue_usd", "sum")], "Modeled revenue by category",
                  scope=BASE_PLAN, order="value")
            chart("ProductContribution", t, "sku", [("simulated_revenue_usd", "sum")], "Modeled revenue by SKU",
                  RIGHT, scope=BASE_PLAN, order="value")
        else:
            visual(path, "SegmentationMatrix", "pivotTable", (24, 176, 624, 247), {
                "Rows": [field(t, "abc")], "Columns": [field(t, "xyz")],
                "Values": [field(t, "sku", aggregate="count")]},
                title="SKU-store records by value and variability", scope=(t, BASE_PLAN))
            chart("SegmentValue", t, "segment", [("simulated_revenue_usd", "sum")], "Modeled revenue by segment",
                  RIGHT, scope=BASE_PLAN, order="value")
        detail("Detail", t, "sku category simulated_revenue_usd category_contribution"
               if index == 2 else "sku segment lifecycle priority recommendation",
               "Assortment evidence" if index == 2 else "Segment actions",
               (24, 437, 1232, 101 if observed is not None and index == 2 else 259), BASE_PLAN)
        if index == 2 and observed is not None:
            detail("Observed", "ObservedDescriptive", "domain level entity_key currency records parsed_amount_source_units limitation",
                   "Private observed amounts in source units", (24, 550, 1232, 146))
    elif index in {4, 5}:
        t = "F_forecast" if index == 4 else "F_accuracy"
        slicer("Horizon", "ForecastHorizon", "horizon_weeks", "Horizon (weeks)")
        slicer("ProductFilter", "Product", "sku", "SKU", 282)
        slicer("StoreFilter", "Store", "store", "Store", 540)
        # Series is keyed by horizon so overlapping windows never sum across horizons.
        if index == 4:
            chart("Historical", "F_holdout", "day_key", [("actual", "sum")],
                  "Synthetic historical demand by horizon", role="lineChart", series="horizon_weeks")
            chart("Trajectory", t, "day_key", [("prediction", "sum")],
                  "Forward synthetic demand by horizon", RIGHT, role="lineChart", series="horizon_weeks")
            detail("Detail", t, "series_key store_key horizon_weeks day_key model prediction lower upper interval_status",
                   "Weekly forecast and intervals by SKU and store", order="day_key")
        else:
            detail("Holdout", "F_holdout", "series_key store_key horizon_weeks day_key actual prediction naive_prediction",
                   "Independent holdout and naive benchmark", (24, 176, 624, 247), order="day_key")
            detail("Leaderboard", "F_leaderboard", "series_key horizon_weeks model mae wape selection_origins selected",
                   "Development leaderboard (lower MAE ranks first)", (660, 176, 596, 247), order="mae")
            detail("Detail", t, "series_key store_key horizon_weeks model wape mae rmse bias mase interval_coverage mae_fva_vs_naive",
                   "Independent holdout diagnostics by SKU and store")
    elif index == 6:
        t = "F_inventory"
        slicer("ScenarioFilter", "Scenario", "scenario_label", "Scenario")
        slicer("ProductFilter", "Product", "sku", "SKU", 282)
        slicer("StoreFilter", "Store", "store", "Store", 540)
        scope = {"policy": ("optimized",)}
        detail("Coverage", t, "scenario_label sku day_key ending_units weeks_of_supply days_of_inventory health_status",
               "Weekly inventory coverage", (24, 176, 624, 247), scope, "day_key")
        detail("Detail", "F_risk", "scenario_label sku store day_key potential_stockout excess_inventory_usd weeks_of_supply",
               "Stockout and excess exposure by SKU and week", (660, 176, 596, 520), scope, "day_key")
        note("Interpretation", "Prioritize weeks with a stockout flag or material excess. Review source timing before labeling aged stock. Verified inventory aging is unavailable in this extract.",
             (24, 450, 624, 171), 16)
    elif index == 7:
        t = "F_replenishment"
        slicer("ScenarioFilter", "Scenario", "scenario_label", "Scenario")
        slicer("ProductFilter", "Product", "sku", "SKU", 282)
        slicer("PolicyFilter", "Policy", "policy_label", "Policy", 540)
        detail("Thresholds", t, "scenario_label policy_label sku day_key inventory_position_units reorder_point_units safety_stock_units",
               "Reorder thresholds and inventory position", (24, 184, 1232, 238), order="day_key")
        detail("Detail", t, "scenario_label policy_label sku store day_key requested_units recommended_order_units order_cost_usd review_status",
               "Proposed purchases and review status", order="day_key")
    elif index == 8:
        chart("Spend", "F_optimizer", "day_key", [("budget_usd", "sum"), ("purchase_usd", "sum")],
              "Weekly planned budget and spend", role="clusteredColumnChart", scope=BASE_PLAN)
        detail("PolicyComparison", "F_policy", "policy_label fill_rate total_relevant_cost_usd",
               "Matched base holdout trade-offs", (660, 176, 596, 247), BASE_HOLDOUT)
        detail("Detail", "F_optimizer", "day_key status feasible budget_usd purchase_usd budget_utilization unallocated_units binding_constraints",
               "Solver feasibility and operational constraints", (24, 437, 1232, 118), BASE_PLAN, "day_key")
        detail("Allocations", "F_allocation", "day_key sku store recommended_order_units order_cost_usd unallocated_units",
               "SKU allocations", (24, 565, 1232, 131), BASE_PLAN, "day_key")
    elif index == 9:
        t = "F_finance"
        amounts = [("simulated_revenue_usd", "sum"), ("cogs_usd", "sum"), ("gross_profit_usd", "sum")]
        chart("Monthly", t, "day_key", amounts, "Monthly P&L", row=(117, 219), role="clusteredColumnChart", scope=BASE_PLAN)
        chart("Quarterly", t, "quarter", amounts, "Quarterly P&L from available months",
              RIGHT, row=(117, 219), role="clusteredColumnChart", scope=BASE_PLAN)
        detail("Detail", t, "day_key simulated_revenue_usd cogs_usd gross_profit_usd gross_margin working_capital_inventory_proxy_usd",
               "Monthly margin and inventory investment", (24, 348, 1232, 147), BASE_PLAN, "day_key")
        detail("OpenToBuy", "F_otb", "day_key basis opening_usd net_sales_or_cogs_usd markdown_usd ending_usd opening_order_commitments_usd planned_receipts_usd open_to_buy_usd",
               "Open-to-buy bridge by month and valuation basis", (24, 507, 1232, 189), BASE_PLAN, "day_key")
    elif index == 10:
        chart("ScenarioMargin", "F_scenario", "scenario_label", [("gross_profit_usd", "sum")],
              "Modeled gross profit by scenario", row=(117, 308), scope={"evaluation": ("planning",)}, order="value")
        chart("SensitivityCost", "F_sensitivity", "scenario_label", [("delta_vs_base_total_relevant_cost_usd", "sum")],
              "Relevant cost change versus base", RIGHT, row=(117, 308), order="value")
        detail("Detail", "F_scenario", "scenario_label planning_revenue_usd gross_profit_usd gross_margin fill_rate working_capital_usd total_relevant_cost_usd",
               "Scenario financial and service trade-offs", (24, 437, 1232, 121), {"evaluation": ("planning",)})
        detail("Sensitivity", "F_sensitivity", "scenario_label delta_vs_base_gross_profit_usd delta_vs_base_fill_rate delta_vs_base_total_relevant_cost_usd",
               "Sensitivity versus base", (24, 569, 1232, 127))
    elif index == 11:
        slicer("SeverityFilter", "F_actions", "severity", "Severity")
        slicer("OwnerFilter", "F_actions", "suggested_owner", "Suggested owner", 282)
        detail("Detail", "F_actions", "priority severity sku description suggested_owner recommended_action review_status financial_exposure_usd source_reference",
               "Prioritized management action register", (24, 185, 1232, 341), order="priority")
        evidence = bundle["copilot"]["answers"]["replenishment"]
        note("Copilot", "\n\n".join((evidence["answer"], evidence["recommended_action"],
              "Evidence: " + ", ".join(evidence["references"]))), (24, 540, 1232, 148), 15)
    else:
        note("Readiness", "Forecast readiness\n\nThe published forecasting experiments and holdout results use synthetic inputs. This report contains no production-ready observed forecasts. Observed sales can be intermittent and cannot be assumed to represent unconstrained demand.",
             (24, 123, 624, 228), 17)
        note("Limitations", "Source limitations\n\nThe Extended Retail CSV was selected for local analysis. Its discrepancy with the Parquet file remains unresolved. Currency, inventory timing, return policy, and discount semantics remain subject to verification.",
             (660, 123, 596, 228), 17)
        note("Publication", "Publication and approval\n\nThe public report uses approved synthetic data. Private third-party descriptive extracts stay local and disconnected. Financial and optimization outputs rely on assumptions. Operational recommendations require human approval.",
             (24, 366, 624, 225), 17)
        detail("Detail", "F_patterns", "series_key horizon_weeks pattern adi cv2 zero_sales_frequency positive_sales_frequency",
               "Synthetic demand diagnostics", (660, 366, 596, 330))


def report_theme():
    def fill(color):
        return {"solid": {"color": color}}

    table_style = {"grid": [{"gridVertical": False, "rowPadding": 5, "textSize": 12}],
                   "columnHeaders": [{"backColor": fill(IVORY), "fontColor": fill(ESPRESSO),
                                      "fontFamily": "Segoe UI", "fontSize": 12, "bold": True, "wordWrap": True}],
                   "values": [{"fontSize": 12, "fontFamily": "Segoe UI", "wordWrap": True}]}
    axis_style = [{"fontSize": 11, "fontFamily": "Segoe UI", "labelColor": fill(ESPRESSO)}]
    chart_style = {"categoryAxis": axis_style, "valueAxis": axis_style,
                   "legend": [{"fontSize": 11, "fontFamily": "Segoe UI", "labelColor": fill(ESPRESSO)}]}
    styles = {
        "page": {"background": [{"color": fill(IVORY), "transparency": 0}]},
        "tableEx": table_style,
        "pivotTable": table_style | {"rowHeaders": [{"fontSize": 12, "fontFamily": "Segoe UI"}]},
        "slicer": {"items": [{"textSize": 12, "fontFamily": "Segoe UI", "fontColor": fill(ESPRESSO),
                              "background": fill(WHITE)}]},
        **{chart: chart_style for chart in ("lineChart", "clusteredColumnChart", "clusteredBarChart")},
    }
    terracotta = "#9D4F40"
    return {
        "name": "Ivory and Champagne", "dataColors": [SAGE, CHAMPAGNE, terracotta, ESPRESSO],
        "background": WHITE, "foreground": ESPRESSO, "tableAccent": SAGE,
        "good": SAGE, "bad": terracotta, "neutral": CHAMPAGNE,
        "textClasses": {"title": {"fontSize": 16, "fontFace": "Segoe UI", "color": ESPRESSO},
                        "label": {"fontSize": 12, "fontFace": "Segoe UI", "color": ESPRESSO},
                        "callout": {"fontSize": 34, "fontFace": "Segoe UI", "color": ESPRESSO}},
        "visualStyles": {visual_type: {"*": properties} for visual_type, properties in styles.items()},
    }


def build(project, bundle, observed=None):
    model = project / (NAME + ".SemanticModel")
    report = project / (NAME + ".Report")
    for path in (model / "definition/tables", report / "definition/pages", project / "Data"):
        path.mkdir(parents=True, exist_ok=True)
    tables, types, links = normalize(bundle, observed)
    declared = measures()
    json_file(project / (NAME + ".pbip"), {"$schema": PBIP, "version": "1.0", "artifacts": [{"report": {"path": report.name}}],
                                          "settings": {"enableAutoRecovery": True}})
    json_file(model / "definition.pbism", {"$schema": PBISM, "version": "4.0", "settings": {}})
    (model / ".pbi").mkdir()
    json_file(model / ".pbi/editorSettings.json", EDITOR_SETTINGS)
    json_file(report / "definition.pbir", {"$schema": PBIR, "version": "4.0", "datasetReference": {"byPath": {"path": "../" + model.name}}})
    definition = model / "definition"
    text(definition / "database.tmdl", DATABASE_TMDL)
    text(definition / "model.tmdl", model_tmdl(tables))
    configure_expression(project, PORTABLE_ROOT)
    text(definition / "relationships.tmdl", relationship_tmdl(links))
    for name, data in tables.items():
        text(definition / "tables" / f"{name}.tmdl", table_tmdl(name, types[name], declared))
        with (project / "Data" / f"{name}.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=types[name])
            writer.writeheader()
            writer.writerows({key: str(value).lower() if type(value) is bool else value
                              for key, value in row.items()} for row in data)
    theme = report_theme()
    resources = report / "StaticResources/RegisteredResources"
    resources.mkdir(parents=True, exist_ok=True)
    json_file(resources / "IvoryChampagne.json", theme)
    json_file(project / "IvoryChampagne.json", theme)
    json_file(report / "definition/report.json", {
        "$schema": REPORT, "layoutOptimization": "None",
        "themeCollection": {"baseTheme": {"name": "CY24SU10", "reportVersionAtImport": "5.60", "type": "SharedResources"},
                            "customTheme": {"name": "IvoryChampagne.json", "reportVersionAtImport": "5.60", "type": "RegisteredResources"}},
        "resourcePackages": [{"name": "SharedResources", "type": "SharedResources", "items": [
            {"name": "CY24SU10", "path": "BaseThemes/CY24SU10.json", "type": "BaseTheme"}]},
            {"name": "RegisteredResources", "type": "RegisteredResources", "items": [
                {"name": "IvoryChampagne.json", "path": "IvoryChampagne.json", "type": "CustomTheme"}]}],
    })
    json_file(report / "definition/version.json", {"$schema": VERSION, "version": "2.0.0"})
    p = report / "definition/pages"
    ordering = []
    for index, (title, disclosure) in enumerate(DASHBOARD_PAGES, start=1):
        page = f"Page{index:02d}"
        ordering.append(page)
        directory = p / page
        directory.mkdir()
        json_file(directory / "page.json", {"$schema": PAGE, "name": page,
                  "displayName": f"{index:02d} {title}", "displayOption": "FitToPage",
                  "height": 720, "width": 1280})
        container = directory / "visuals"
        visual(container, "Heading", "textbox", (24, 14, 1232, 55), paragraph=(title, 28))
        visual(container, "Provenance", "textbox", (24, 70, 1232, 38), paragraph=(disclosure, 13))
        render_page(container, index, bundle, observed, declared)
    json_file(p / "pages.json", {"$schema": PAGES_SCHEMA,
                                 "pageOrder": ordering, "activePageName": ordering[0]})
    json_file(project / "model_contract.json", {
        "dimensions": MODEL_DIMENSIONS, "columns": types, "many_to_one": links, "fact_grains": GRAINS,
        "measures": {key: {"table": row[0], "dax": row[1], "format": row[2]} for key, row in declared.items()},
        "observed_disconnected": observed is not None, "project_format": PROJECT_FORMAT,
    })
    return validate(project)


EDITOR_SETTINGS = {"$schema": EDITOR, "autodetectRelationships": False,
                   "relationshipImportEnabled": False, "relationshipRefreshEnabled": False,
                   "typeDetectionEnabled": False}
DATABASE_TMDL = "database\n\tcompatibilityLevel: 1601\n"


def model_tmdl(tables):
    return ("model Model\n\tculture: en-US\n\tdefaultPowerBIDataSourceVersion: powerBI_V3\n"
            "\tsourceQueryCulture: en-US\n\n" + "".join(f"ref table {name}\n" for name in tables))


def relationship_tmdl(links):
    return "\n".join(
        f"relationship {uuid5(NAMESPACE_URL, '.'.join(link))}\n\tfromColumn: {link[0]}.{link[1]}\n"
        f"\ttoColumn: {link[2]}.{link[3]}\n" for link in links
    )


def data_root_expression(root):
    value = str(root).replace('"', '""').replace("#", "#(#)")
    return f'expression DataRoot = "{value}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n'


def configure_expression(project, root):
    text(project / (NAME + ".SemanticModel") / "definition/expressions.tmdl", data_root_expression(root))


def compatibility_fingerprint():
    schemas = sorted(path for path in SCHEMA_DIR.rglob("*") if path.suffix in {".json", ".gz"})
    return sha256((PROJECT_FORMAT + digest(Path(__file__)) +
                   "".join(digest(path) for path in schemas)).encode()).hexdigest()


def verify_theme(project, report, document):
    expected = {
        "SharedResources": ("CY24SU10", "BaseThemes/CY24SU10.json", "BaseTheme"),
        "RegisteredResources": ("IvoryChampagne.json", "IvoryChampagne.json", "CustomTheme"),
    }
    packages = {}
    for package in document["resourcePackages"]:
        if package["name"] != package["type"] or package["name"] in packages or package.get("disabled", False):
            raise ValueError("Invalid report theme resource package")
        packages[package["name"]] = [(item["name"], item["path"], item["type"]) for item in package["items"]]
    if packages != {key: [item] for key, item in expected.items()}:
        raise ValueError("Broken report theme resource registration")
    themes = document["themeCollection"]
    for kind, package in (("baseTheme", "SharedResources"), ("customTheme", "RegisteredResources")):
        if themes.get(kind) != {"name": expected[package][0], "type": package, "reportVersionAtImport": "5.60"}:
            raise ValueError("Incompatible report theme metadata")
    registered = report / "StaticResources/RegisteredResources/IvoryChampagne.json"
    external = validate_file(project / "IvoryChampagne.json", THEME)
    if validate_file(registered, THEME) != external:
        raise ValueError("Registered theme differs from the portable theme")


def verify_model(project, model, contract):
    definition = model / "definition"
    if validate_file(model / ".pbi/editorSettings.json", EDITOR) != EDITOR_SETTINGS:
        raise ValueError("Unexpected semantic model editor settings")
    columns = contract["columns"]
    links = contract["many_to_one"]
    declared = measures()
    if contract.get("project_format") != PROJECT_FORMAT:
        raise ValueError("Incompatible Power BI project format")
    if contract["measures"] != {key: {"table": row[0], "dax": row[1], "format": row[2]} for key, row in declared.items()}:
        raise ValueError("Power BI measure contract differs from the approved measures")
    expected = {
        "database.tmdl": DATABASE_TMDL, "model.tmdl": model_tmdl(columns),
        "relationships.tmdl": relationship_tmdl(links),
        **{f"tables/{name}.tmdl": table_tmdl(name, fields, declared) for name, fields in columns.items()},
    }
    actual_files = {path.relative_to(definition).as_posix() for path in definition.rglob("*") if path.is_file()}
    required = set(expected) | {"expressions.tmdl"}
    if actual_files != required:
        missing = sorted(required - actual_files)
        extra = sorted(actual_files - required)
        raise ValueError(f"TMDL definition file mismatch. Missing: {missing}. Unexpected: {extra}.")
    for path, template in expected.items():
        found = (definition / path).read_text(encoding="utf-8-sig")
        if found != template:
            raise ValueError(f"Unexpected TMDL syntax or properties in {path}")
    expression = (definition / "expressions.tmdl").read_text(encoding="utf-8-sig")
    if expression not in {data_root_expression(PORTABLE_ROOT), data_root_expression((project / "Data").resolve())}:
        raise ValueError("Power Query DataRoot does not reference the project's Data folder")
    expected_csv = {f"{name}.csv" for name in columns}
    if {path.name for path in (project / "Data").iterdir()} != expected_csv:
        raise ValueError("Power Query data files do not match the model allowlist")
    data = {}
    for name, fields in columns.items():
        with (project / "Data" / f"{name}.csv").open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames != list(fields):
                raise ValueError("Power Query column mapping or order is invalid")
            records = list(reader)
            for row in records:
                if set(row) != set(fields) or any(value is None for value in row.values()):
                    raise ValueError("Power Query CSV record width is invalid")
                for field, kind in fields.items():
                    value = row[field]
                    if not value or kind == "s":
                        continue
                    try:
                        if kind == "d":
                            date.fromisoformat(value)
                        elif kind == "i":
                            int(value)
                        elif kind == "n" and not isfinite(float(value)):
                            raise ValueError("Nonfinite number")
                        elif kind == "b" and value not in {"true", "false"}:
                            raise ValueError("Invalid logical value")
                    except ValueError as error:
                        raise ValueError(f"Power Query type check failed for {name}.{field}") from error
                conversions = [(source, target, 100) for source, target in money_fields(fields).items()]
                if name == "ObservedDescriptive":
                    conversions.append(("parsed_amount_x10000_source_scale", "parsed_amount_source_units", 10000))
                for source, target, scale in conversions:
                    if ((not row[source] and row[target]) or (row[source] and (
                        not row[target] or Decimal(row[target]) != Decimal(row[source]) / scale
                    ))):
                        raise ValueError(f"Incorrect financial display units in {name}.{target}")
            if name.startswith("F_"):
                grain = GRAINS[name[2:]].split()
                if len({tuple(row[field] for field in grain) for row in records}) != len(records):
                    raise ValueError("Power BI CSV contains duplicate fact keys")
            data[name] = records
    defaults = {"product_key": "Product", "store_key_dim": "Store", "scenario_key": "Scenario",
                "policy_key": "Policy", "day_key": "Calendar", "horizon_weeks": "ForecastHorizon"}
    required_links = {(table, field, dimension, next(iter(MODEL_DIMENSIONS[dimension])))
                      for table, fields in columns.items() if table.startswith("F_")
                      for field, dimension in defaults.items() if field in fields}
    if {tuple(link) for link in links} != required_links:
        raise ValueError("Power BI relationship set is incomplete or unexpected")
    for fact, fk, dimension, pk in links:
        if (not fact.startswith("F_") or dimension not in MODEL_DIMENSIONS or pk != next(iter(MODEL_DIMENSIONS[dimension]))
                or fk not in columns.get(fact, {})):
            raise ValueError("Invalid semantic model relationship")
        ids = {row[pk] for row in data[dimension]}
        if "" in ids or len(ids) != len(data[dimension]) or any(
            row[fk] and row[fk] not in ids for row in data[fact]
        ):
            raise ValueError("Power BI dimension keys or foreign keys are invalid")
    if len({tuple(link) for link in links}) != len(links):
        raise ValueError("Duplicate semantic model relationship")
    for _, dax, _ in declared.values():
        for entity, column in re.findall(r"(\w+)\[(\w+)\]", dax):
            if column not in columns.get(entity, {}):
                raise ValueError("Unresolved DAX field")
        measure_refs = re.findall(r"(?<![\w'])\[([^\]]+)\]", dax)
        if any(reference not in declared for reference in measure_refs):
            raise ValueError("Unresolved DAX measure")


def verify_visual_format(visual):
    role = visual["visualType"]
    object_keys = {"textbox": {"general"}, "slicer": {"data", "header"},
                   "card": {"labels", "categoryLabels"}}
    if role not in BINDING_ROLES or set(visual.get("objects", {})) != object_keys.get(role, set()):
        raise ValueError("Unsupported visual role or formatting properties")
    container = visual.get("visualContainerObjects", {})
    if set(container) != (set() if role == "textbox" else {"title"}):
        raise ValueError("Unsupported visual container labels")
    for title in container.get("title", []):
        if set(title["properties"]) != {"show", "text", "fontSize"}:
            raise ValueError("Unsupported visual title properties")
    if role == "card" and visual["objects"]["categoryLabels"] != [
        {"properties": {"show": literal("false")}}
    ]:
        raise ValueError("Duplicate KPI label")


def verify_visual_bindings(document, contract):
    visual = document["visual"]
    role = visual["visualType"]
    query = visual.get("query", {})
    bindings = query.get("queryState", {})
    required, optional = BINDING_ROLES[role]
    if not required <= set(bindings) <= required | optional or any(
        not group["projections"] for group in bindings.values()
    ):
        raise ValueError("Missing or incompatible visual query roles")

    def reference(expression):
        kind, ref = next(iter(expression.items()))
        operation = None
        if kind == "Aggregation":
            operation = ref["Function"]
            kind, ref = next(iter(ref["Expression"].items()))
        table = ref.get("Expression", {}).get("SourceRef", {}).get("Entity")
        prop = ref.get("Property")
        dtype = contract["columns"].get(table, {}).get(prop)
        if (kind == "Measure" and contract["measures"].get(prop, {}).get("table") == table
                and operation is None):
            return
        if kind != "Column" or dtype is None:
            raise ValueError("Broken visual field reference")
        if prop.endswith("_cents") or prop == "parsed_amount_x10000_source_scale":
            raise ValueError("Incorrect financial display units")
        if operation not in {None, 0, 1, 5} or operation in {0, 1} and dtype not in {"i", "n"}:
            raise ValueError("Invalid aggregation for visual field")

    projected = []
    for name, binding in bindings.items():
        for projection in binding["projections"]:
            expression = projection["field"]
            reference(expression)
            projected.append(expression)
            if name == "Y" and not {"Measure", "Aggregation"} & expression.keys():
                raise ValueError("Chart metric needs an explicit aggregation or measure")
    for order in query.get("sortDefinition", {}).get("sort", []):
        reference(order["field"])
        if order["field"] not in projected:
            raise ValueError("Visual sort field must be projected")
    filter_config = document.get("filterConfig", {})
    for item in filter_config.get("filters", []):
        expression = item["field"]
        reference(expression)
        ref = expression["Column"]
        table = ref["Expression"]["SourceRef"]["Entity"]
        rule = item.get("filter", {})
        conditions = rule.get("Where", [])
        condition = conditions[0].get("Condition", {}).get("In", {}) if len(conditions) == 1 else {}
        if rule.get("From") != [{"Name": "f", "Entity": table, "Type": 0}] or condition.get("Expressions") != [
            {"Column": {"Expression": {"SourceRef": {"Source": "f"}}, "Property": ref["Property"]}}
        ] or not condition.get("Values"):
            raise ValueError("Broken categorical filter reference")


def validate(project):
    contract = read_json(project / "model_contract.json")
    report = project / (NAME + ".Report")
    model = project / (NAME + ".SemanticModel")
    pages = report / "definition/pages"
    documents = [
        validate_file(project / (NAME + ".pbip"), PBIP),
        validate_file(report / "definition.pbir", PBIR),
        validate_file(model / "definition.pbism", PBISM),
        validate_file(report / "definition/version.json", VERSION),
    ]
    if [item["version"] for item in documents] != ["1.0", "4.0", "4.0", "2.0.0"]:
        raise ValueError("Incompatible PBIP, PBIR, or TMDL envelope versions")
    if (documents[0]["artifacts"] != [{"report": {"path": report.name}}]
            or documents[1]["datasetReference"] != {"byPath": {"path": "../" + model.name}}):
        raise ValueError("Invalid report or semantic model reference")
    report_definition = validate_file(report / "definition/report.json", REPORT)
    definitions = validate_file(pages / "pages.json", PAGES_SCHEMA)
    if (definitions["pageOrder"] != [f"Page{index:02d}" for index in range(1, 13)]
            or definitions["activePageName"] not in definitions["pageOrder"]):
        raise ValueError("Invalid navigation or page order")
    verify_theme(project, report, report_definition)
    verify_model(project, model, contract)
    if {path.name for path in pages.iterdir() if path.is_dir()} != set(definitions["pageOrder"]):
        raise ValueError("Report page folders do not match the navigation metadata")
    count = 0
    for page in definitions["pageOrder"]:
        metadata = validate_file(pages / page / "page.json", PAGE)
        if (metadata["name"], metadata["width"], metadata["height"]) != (page, 1280, 720):
            raise ValueError("Invalid page schema or canvas")
        boxes = []
        visual_dirs = list((pages / page / "visuals").iterdir())
        required = {"Heading", "Provenance", "Detail"}
        if page == "Page01":
            required |= {"Metric1", "Metric2", "Metric3", "Metric4", "Service", "Cost", "Decision"}
        if not required <= {item.name for item in visual_dirs}:
            raise ValueError("Report page is missing mandatory visuals")
        for folder in visual_dirs:
            path = folder / "visual.json"
            value = validate_file(path, VISUAL)
            if value["$schema"] != VISUAL or value["name"] != path.parent.name:
                raise ValueError("Invalid PBIR visual identity")
            visual_definition = value["visual"]
            role = visual_definition["visualType"]
            verify_visual_format(visual_definition)
            position = value["position"]
            x, y, w, h = (position[key] for key in ("x", "y", "width", "height"))
            if min(x, y) < 0 or min(w, h) <= 0 or x+w > 1280 or y+h > 720 or any(
                a < x+w and x < a+c and b < y+h and y < b+d for a, b, c, d in boxes
            ):
                raise ValueError("Visual layout overlaps or clips the canvas")
            boxes.append((x, y, w, h))
            if role == "card" and (w < 260 or h < 100):
                raise ValueError("KPI card container can clip its label or value")
            verify_visual_bindings(value, contract)
            if page == "Page01" and value["name"] in {"Service", "Cost", "Detail"} and value.get(
                "filterConfig"
            ) != categorical_filters("F_policy", BASE_HOLDOUT):
                raise ValueError("Executive policy comparison must use the matched base holdout")
            count += 1
    return {"pages": 12, "visuals": count, "relationships": len(contract["many_to_one"]),
            "measures": len(contract["measures"]), "official_schema_documents": count + 21,
            "project_format": PROJECT_FORMAT, "desktop_execution_verified": False}
