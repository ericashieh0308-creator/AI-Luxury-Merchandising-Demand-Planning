"""Build a native Excel model and verify formulas and cached default outputs."""

from datetime import datetime
from math import isclose
from statistics import fmean
import re

import openpyxl
import xlsxwriter

from src.presentation.design import CHAMPAGNE, ESPRESSO, IVORY, SAGE, SAND, TAUPE, WHITE, WORKSHEETS
from src.presentation.kpis import calculate, scope



def label(field):
    return field.removesuffix("_cents").replace("_", " ").title() + (" ($)" if field.endswith("_cents") else "")


def build(path, bundle, observed=None):
    tables = bundle["tables"]
    finance, policy, _, _, accuracy = scope(tables)
    finance = sorted(finance, key=lambda row: row["period"])
    values = calculate(tables)
    with xlsxwriter.Workbook(path, {"strings_to_formulas": False, "strings_to_urls": False}) as book:
        book.set_calc_mode("auto")
        book.set_properties({"title": "Luxury Merchandising Demand Planning", "author": "Retail Analytics",
                             "created": datetime(2025, 1, 1)})
        sheets = [book.add_worksheet(name) for name in WORKSHEETS]
        title = book.add_format({"font_name": "Georgia", "font_size": 24, "bold": True, "font_color": ESPRESSO})
        quiet = book.add_format({"font_color": TAUPE, "font_size": 10})
        header = book.add_format({"bg_color": ESPRESSO, "font_color": IVORY, "bold": True, "text_wrap": True})
        money = book.add_format({"num_format": '$#,##0.00;($#,##0.00);$0.00'})
        percent = book.add_format({"num_format": "0.0%"})
        numeric = book.add_format({"num_format": "0.00"})
        edit = book.add_format({"bg_color": SAND, "font_color": ESPRESSO, "num_format": "0.00"})
        live_money = book.add_format({"num_format": '$#,##0.00;($#,##0.00);$0.00', "font_color": SAGE})
        live_percent = book.add_format({"num_format": "0.0%", "font_color": SAGE})
        fmt_text = book.add_format({"text_wrap": True, "valign": "top"})
        for sheet, name in zip(sheets, WORKSHEETS, strict=True):
            sheet.hide_gridlines(2)
            sheet.set_tab_color(CHAMPAGNE)
            sheet.set_row(0, 38)
            sheet.merge_range("A1:H1", name[3:].replace("_", " "), title)
            provenance = "Private workbook. All worksheets are synthetic except the observed sales extract." if observed is not None else "Synthetic demonstration. Simulated planning and separately evaluated holdout results."
            sheet.write("A2", provenance, quiet)
            sheet.freeze_panes(4, 1)
            sheet.set_column("A:A", 25)
            sheet.set_column("B:Z", 19)

        def table(sheet, rows, name, top=3, keys=None):
            if keys is None:
                keys = list(rows[0]) if rows else []
            if not keys:
                return
            payload = []
            definitions = []
            for field in keys:
                kind = money if field.endswith("_cents") else percent if any(
                    token in field for token in ("_rate", "margin", "utilization", "contribution", "sell_through", "_coverage")
                ) and field not in {"lead_time_coverage_weeks"} else None
                definitions.append({"header": label(field), "format": kind, "header_format": header})
            for row in rows:
                payload.append([row.get(key) / 100 if key.endswith("_cents") and row.get(key) is not None
                                else row.get(key) for key in keys])
            sheet.add_table(top, 0, top+max(1, len(payload)), len(keys)-1, {
                "name": name, "style": "Table Style Medium 4", "columns": definitions, "data": payload,
            })
            for index, key in enumerate(keys):
                if key in {"description", "recommended_action", "limitation", "binding_constraints", "recommendation"}:
                    sheet.set_column(index, index, 48, fmt_text)

        notes = [
            "Read the executive dashboard for the holdout comparison and modeled finance outlook.",
            "Edit the three shaded assumption multipliers on worksheet 03 to revalue the fixed synthetic plan.",
            "Green formula cells recalculate in Excel. The default Python values are stored as formula caches.",
            "Volume, price and cost stress tests hold the purchasing schedule fixed. Optimize again in the Streamlit Scenario Simulator.",
            "Forecasts, risk flags, demand paths and optimal quantities are cached Phase 3-5 results.",
            "Monthly values use the week-start month. Holdout measurements and forward planning stay separate.",
            "An empty cell means unavailable. Potential stockouts are simulated flags.",
        ]
        for index, note in enumerate(notes, start=3):
            sheets[0].merge_range(index, 0, index, 8, note)
        for index, sheet in enumerate(sheets[1:], start=12):
            sheets[0].write_url(index, 0, f"internal:'{sheet.get_name()}'!A1", string=sheet.get_name()[3:].replace("_", " "))

        for index, (caption, name) in enumerate(zip(("Volume factor", "Selling price factor", "Cost factor"),
                                                     ("VolumeFactor", "PriceFactor", "CostFactor"), strict=True), start=4):
            sheets[2].write(index, 0, caption)
            sheets[2].write_number(index, 1, 1.0, edit)
            sheets[2].data_validation(index, 1, index, 1, {"validate": "decimal", "criteria": "between",
                                                           "minimum": 0.01, "maximum": 3.0,
                                                           "error_type": "stop", "error_message": "Enter a factor between 0.01 and 3."})
            book.define_name(name, f"='03_Planning_Assumptions'!$B${index+1}")
        sheets[2].write("A3", "Shaded inputs change financial valuation. Run the app to change orders or service outcomes.", quiet)
        table(sheets[3], bundle["assumptions"]["product"], "Products")
        table(sheets[4], tables["assortment"] if observed is None else observed, "SalesPerformance",
              keys=None if observed is None else ["domain", "level", "entity_key", "store_key", "records",
                                                 "parsed_amount_x10000_source_scale", "currency", "unit", "limitation"])
        for index, key in {
            5: "assortment", 6: "forecast", 7: "accuracy", 8: "inventory", 9: "risk", 10: "replenishment",
            11: "policy", 12: "optimizer", 13: "allocation", 15: "capital", 17: "scenario", 18: "sensitivity", 19: "actions",
        }.items():
            table(sheets[index], tables[key], f"Data{index+1}")

        pnl = sheets[16]
        headings = ["Month", "Fulfilled units", "Demand units", "Original revenue", "Original COGS", "Average cost stock",
                    "Ending investment", "Budget", "Purchases", "Revenue", "COGS", "Gross profit", "Margin",
                    "Turnover", "GMROI", "Inventory investment", "Budget variance", "Profit bridge"]
        pnl.add_table(3, 0, len(finance)+3, len(headings)-1, {"name": "LivePnl", "columns": [{"header": x, "header_format": header} for x in headings]})
        for index, row in enumerate(finance, start=4):
            r = index+1
            sales, cogs = row["simulated_revenue_cents"]/100, row["cogs_cents"]/100
            avg = row["average_inventory_at_cost_cents"]/100
            investment = row["working_capital_inventory_proxy_cents"]/100
            budget, spend = row["purchasing_budget_cents"]/100, row["simulated_purchase_cents"]/100
            pnl.write_row(index, 0, [row["period"], row["fulfilled_units"], row["simulated_demand_units"]])
            pnl.write_row(index, 3, [sales, cogs, avg, investment, budget, spend], money)
            formulas = [
                (f"=D{r}*VolumeFactor*PriceFactor", sales, live_money),
                (f"=E{r}*VolumeFactor*CostFactor", cogs, live_money),
                (f"=J{r}-K{r}", sales-cogs, live_money),
                (f'=IF(J{r}=0,"",L{r}/J{r})', (sales-cogs)/sales if sales else "", live_percent),
                (f'=IF(F{r}=0,"",K{r}/(F{r}*CostFactor))', cogs/avg if avg else "", numeric),
                (f'=IF(F{r}=0,"",L{r}/(F{r}*CostFactor))', (sales-cogs)/avg if avg else "", numeric),
                (f"=G{r}*CostFactor", investment, live_money),
                (f"=H{r}-I{r}*CostFactor", budget-spend, live_money),
                (f"=ROUND(J{r}-K{r}-L{r},8)", 0, numeric),
            ]
            for col, (formula, cached, style) in enumerate(formulas, start=9):
                pnl.write_formula(index, col, formula, style, cached)

        pnl.merge_range("T3:Z3", "Quarter totals use available months. Ending investment uses the last available month.", quiet)
        pnl.write_row("T4", ["Quarter", "Months covered", "Revenue", "COGS", "Gross profit",
                             "Gross margin", "Ending investment"], header)
        quarterly = {}
        for row_number, item in enumerate(finance, 5):
            year, month = item["period"].split("-")
            quarter = f"{year} Q{(int(month)-1)//3+1}"
            quarterly.setdefault(quarter, []).append((row_number, item))
        pnl.set_column("T:Z", 20)
        for line, (quarter, months) in enumerate(quarterly.items(), 5):
            first, last = months[0][0], months[-1][0]
            revenue = sum(item["simulated_revenue_cents"] for _, item in months)/100
            cost = sum(item["cogs_cents"] for _, item in months)/100
            pnl.write_row(f"T{line}", [quarter, len(months)])
            pnl.write_formula(f"V{line}", f"=SUM(J{first}:J{last})", live_money, revenue)
            pnl.write_formula(f"W{line}", f"=SUM(K{first}:K{last})", live_money, cost)
            pnl.write_formula(f"X{line}", f"=V{line}-W{line}", live_money, revenue-cost)
            pnl.write_formula(f"Y{line}", f'=IF(V{line}=0,"",X{line}/V{line})', live_percent,
                              (revenue-cost)/revenue if revenue else "")
            pnl.write_formula(f"Z{line}", f"=P{last}", live_money, months[-1][1]["working_capital_inventory_proxy_cents"]/100)

        otb_sheet = sheets[14]
        otb_live = [row for row in tables["otb"] if row["scenario"] == "base" and row["evaluation"] == "planning"
                    and row["policy"] == "optimized"]
        headings = ["Month", "Basis", "Opening", "Sales or COGS", "Markdown", "Ending", "Opening commitments",
                    "Modeled receipts", "Live open to buy", "Default open to buy", "Default audit"]
        otb_sheet.add_table(3, 0, 3+len(otb_live), 10, {"name": "LiveOtb", "columns": [{"header": x, "header_format": header} for x in headings]})
        for index, row in enumerate(otb_live, start=4):
            r = index+1
            otb_sheet.write_row(index, 0, [row["period"], row["basis"]])
            otb_sheet.write_row(index, 2, [row[key]/100 for key in ("opening_cents", "net_sales_or_cogs_cents",
                                                                  "markdown_cents", "ending_cents", "opening_order_commitments_cents")], money)
            factor = "CostFactor" if row["basis"] == "Cost value" else "PriceFactor"
            otb_sheet.write_formula(index, 7, f"=(F{r}+(D{r}+E{r})*VolumeFactor-C{r})*{factor}", live_money, row["planned_receipts_cents"]/100)
            otb_sheet.write_formula(index, 8, f"=H{r}-G{r}*{factor}", live_money, row["open_to_buy_cents"]/100)
            otb_sheet.write_number(index, 9, row["open_to_buy_cents"]/100, money)
            otb_sheet.write_formula(index, 10, f'=IF(AND(VolumeFactor=1,PriceFactor=1,CostFactor=1),ROUND(I{r}-J{r},8),"")', numeric, 0)

        # Cash and supply calculations deliberately preserve the scope of cached operational decisions.
        inv = sheets[8]
        inv.write("A3", "Weeks of supply is blank when projected demand or stock is unavailable.", quiet)
        first = next(row for row in tables["inventory"] if row["weeks_of_supply"] and row["ending_units"])
        inv.write("AA4", "Example stock units", header)
        inv.write("AB4", "Implied weekly demand", header)
        inv.write("AC4", "Formula weeks of supply", header)
        inv.write_number("AA5", first["ending_units"])
        remaining = [row["prediction"] for row in tables["forecast"] if row["horizon_weeks"] == 12
                     and (row["series_key"], row["store_key"]) == (first["sku"], first["store"])
                     and row["target_week"] > first["week_start"]]
        inv.write_number("AB5", fmean(remaining), numeric)
        if not isclose(first["ending_units"]/fmean(remaining), first["weeks_of_supply"]):
            raise ValueError("Forecast-based inventory supply example does not reconcile")
        inv.write_formula("AC5", '=IF(AB5=0,"",AA5/AB5)', numeric, first["weeks_of_supply"])
        # Approved synthetic base, optimized ledger for EXT-002 / DEMO-STORE.
        # The completed inventory_simulation_results.csv has 133 sales, 25 opening units and 108 receipts.
        sold, available = 133, 25 + 108
        sell = next(row for row in tables["assortment"] if row["scenario"] == "base"
                    and row["evaluation"] == "planning" and row["policy"] == "optimized"
                    and (row["sku"], row["store"]) == ("EXT-002", "DEMO-STORE"))
        if not isclose(sold/available, sell["sell_through"]):
            raise ValueError("Workbook sell-through ledger does not reconcile")
        sheets[5].write_row("T4", ["Sold units", "Opening stock plus receipts", "Formula sell-through"], header)
        sheets[5].write_row("T5", [sold, available])
        sheets[5].write_formula("V5", '=IF(U5=0,"",T5/U5)', percent, sold/available)

        scenarios = [row for row in tables["scenario"] if row["evaluation"] == "planning"]
        base = next(row["gross_profit_cents"] for row in scenarios if row["scenario"] == "base")/100
        scenario_sheet = sheets[17]
        scenario_sheet.write_row("T4", ["Scenario", "Modeled gross profit", "Base gross profit", "Formula difference"], header)
        for index, row in enumerate(scenarios, start=4):
            gross = row["gross_profit_cents"]/100
            scenario_sheet.write(index, 19, row["scenario"])
            scenario_sheet.write_number(index, 20, gross, money)
            scenario_sheet.write_number(index, 21, base, money)
            r = index+1
            scenario_sheet.write_formula(index, 22, f"=U{r}-V{r}", live_money, gross-base)

        dash = sheets[1]
        dash.write("A4", "Metric", header)
        dash.write("B4", "Value", header)
        dash.write("D4", "Policy", header)
        dash.write("E4", "Fill rate", header)
        dash.write("F4", "Relevant cost", header)
        for index, kind in enumerate(("baseline", "forecast", "optimized"), start=4):
            row = policy[kind]
            dash.write(index, 3, kind.title())
            dash.write_number(index, 4, row["fill_rate"], percent)
            dash.write_number(index, 5, row["total_relevant_cost_cents"]/100, money)
        names = {
            "revenue": "Modeled revenue", "cogs": "Modeled COGS", "gross_profit": "Modeled gross profit",
            "gross_margin": "Modeled gross margin", "fill_rate": "Optimized holdout fill rate",
            "relevant_cost": "Optimized holdout relevant cost", "investment": "Ending investment",
            "otb": "Monthly cost open-to-buy sum", "budget_utilization": "Planning budget utilization",
            "accuracy_mae": "12-week holdout MAE", "fill_delta": "Fill rate change versus baseline",
            "cost_delta": "Relevant cost change versus baseline",
        }
        last = 4+len(finance)
        pnl_name = "'17_Commercial_PnL'"
        otb_name = "'15_Open_to_Buy'"
        formulas = {
            "revenue": f"=SUM({pnl_name}!J5:J{last})", "cogs": f"=SUM({pnl_name}!K5:K{last})",
            "gross_profit": "=B5-B6", "gross_margin": '=IF(B5=0,"",B7/B5)',
            "fill_rate": "=E7", "relevant_cost": "=F7", "investment": f"={pnl_name}!P{last}",
            "otb": f'=SUMIF({otb_name}!B5:B{4+len(otb_live)},"Cost value",{otb_name}!I5:I{4+len(otb_live)})',
            "budget_utilization": f'=IF(SUM({pnl_name}!H5:H{last})=0,"",SUM({pnl_name}!I5:I{last})*CostFactor/SUM({pnl_name}!H5:H{last}))',
            "accuracy_mae": "=AVERAGE(J5:J6)", "fill_delta": "=E7-E5", "cost_delta": "=F7-F5",
        }
        dash.write_column("J5", [row["mae"] for row in accuracy])
        dash.set_column("J:J", None, None, {"hidden": True})
        for index, (key, caption) in enumerate(names.items(), start=4):
            dash.write(index, 0, caption)
            style = percent if key in {"gross_margin", "fill_rate", "budget_utilization", "fill_delta"} else numeric if key == "accuracy_mae" else money
            cached = values[key]
            if style == money and cached is not None:
                cached /= 100
            formula = f'=IF(COUNT(J5:J{4+len(accuracy)})=0,"",AVERAGE(J5:J{4+len(accuracy)}))' if key == "accuracy_mae" else formulas[key]
            dash.write_formula(index, 1, formula, style, cached if cached is not None else "")
        dash.set_column("A:A", 36)
        dash.conditional_format("B15:B16", {"type": "cell", "criteria": "<", "value": 0,
                                           "format": book.add_format({"bg_color": SAND, "bold": True})})
        chart = book.add_chart({"type": "column"})
        chart.add_series({"name": "Holdout fill rate", "categories": [dash.get_name(), 4, 3, 6, 3],
                          "values": [dash.get_name(), 4, 4, 6, 4], "fill": {"color": SAGE}})
        chart.set_title({"name": "Policy fill rate on matched holdout"})
        chart.set_y_axis({"num_format": "0%", "min": 0, "max": 1})
        chart.set_legend({"none": True})
        dash.insert_chart("D10", chart)
    return validate(path, values)


