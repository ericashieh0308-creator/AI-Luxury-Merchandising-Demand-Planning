"""Render the synthetic recruiting work samples as deterministic vector PDFs."""

from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph

from src.presentation.design import CHAMPAGNE, ESPRESSO, IVORY, SAGE, SAND, TAUPE, WHITE
from src.presentation.kpis import calculate, scope

WIDTH, HEIGHT = 612, 792
MARGIN, BODY = 44, 524
AUTHOR = "Erica Hsieh (Ya-Cheng Hsieh)"
TITLE = "AI-Assisted Luxury Merchandising & Demand Planning"
SUBTITLE = "Integrated Commercial Planning & Predictive Analytics Work Sample"
POLICIES = {"baseline": "Baseline", "forecast": "Forecast-driven", "optimized": "Optimized"}


def usd(cents):
    return "Unavailable" if cents is None else f"(${-cents/100:,.2f})" if cents < 0 else f"${cents/100:,.2f}"


def pct(value):
    return "Unavailable" if value is None else f"{value:.1%}"


def num(value, places=2):
    return "Unavailable" if value is None else f"{value:,.{places}f}"


def words(value):
    return value.replace("_", " ").capitalize()


class Report:
    def __init__(self, path, title):
        self.canvas = canvas.Canvas(str(path), pagesize=(WIDTH, HEIGHT), invariant=True, pageCompression=1)
        self.canvas.setTitle(title)
        self.canvas.setAuthor(AUTHOR)
        self.page = 0
        self.y = 0

    def box(self, x, y, w, h, color):
        self.canvas.setFillColor(HexColor(color))
        self.canvas.rect(x, HEIGHT-y-h, w, h, fill=1, stroke=0)

    def line(self, x, y, x2, y2, color=CHAMPAGNE, weight=1):
        self.canvas.setStrokeColor(HexColor(color))
        self.canvas.setLineWidth(weight)
        self.canvas.line(x, HEIGHT-y, x2, HEIGHT-y2)

    def copy(self, content, x, y, width, size=11, *, face="Helvetica", color=ESPRESSO):
        style = ParagraphStyle("report", fontName=face, fontSize=size, leading=size*1.26,
                               textColor=HexColor(color), alignment=TA_LEFT, splitLongWords=False)
        block = Paragraph(escape(str(content)), style)
        _, height = block.wrap(width, HEIGHT)
        if y + height > HEIGHT-24:
            raise ValueError(f"Portfolio text spills beyond page {self.page}")
        block.drawOn(self.canvas, x, HEIGHT-y-height)
        return height

    def start(self, section, title, summary):
        self.page += 1
        self.box(0, 0, WIDTH, HEIGHT, IVORY)
        self.line(MARGIN, 49, 102, 49, weight=2)
        self.copy(section.upper(), 115, 43, 440, 9, face="Helvetica-Bold", color=TAUPE)
        self.y = 70 + self.copy(title, MARGIN, 70, BODY, 30, face="Times-Bold") + 13
        self.y += self.copy(summary, MARGIN, self.y, BODY, 12, color=TAUPE) + 23

    def heading(self, title):
        self.y += self.copy(title, MARGIN, self.y, BODY, 15, face="Helvetica-Bold") + 8

    def paragraph(self, text):
        self.y += self.copy(text, MARGIN, self.y, BODY, 12) + 15

    def cards(self, cards):
        width = (BODY - 12*(len(cards)-1))/len(cards)
        for index, (value, label) in enumerate(cards):
            x = MARGIN+index*(width+12)
            self.box(x, self.y, width, 80, WHITE)
            self.box(x, self.y, width, 3, CHAMPAGNE)
            self.copy(value, x+11, self.y+12, width-22, 24, face="Times-Bold")
            self.copy(label, x+11, self.y+46, width-22, 9, color=TAUPE)
        self.y += 98

    def table(self, headers, rows, widths):
        if sum(widths) != BODY:
            raise ValueError("Portfolio table widths must align with the page grid")
        for index, row in enumerate((headers, *rows)):
            x = MARGIN
            fill = ESPRESSO if index == 0 else WHITE if index % 2 else IVORY
            color = WHITE if index == 0 else ESPRESSO
            line_heights = []
            for cell, width in zip(row, widths, strict=True):
                style = ParagraphStyle("cell", fontName="Helvetica", fontSize=10, leading=13)
                line_heights.append(Paragraph(escape(str(cell)), style).wrap(width-16, HEIGHT)[1])
            height = max(line_heights) + 16
            self.box(MARGIN, self.y, BODY, height, fill)
            for cell, width in zip(row, widths, strict=True):
                self.copy(cell, x+8, self.y+6, width-16, 10, color=color,
                          face="Helvetica-Bold" if index == 0 else "Helvetica")
                x += width
            self.y += height
        self.y += 15

    def bars(self, rows, fmt, *, span=None):
        x, width = MARGIN+160, 264
        lower = min(0, min(value for _, value in rows))
        upper = max(0, max(value for _, value in rows), span or 0)
        extent = upper-lower or 1
        zero = x - lower*width/extent
        self.box(MARGIN, self.y, BODY, 16+32*len(rows), WHITE)
        for index, (label, value) in enumerate(rows):
            y = self.y+10+index*32
            endpoint = x+(value-lower)*width/extent
            self.copy(label, MARGIN+9, y, 140, 10)
            self.box(min(zero, endpoint), y+2, max(0.6, abs(endpoint-zero)), 12,
                     SAGE if value >= 0 else "#9D4F40")
            self.copy(fmt(value), MARGIN+432, y, 90, 10)
        self.line(zero, self.y+8, zero, self.y+11+32*(len(rows)-1)+15, SAND, 0.6)
        self.y += 32 + 32*len(rows)

    def trajectory(self, history, forecast):
        values = [r["actual"] for r in history] + [r["prediction"] for r in forecast]
        dates = [r["target_week"] for r in history+forecast]
        x, w, h, y = MARGIN+42, BODY-62, 103, self.y+17
        scale = max(1, *values)
        step = w/(len(values)-1)
        self.box(MARGIN, self.y, BODY, 164, WHITE)
        for mark in (0, scale/2, scale):
            iy = y+h-mark*h/scale
            self.line(x, iy, x+w, iy, SAND, 0.7)
            self.copy(f"{mark:g}", MARGIN+7, iy-5, 30, 9)
        for start, end, color in ((0, len(history), TAUPE), (len(history), len(values), SAGE)):
            for i in range(start+1, end):
                self.line(x+(i-1)*step, y+h-values[i-1]*h/scale, x+i*step, y+h-values[i]*h/scale, color, 2)
        self.line(x+(len(history)-0.5)*step, y, x+(len(history)-0.5)*step, y+h, CHAMPAGNE)
        for i in (0, len(history), len(values)-1):
            self.copy(dates[i], x+i*step-33, y+h+8, 72, 8)
        self.copy("Historical holdout units (taupe)  |  Forward forecast units (green)", x, y+h+25, w, 9)
        self.y += 179

    def finish(self, evidence):
        self.y += 3
        if self.y > 709:
            raise ValueError(f"Portfolio content spills into the footer on page {self.page}: {self.y:.0f}")
        self.line(MARGIN, 721, WIDTH-MARGIN, 721, SAND)
        self.copy(evidence, MARGIN, 730, BODY-48, 8, color=TAUPE)
        self.copy(f"{self.page:02d}", WIDTH-MARGIN-25, 730, 25, 10, face="Helvetica-Bold")
        self.canvas.showPage()

    def save(self):
        self.canvas.save()


