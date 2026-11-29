# Deliverable specifications

## Excel merchandise planning

Planned sheets, in workbook sequence: Guide, Controls, Calendar, SKU Master, Sales, Data Quality, Forecast, Accuracy, Assortment, Inventory, Service, Suppliers, Open POs, Replenishment, Open-to-Buy, Margin, Working Capital, Budget Allocation, Scenarios and Reconciliation. Use Excel Tables and named inputs. Use validated dropdowns for currency, period, scenario and cutoff. Keep imports refreshed from the approved extract and protect calculation cells. Reconcile opening, receipts, sales and closing in units and money, and compare output totals against the analytical extracts. Validate formulas on Windows Excel and document refresh steps.

## Power BI executive dashboard

Use Ivory #F7F3E8 for canvas, Champagne #D8C39D for accents and dark #26231F text. Use text and icons in addition to status colors. Validate accessible contrast in the desktop build.

| Page | Decision |
|---|---|
| Executive Overview | Review outlook, exceptions, and budget exposure |
| Sales Performance | Identify category and SKU drivers |
| Demand Forecast | Compare horizons, baseline and intervals |
| Forecast Accuracy | Find bias and underperforming segments |
| Assortment Intelligence | Review breadth and ABC-XYZ |
| Inventory Health | Review turnover and coverage |
| Inventory Risk | Prioritize stockout and overstock |
| Replenishment Planning | Review quantities, constraints and approvals |
| Sell-in / Sell-out | Compare separate movement and consumption measures |
| Financial Impact | Review gross margin, GMROI and working capital |
| Scenario Planning | Compare the same cuts across assumptions |
| Executive Action Center | Triage evidence and accountable actions |

Use the stable dimension-to-fact schema, a parameterized approved extract root and explicit date roles. Enforce single currency, target kind and scenario where required. Specify DAX measure contracts such as `Fill Rate = DIVIDE([Immediate Units], [Demand Units])` and `GMROI = DIVIDE([Gross Margin], [Average Inventory at Cost])` with blank denominators. Validate paths and refresh on Windows with fresh synthetic extracts, then reconcile visuals and measure aggregations against SQLite. Safe fallback uses a static synthetic export, schema, theme and manual build notes. Desktop rendering, DAX and refresh have not been tested.

## Streamlit, reports and portfolio

Use synthetic data by default in a future local Streamlit demo with forecast exploration, risk triage, scenario controls, constrained budget allocation, evidence-linked copilot actions and approved downloads. Gate downloads through provenance and quality. Do not expose private files or identifiers.

Weekly reports cover data coverage, forecast bias, exceptions and approvals. Monthly reports reconcile OTB, margins, inventory flows and scenario variance and include an action log. Each artifact records dates, assumptions and run identifiers. Future portfolio deliverables include one integrated flagship PDF, role-specific samples, an executive brief, decision memo, technical validation report and a walkthrough grounded in actual evidence.
