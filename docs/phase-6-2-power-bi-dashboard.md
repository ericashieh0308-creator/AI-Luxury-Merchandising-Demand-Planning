# Phase 6.2 Power BI dashboard

The Power BI-only workflow uses the approved synthetic Phase 6 bundle and any available validated local private extract. Portable packages are fingerprinted under `output/pbi-premium`. Each run configures a fresh copy under `output/pbi-premium-local`. On Windows, the standard workflow opens the public copy through its Desktop file association. Earlier Power BI packages, source data, Excel, and Streamlit remain in place.

## Decision pages

| Page | Decision evidence |
|---|---|
| Executive Overview | Four KPI cards, matched holdout fill rate and cost by policy, and a decision note based on the compared outcomes. |
| Sales and Assortment | Category and SKU revenue contribution, assortment share, and an isolated private descriptive table where available. |
| ABC-XYZ Segmentation | Native matrix of SKU-store records by value and variability, segment revenue, and recommended actions. |
| Demand Forecasting | Horizon, SKU, and store selectors. Separate chronological plots for historical holdout observations and forward forecasts, plus SKU-store level interval bounds when available. |
| Forecast Performance | Independent holdout actuals, predictions and naive benchmark, development leaderboard, WAPE, MAE, RMSE, MASE, bias, interval coverage, and MAE forecast value added. |
| Inventory Health | Weekly coverage, modeled stockout risk and excess exposure, with source-timing and aging limitations. |
| Replenishment Planning | Scenario, SKU, and policy selectors with reorder points, safety stock, proposed units, and review status. |
| Purchasing Optimization | Weekly spend versus budget, matched policy comparison, solver feasibility, constraints, and SKU allocations. |
| Financial Planning and Open-to-Buy | Monthly and quarterly P&L, monthly margin and ending investment, and an open-to-buy bridge by month and valuation basis. |
| Scenario and Sensitivity Analysis | Scenario profit comparison, service and financial trade-offs, and sensitivity deltas against the base. |
| Management Actions and Planning Copilot | Priority-sorted exceptions, severity and owner filters, and a grounded Copilot recommendation with its evidence reference and required approval. |
| Data Quality and Governance | Forecast readiness, source semantics and format discrepancy, publication rules, and synthetic demand diagnostics. |

## Design and units

The report uses a 1280 by 720 canvas with 24-pixel side margins. Ivory pages and white surfaces use charcoal Segoe UI, champagne accents, muted green, and terracotta. Titles use 28 pt, section headings 16 pt, card labels 14 pt, card values 34 pt, tables 12 pt, and chart axes and legends 11 pt. Native visuals include cards, dropdown slicers, tables, a matrix, line charts, and clustered bar and column charts.

The 16 original measure definitions remain in place. Chart and table projections use business labels. Exact cents remain in the source projections and feed the unchanged DAX. Display columns reconcile exactly to cents divided by 100, and private observed amounts retain their source units with no assigned currency symbol. Percentage formats multiply fractions by 100 only at display time. Quarterly charts sum additive monthly P&L values over the available months. They do not sum period-end investment or imply full-quarter coverage.

The executive comparisons use three base holdout policies over matched demand. The approved forecast-driven and optimized policies tie on fill rate and relevant cost. The margin and ending investment cards use the base optimized planning case. Repair manifests record 12 canonical KPI checks against the synthetic source summaries. Forecast horizons have a common filter dimension across the forecast and validation facts. The horizon is also part of the chart series, so multiple selections do not add overlapping horizon forecasts into one line.

## Validation

The CI workflow validates the versioned PBIP, PBIR, JSON schemas, theme, TMDL templates, model relationships and local paths. The static validator also checks canvas containment, minimum card dimensions, unique KPI labels, bindings, sort fields, financial conversions and matched holdout scope. Static checks cannot establish Desktop rendering, DAX execution, slicer behavior in Desktop, or refresh quality. Open the configured public copy and select **Refresh** to complete native validation.