def policy_rows(policies):
    return [(POLICIES[key], num(row["sold_units"], 0), num(row["demand_units"], 0),
             pct(row["fill_rate"]), usd(row["total_relevant_cost_cents"]))
            for key, row in policies.items()]


def policy_note(policies):
    base, chosen = policies["baseline"], policies["optimized"]
    points = (chosen["fill_rate"]-base["fill_rate"])*100
    reduction = 1-chosen["total_relevant_cost_cents"]/base["total_relevant_cost_cents"]
    if (chosen["fill_rate"], chosen["total_relevant_cost_cents"]) != (
        policies["forecast"]["fill_rate"], policies["forecast"]["total_relevant_cost_cents"],
    ):
        raise ValueError("The published policy tie no longer matches the approved holdout")
    return (f"Optimized gains {points:.1f} percentage points of fill rate and reduces relevant cost by "
            f"{reduction:.1%} versus baseline. Forecast-driven and optimized tie on both measures.")


def flagship(path, bundle):
    t = bundle["tables"]
    k = calculate(t)
    finance, policies, otb, decisions, accuracy = scope(t)
    r = Report(path, TITLE)
    r.start("Independent portfolio work sample", TITLE, SUBTITLE)
    r.heading(AUTHOR)
    r.paragraph("M.S. in Management & Analytics | New York University")
    r.cards([(pct(k["fill_rate"]), "Optimized holdout fill rate"), (usd(k["relevant_cost"]), "Optimized holdout cost"),
             (pct(k["gross_margin"]), "Forward modeled gross margin")])
    r.heading("Decision under review")
    r.paragraph("Set weekly purchase priorities for a small retail assortment when sales are intermittent, lead times vary, and service improvements must fit a buying budget.")
    r.heading("What the work sample demonstrates")
    r.table(("Decision", "Evidence"), [
        ("What to protect", "SKU-store forecasts, assortment contribution, and inventory exceptions."),
        ("What to buy", "Safety stock, order constraints, and matched policy comparisons."),
        ("What to commit", "P&L, inventory investment, and open-to-buy by valuation basis."),
        ("What to approve", "Evidence-linked actions, owner assignments, and human approval.")], (145, 379))
    r.finish("Approved synthetic exhibit | Holdout operations and forward financial planning use separate scopes.")

    r.start("Decision brief", "Service, cost, and capital", "A matched holdout measures simulated service and inventory cost. Forward finance estimates the capital commitment for a different planning period.")
    r.table(("Policy", "Sold units", "Demand", "Fill rate", "Relevant cost"), policy_rows(policies), (145, 86, 81, 87, 125))
    r.paragraph(policy_note(policies))
    r.cards([(usd(k["revenue"]), "Forward modeled revenue"), (usd(k["gross_profit"]), "Forward gross profit"),
             (usd(k["investment"]), "Ending inventory investment")])
    r.heading("Management decision")
    r.paragraph("Use forecast-driven replenishment as the comparison policy. Use constrained optimization to test feasibility and allocate orders when limits bind. Ask finance to approve the resulting cost and inventory commitments separately.")
    r.paragraph("Results come from a compact synthetic fixture. The matched holdout does not establish performance on observed data or a real operating environment.")
    r.finish("Sources: replenishment_policy_comparison.csv and commercial_financial_plan.csv, approved synthetic projection.")

    r.start("Architecture", "From source to approval", "Each handoff carries scope, provenance, and quality controls so a recommendation can be traced to its inputs.")
    for title, description in [
        ("1  Capture and reconcile", "Source-specific schema recognition, validation, typed snapshots, and financial reconciliation."),
        ("2  Screen and forecast", "As-of feature eligibility, weekly panels, rolling-origin selection, then independent holdout."),
        ("3  Simulate and allocate", "Comparable demand paths, inventory flow, policy rules, budget and packing limits."),
        ("4  Reconcile and present", "Shared KPI definitions feed Excel, Power BI, Streamlit, and the executive exhibits."),
        ("5  Review and approve", "Evidence references, named role owners, and human approval before acting."),
    ]:
        r.box(MARGIN, r.y, BODY, 60, WHITE)
        r.box(MARGIN, r.y, 4, 60, CHAMPAGNE)
        r.copy(title, MARGIN+15, r.y+8, BODY-30, 13, face="Helvetica-Bold")
        r.copy(description, MARGIN+15, r.y+30, BODY-30, 10)
        r.y += 74
    r.paragraph("Publication boundary: only the approved synthetic presentation bundle enters public dashboards and these exhibits.")
    r.finish("Architecture exhibit | Python, SQLite, native Excel, PBIP/TMDL, and Streamlit.")

    r.start("Source governance", "Trust starts at ingestion", "Data domains retain their own identifiers, grains, and permitted uses. Source definitions control which metrics and features are permitted.")
    r.table(("Domain", "Evidence and release boundary"), [
        ("Extended Retail", "Authorized local CSV ingestion and descriptive review. CSV/Parquet equivalence remains unresolved."),
        ("Fashion Retail", "Separate sales and inventory domain. Source-derived outputs remain private."),
        ("Historical Beauty", "Optional isolated event pipeline. Purchase events do not establish unit sales."),
        ("Beauty assortment", "Optional independent catalog. Listings do not establish sales or stock."),
        ("Synthetic planning", "Approved portfolio domain for forecast experiments, simulation, finance, and reports.")], (154, 370))
    r.heading("Quality gates")
    r.paragraph("Validate mappings, duplicates, types and accepted counts. Reconcile parsed amounts at the source scale. Withhold unsupported currency and inventory semantics, return policy interpretations, and forecasting claims.")
    r.paragraph("Later inventory observations and date fields with unverified availability are excluded from historical forecast features.")
    r.finish("Sources: data governance, feature availability registry specification, and source-to-target mapping.")

    base_assortment = [row for row in t["assortment"] if row["scenario"] == "base" and row["evaluation"] == "planning"]
    r.start("Commercial performance", "Assortment contribution", "Review which categories drive modeled revenue before changing the depth of the assortment.")
    contribution = {}
    for row in base_assortment:
        category = row["category"]
        contribution[category] = contribution.get(category, 0)+row["simulated_revenue_cents"]
    r.heading("Modeled revenue by category")
    r.bars(sorted(contribution.items(), key=lambda item: -item[1]), usd)
    r.table(("SKU", "Category", "Revenue", "Sell-through"), [
        (row["sku"], row["category"], usd(row["simulated_revenue_cents"]), pct(row["sell_through"])) for row in
        sorted(base_assortment, key=lambda row: -row["simulated_revenue_cents"])], (107, 197, 110, 110))
    r.heading("Review concentration before reallocating")
    r.paragraph("The synthetic categories have sharply different revenue contributions. Check exposure in the highest-contributing category and verify the stock denominator before interpreting sell-through. Descriptive third-party amounts remain in the private tools.")
    r.finish("Source: assortment_segmentation.csv, base optimized planning rows. Values are synthetic USD.")

    r.start("Assortment strategy", "ABC-XYZ prioritization", "ABC groups modeled commercial contribution. XYZ groups variability in the planning signal. Together they guide the cadence of review.")
    r.table(("SKU", "Value", "Variability", "Segment", "Planning action"), [
        (row["sku"], row["abc"], row["xyz"], row["segment"], row["recommendation"]) for row in base_assortment],
        (87, 64, 79, 70, 224))
    r.heading("SKU-store record count by segment")
    r.table(("Value class", "X", "Y", "Z"), [
        (abc, *(sum(row["abc"] == abc and row["xyz"] == xyz for row in base_assortment) for xyz in "XYZ"))
        for abc in "ABC"], (200, 108, 108, 108))
    r.heading("Where this segmentation helps")
    r.paragraph("Use high-contribution segments to prioritize forecast and availability review. For low-contribution or highly variable products, review assumptions before adding stock or recommending markdowns.")
    r.heading("Where to withhold a decision")
    r.paragraph("The simulated mix is deliberately small. Segment labels are relative to the portfolio and the run. Validate lifecycle evidence, historical availability, and the cost of carrying each SKU before proposing action.")
    r.finish("Source: assortment_segmentation.csv, base optimized planning scope.")

    r.start("Forecasting method", "Forecasting intermittent sales", "The model forecasts weekly observed sales in synthetic experiments. Retail sales can be constrained by availability and differ from customer demand.")
    series = accuracy[0]["series_key"]
    history = sorted((v for v in t["holdout"] if v["series_key"] == series and v["horizon_weeks"] == 12), key=lambda row: row["target_week"])
    forward = sorted((v for v in t["forecast"] if v["series_key"] == series and v["horizon_weeks"] == 12), key=lambda row: row["target_week"])
    r.heading(f"{series} | 12-week synthetic series")
    r.trajectory(history, forward)
    r.paragraph("Characterize positive-sale frequency, average demand interval, and squared variation. Compare simple baselines, smoothing, intermittent methods, and eligible time-series or tree candidates.")
    r.paragraph("Use only data available at each forecast origin. Train and select using rolling chronological folds. A separate holdout tests the selected model. Development residuals supply uncertainty bounds where supported.")
    r.finish("Sources: holdout_evaluation.csv and forecast_predictions.csv. Programmatically generated exhibit.")

    r.start("Forecast validation", "Check error before using a forecast", "Each SKU-store and horizon has its own denominator and error profile. MAE forecast value added is the naive MAE minus champion MAE.")
    r.table(("SKU", "Weeks", "Champion", "MAE", "WAPE", "RMSE", "MAE gain"), [
        (row["series_key"], row["horizon_weeks"], words(row["model"]), num(row["mae"]), pct(row["wape"]),
         num(row["rmse"]), num(row["mae_fva_vs_naive"])) for row in t["accuracy"]],
        (73, 50, 151, 55, 61, 58, 76))
    r.cards([(num(k["accuracy_mae"], 3), "Mean 12-week holdout MAE"), (str(len(t["accuracy"])), "Published SKU-store/horizon summaries")])
    r.heading("Interpreting small validation samples")
    r.paragraph("WAPE is undefined at zero total actual volume. MAE measures unit error. RMSE penalizes larger misses. Bias exposes persistent under- or overforecasting. MASE needs a usable naive scale.")
    r.paragraph("Select by development evidence and evaluate on an untouched holdout. The compact public exhibit cannot establish production readiness.")
    r.finish("Source: forecast_accuracy.csv, approved synthetic holdouts. MAE gain is expressed in units.")

    r.start("Inventory and replenishment", "Turn coverage into a queue", "Review inventory position against the reorder point, then check lead-time exposure, excess, and purchasing constraints.")
    orders = sorted((item for item in t["replenishment"] if item["scenario"] == "base" and item["recommended_order_units"]),
                    key=lambda item: (item["week_start"], item["sku"]))[:5]
    r.table(("Week", "SKU", "Position", "Safety stock", "Reorder point", "Proposed"), [
        (row["week_start"], row["sku"], row["inventory_position_units"], row["safety_stock_units"],
         row["reorder_point_units"], row["recommended_order_units"]) for row in orders], (102, 87, 76, 87, 87, 85))
    r.heading("Review order")
    r.paragraph("Start with rows below the reorder point. Validate committed receipts and supplier coverage. Then compare the requested and constrained quantities and obtain human approval.")
    risk = [row for row in t["risk"] if row["scenario"] == "base" and row["evaluation"] == "planning"]
    r.cards([(num(sum(bool(row["potential_stockout"]) for row in risk), 0), "SKU-store-weeks with stockout risk"),
             (num(sum(bool(row["excess_inventory_cents"]) for row in risk), 0), "SKU-store-weeks with modeled excess")])
    r.heading("Limits on inventory interpretation")
    r.paragraph("Weeks of supply requires a usable demand denominator. At the terminal period, forward coverage may be unavailable. Modeled stockout flags are risk indicators. Inventory aging requires verified dated stock evidence.")
    r.finish("Source: replenishment_recommendations.csv, first positive base optimized orders. Units are synthetic.")

    r.start("Purchasing optimization", "Apply operational limits before release", "Matched policy simulation measures service and cost under equivalent starting stock and demand. The allocation solver applies budget, case pack, MOQ, supply, and capacity constraints.")
    r.heading("Relevant cost on the matched holdout")
    r.bars([(POLICIES[key], row["total_relevant_cost_cents"]) for key, row in policies.items()], usd)
    r.paragraph(policy_note(policies))
    r.table(("Forward constraint evidence", "Base optimized plan"), [
        ("Modeled spend", usd(sum(row["purchase_cents"] for row in decisions))),
        ("Weekly purchasing budget, summed", usd(sum(row["budget_cents"] for row in decisions))),
        ("Budget utilization", pct(k["budget_utilization"])),
        ("Feasible weekly solver results", f'{sum(row["feasible"] for row in decisions)} of {len(decisions)}'),
    ], (300, 224))
    r.paragraph("Keep infeasible weeks visible and review the binding limits before treating an allocation as actionable.")
    r.finish("Sources: policy comparison (holdout) and optimization results (forward plan), approved synthetic outputs.")

    r.start("Commercial finance", "Reconcile profit and buying capacity", "Report revenue and cost on the same basis. Value period-end inventory separately from monthly flows.")
    r.table(("Month", "Revenue", "COGS", "Gross profit", "Margin", "Ending investment"), [
        (row["period"], usd(row["simulated_revenue_cents"]), usd(row["cogs_cents"]), usd(row["gross_profit_cents"]),
         pct(row["gross_margin"]), usd(row["working_capital_inventory_proxy_cents"])) for row in finance], (75, 86, 75, 88, 70, 130))
    r.heading("Cost-basis open-to-buy bridge")
    r.table(("Month", "Opening", "COGS", "Ending", "Commitments", "Open to buy"), [
        (row["period"], usd(row["opening_cents"]), usd(row["net_sales_or_cogs_cents"]), usd(row["ending_cents"]),
         usd(row["opening_order_commitments_cents"]), usd(row["open_to_buy_cents"])) for row in otb],
        (75, 80, 77, 76, 105, 111))
    r.paragraph("Cost open-to-buy equals ending inventory plus COGS less opening inventory and commitments. The retail bridge uses retail sales and markdowns. Never add retail and cost values together.")
    r.paragraph("Quarter P&L totals include only the available months. Quarter-end investment uses the last available monthly stock-plus-in-transit proxy.")
    r.finish("Sources: commercial_financial_plan.csv and open_to_buy_plan.csv. Forward base optimized, synthetic USD.")

    r.start("Scenario planning", "Review profit and service together", "Scenario results vary assumptions against the base plan. Sensitivities isolate one modeled change at a time.")
    highlights = {"base", "cost_inflation", "markdown_clearance", "supplier_delay"}
    r.table(("Scenario", "Gross profit", "Fill rate", "Inventory investment"), [
        (words(row["scenario"]), usd(row["gross_profit_cents"]), pct(row["fill_rate"]), usd(row["working_capital_cents"]))
        for row in t["scenario"] if row["evaluation"] == "planning" and row["scenario"] in highlights], (190, 104, 83, 147))
    r.heading("Largest modeled gross-profit changes versus base")
    sensitivity = sorted(t["sensitivity"], key=lambda item: -abs(item["delta_vs_base_gross_profit_cents"]))[:4]
    r.bars([(words(row["scenario"]), row["delta_vs_base_gross_profit_cents"]) for row in sensitivity], usd)
    r.paragraph("Review scenarios with planners and finance before changing budgets. Use the simulator to update purchasing recommendations when supply, service, or lead-time assumptions change.")
    r.finish("Sources: scenario_comparison.csv and sensitivity_analysis.csv, synthetic forward outcomes.")

    r.start("Management action", "Evidence-grounded Planning Copilot", "A deterministic evidence selector answers supported planning questions and attaches the assumptions and review steps.")
    answer = bundle["copilot"]["answers"]["replenishment"]
    r.heading("Example | Replenishment priority")
    r.paragraph(answer["answer"])
    r.paragraph(answer["recommended_action"])
    r.table(("Evidence component", "Returned context"), [
        ("Reference", ", ".join(answer["references"])), ("Assumptions", ", ".join(answer["assumptions"])),
        ("Provenance", answer["data_provenance"]), ("Limit", answer["evidence_limitations"]),
    ], (149, 375))
    r.heading("Route consequential decisions")
    r.paragraph("The exception register assigns a suggested owner and review status. The assistant has no order execution capability. Unsupported questions return an evidence limitation, and operational decisions require human review.")
    r.finish("Sources: approved Copilot evidence registry and planning exception register. No external AI service.")

    r.start("Implementation roadmap", "Move from work sample to pilot", "A pilot would expand scope only after merchant, finance, and data owners agree on decision rights and definitions.")
    r.table(("Gate", "Review", "Exit evidence"), [
        ("Source contract", "Confirm currency, returns, inventory timing, discount semantics, and CSV/Parquet discrepancy.", "Signed source definitions and reconciled snapshots."),
        ("Forecast readiness", "Check duplicates, coverage, rolling windows, and availability timestamps.", "Eligible series, reproducible backtests, and untouched holdout."),
        ("Planning pilot", "Replay approved policies with realistic stock, budgets, supply, and service targets.", "Matched outcomes and independent constraint audits."),
        ("Operating process", "Assign exception owners and document approval and escalation paths.", "Review cadence, signed decisions, and rollback plan."),
    ], (103, 229, 192))
    r.heading("First management recommendation")
    r.paragraph("Pilot descriptive reporting and exception triage once source definitions are agreed. Keep forecasts and purchasing recommendations in simulation until observed-source validation and operating controls are in place.")
    r.finish("Proposed implementation roadmap. No claim of business adoption or realized impact.")

    r.start("Validation and reproduction", "Release with evidence", "Rebuild the portfolio from the tracked, approved synthetic bundle and validate the artifacts before sharing.")
    r.table(("Deliverable", "Evidence and verification boundary"), [
        ("Excel", "20 worksheets, live formulas, default KPI caches, P&L and open-to-buy bridges. Native recalculation pending."),
        ("Power BI", "12 pages and 16 DAX measures. Official schema and static checks. Author reviewed two pages in Desktop."),
        ("Streamlit", "11 pages, workflow navigation, scenario simulator, and evidence-grounded Copilot. Public entry uses synthetic data."),
        ("Publication", "Synthetic analytical exhibits. Source-derived exports and the local PBIX remain private."),
    ], (119, 405))
    r.heading("Reproduce and interpret")
    r.paragraph("Install requirements-portfolio.txt and run python -m scripts.finalize_portfolio. The command verifies the PDFs and reconciles KPI outputs without reingesting or retraining. Launch the demo with python -m streamlit run streamlit_public.py.")
    r.paragraph("The author reported 491,857 private accepted retail rows (December 31, 2023 to April 20, 2026), zero observed-source forecast experiments, and 24 synthetic experiments in the previous local run. These counts describe validation scope. The public exhibits contain synthetic records only.")
    r.finish("Repository: ericashieh0308-creator/AI-Luxury-Merchandising-Demand-Planning.")
    r.save()