def validate(path, expected):
    workbook = openpyxl.load_workbook(path, data_only=False)
    cached = openpyxl.load_workbook(path, data_only=True, read_only=True)
    try:
        if tuple(workbook.sheetnames) != WORKSHEETS or not {"VolumeFactor", "PriceFactor", "CostFactor"} <= set(workbook.defined_names):
            raise ValueError("Workbook structure or named inputs failed validation")
        assumptions = workbook[WORKSHEETS[2]]
        if (len(assumptions.data_validations.dataValidation) != 3
                or any(assumptions[f"B{row}"].value != 1 for row in range(5, 8))
                or not workbook[WORKSHEETS[1]].conditional_formatting):
            raise ValueError("Workbook controls or default assumptions failed validation")
        formulas = 0
        for sheet in workbook:
            if sheet.freeze_panes != "B5" or sheet.column_dimensions["A"].width < 20:
                raise ValueError("Workbook navigation or width defaults failed validation")
            for row in sheet.iter_rows():
                for cell in row:
                    if cell.data_type == "e":
                        raise ValueError("Workbook contains a spreadsheet error")
                    if cell.data_type == "f":
                        formulas += 1
                        if "#REF!" in cell.value or "[1]" in cell.value or any(
                            name not in workbook.sheetnames for name in re.findall(r"'([^']+)'!", cell.value)
                        ):
                            raise ValueError("Invalid workbook formula reference")
        pnl = cached[WORKSHEETS[16]]
        otb = cached[WORKSHEETS[14]]
        monthly, quarterly = {}, {}
        for index, cells in enumerate(pnl.iter_rows(min_row=5, max_col=26), start=5):
            if any(cell.data_type == "e" for cell in cells):
                raise ValueError("Workbook contains a cached P&L error")
            row = [cell.value for cell in cells[3:18]]
            month = cells[0].value
            if month:
                year, month = month.split("-")
                monthly.setdefault(f"{year} Q{(int(month)-1)//3+1}", []).append((row[6], row[7], row[12]))
            quarter = cells[19].value
            if quarter:
                quarterly[quarter] = [cell.value for cell in cells[20:26]]
            if month and (not isclose(row[0]-row[1], row[8], abs_tol=1e-9)
                          or not isclose(row[4]-row[5], row[13], abs_tol=1e-9) or row[14] != 0):
                raise ValueError("Monthly workbook bridge failed independent verification")
        if quarterly.keys() != monthly.keys():
            raise ValueError("Workbook quarter coverage does not match the monthly P&L")
        for quarter, amounts in monthly.items():
            count, revenue, cost, profit, margin, investment = quarterly[quarter]
            if (count != len(amounts) or not isclose(revenue, sum(row[0] for row in amounts), abs_tol=1e-9)
                    or not isclose(cost, sum(row[1] for row in amounts), abs_tol=1e-9)
                    or not isclose(profit, revenue-cost, abs_tol=1e-9)
                    or not (isclose(margin, profit/revenue, abs_tol=1e-9) if revenue else margin in ("", None))
                    or investment != amounts[-1][2]):
                raise ValueError("Workbook quarter P&L or ending investment failed reconciliation")
        for sheet in cached:
            if any(cell.data_type == "e" for row in sheet.iter_rows() for cell in row):
                raise ValueError("Workbook contains a cached spreadsheet error")
        for index in range(5, otb.max_row+1):
            opening, sales, markdown, ending, commitment, receipts, amount = [
                otb.cell(index, col).value for col in range(3, 10)
            ]
            if not isclose(ending+sales+markdown-opening, receipts, abs_tol=1e-9) or not isclose(
                receipts-commitment, amount, abs_tol=1e-9,
            ):
                raise ValueError("Workbook open-to-buy bridge failed independent verification")
        cents = {"revenue", "cogs", "gross_profit", "relevant_cost", "investment", "otb", "cost_delta"}
        for index, (key, value) in enumerate(expected.items(), start=5):
            raw = cached[WORKSHEETS[1]][f"B{index}"].value
            factor = 100 if key in cents else 1
            if value is None and raw in ("", None):
                continue
            if raw is None or value is None or not isclose(raw*factor, value, rel_tol=1e-10, abs_tol=1e-9):
                raise ValueError(f"Workbook cache does not reconcile: {key}")
        return {"worksheets": len(WORKSHEETS), "formulas": formulas, "cached_kpis": len(expected), "quarters": len(quarterly)}
    finally:
        workbook.close()
        cached.close()