def executive(path, bundle):
    t = bundle["tables"]
    k = calculate(t)
    _, policies, _, _, _ = scope(t)
    r = Report(path, "Executive Decision Brief")
    r.start("Executive decision brief | 1 of 2", "Improve service within the buying budget",
            "Independent work sample by Erica Hsieh (Ya-Cheng Hsieh), M.S. in Management & Analytics, New York University.")
    r.paragraph("Retail planners must decide which SKU-store orders to prioritize under limited funding and uncertain sales. This platform connects evidence on demand, inventory, and margin to a purchase decision.")
    r.cards([(pct(k["fill_rate"]), "Optimized holdout fill rate"), (usd(k["relevant_cost"]), "Optimized relevant cost"),
             (usd(k["investment"]), "Forward ending investment")])
    r.table(("Policy", "Sold units", "Demand", "Fill rate", "Relevant cost"), policy_rows(policies), (145, 86, 81, 87, 125))
    r.paragraph(policy_note(policies))
    r.heading("Decision")
    r.paragraph("Use forecast-driven replenishment as the comparator. Apply constrained optimization when trade-offs in supply, pack size, storage, or budget matter. Review the financial commitment separately.")
    r.finish("Synthetic matched holdout and separate forward plan. USD is established for the synthetic inputs only.")
    r.start("Executive decision brief | 2 of 2", "Review, approve, and monitor", "Translate the policy result into an operating review with financial and data-quality gates.")
    r.table(("Decision area", "Management action"), [
        ("Inventory", "Investigate projected shortages and excess with supplier and stock evidence."),
        ("Purchasing", "Review constraint use, infeasibility, and unallocated quantities before approving orders."),
        ("Finance", f'Reconcile {pct(k["gross_margin"])} forward margin and {usd(k["investment"])} ending investment. Review cost and retail open-to-buy separately.'),
        ("Governance", "Obtain human approval and confirm observed-source definitions and release rights."),
    ], (126, 398))
    r.heading("Technical capabilities")
    r.paragraph("Python and SQLite ingestion, chronological model selection, inventory simulation, constrained allocation, live Excel assumptions, Power BI semantic modeling, and a Streamlit scenario simulator. The deterministic Copilot cites approved evidence.")
    r.heading("Evidence limits")
    r.paragraph("The holdout results are simulated. Observed-source forecast eligibility remains unestablished. Source semantics, the CSV/Parquet discrepancy, and verified inventory aging remain open. Full native Excel and Power BI validation is pending.")
    r.finish("See the integrated work sample for methods, decision tables, validation, and reproduction.")
    r.save()


def role_briefs(folder, bundle):
    k = calculate(bundle["tables"])
    briefs = [
        ("Merchandising_and_Demand_Planning.pdf", "Merchandising & Demand Planning",
         "Prioritize assortment, demand reviews, and replenishment at SKU-store level.",
         [("Assortment", "ABC-XYZ links modeled commercial value and variability to review cadence."),
          ("Forecasting", "Rolling-origin comparison, independent holdout, intermittent demand, and horizon-specific error."),
          ("Replenishment", "Safety stock, reorder points, coverage, supply constraints, and exception prioritization.")],
         "Lead with the segmentation matrix, then explain why the forecast-driven and optimized policies tied on the matched holdout."),
        ("Commercial_Analytics_and_BI.pdf", "Commercial Analytics & Business Intelligence",
         "Turn independent retail data domains into decision evidence with governed publication.",
         [("Data engineering", "Typed ingestion, SQL snapshots, source reconciliation, and documented temporal eligibility."),
          ("Semantic modeling", "12 Power BI pages and 16 DAX measures, governed joins, and official schema checks."),
          ("Decision interfaces", "11 Streamlit pages, published synthetic downloads, and a deterministic evidence-grounded Copilot.")],
         "Lead with Executive Overview, trace one KPI to its definition, and show how observed facts stay separate from simulated metrics."),
        ("Commercial_Finance_and_FPA.pdf", "Commercial Finance & FP&A",
         "Connect product-level buying decisions to gross margin, investment, and funding.",
         [("Financial model", "Monthly and quarterly synthetic P&L in a 20-sheet Excel workbook with editable assumption multipliers."),
          ("Buying capacity", "Open-to-buy reconciled by cost and retail bases. Period-end investment uses the latest available month."),
          ("Scenario planning", "Compare margin, spend, stock, and service across supply, demand, pricing, and budget assumptions.")],
         f'Walk through the {pct(k["gross_margin"])} modeled forward margin and {usd(k["investment"])} ending inventory investment, then explain the open-to-buy bridge.'),
    ]
    for filename, title, summary, rows, walkthrough in briefs:
        r = Report(folder / filename, title)
        r.start("Role capability brief", title, summary)
        r.heading(AUTHOR)
        r.paragraph("Independent portfolio | M.S. in Management & Analytics, New York University")
        r.table(("Relevant capability", "Evidence in the work sample"), rows, (156, 368))
        r.heading("Interview walkthrough")
        r.paragraph(walkthrough)
        r.heading("Evidence boundary")
        r.paragraph("Public exhibits use synthetic data. Simulated outcomes do not establish realized commercial impact. Observed-source forecasts require further readiness work.")
        r.finish("See the integrated work sample for definitions, methodology, and reproduction.")
        r.save()
