# Phase 4 and Phase 5 planning handoff

## One-command Windows workflow

Run this from the repository root. The workflow opens the latest valid observed core snapshot, reuses compatible synthetic Phase 3 forecasts, and writes a private planning and reporting package. If no compatible synthetic forecast exists, it runs the Phase 3 fixture workflow only. The workflow does not load Beauty or Sephora or reingest actual-source data. Its Python 3.12 modules use the standard library, with no solver package, paid API, or credentials.

```powershell
if ((git branch --show-current) -ne 'build/merchandising-demand-intelligence' -or (git status --porcelain | Where-Object { $_ -ne '?? config/integration.local.toml' })) { throw 'Use the development branch and resolve other local changes first.' }; git fetch origin build/merchandising-demand-intelligence; if ($LASTEXITCODE -ne 0) { throw 'Fetch failed.' }; git merge --ff-only --no-overwrite-ignore FETCH_HEAD; if ($LASTEXITCODE -ne 0) { throw 'Fast-forward update failed. Local files were preserved.' }; .\\scripts\\run_phase45.ps1
```

The wrapper also accepts a question through its `-Question` parameter. The assistant supports replenishment, excess, margin, budget, markdown, supplier delays, uncertainty, and human review. Each answer provides metrics, evidence artifacts, assumptions, limitations, and an action. Unsupported questions return an evidence gap. The assistant uses deterministic rules and has no purchase execution capability.

## Hybrid evidence and governance

Observed commercial tables report private SKU, category, store, sales-type, and return-indicator summaries separately for Extended Retail and Fashion. The last unique stock record displays source text for lifecycle indicators when available. Parsed values remain in source scale; unsupported net sales, profitability, historical availability, actual stockouts, and promotion lift are withheld. An actual Phase 3 readiness package is read only if it matches the validated source snapshot. The bounded review computes candidate duplicate keys and quarantines once and reports prior eligibility if available.

The user reported 491,857 accepted rows, zero quarantines, and zero eligible actual combinations. These are user-provided Windows results. The combined readiness reason has been split into its component indicators for future audits. No eligibility condition was relaxed. A failed combined rule alone is not evidence of duplicates. The CSV/Parquet discrepancy remains unresolved. Actual files were unavailable in the cloud.

All forward planning uses validated synthetic 12-week SKU-store forecasts and explicit assumptions. Holdout evaluation replays the synthetic holdout path separately. No actual and synthetic totals are combined. Operational recommendations require human approval. The manifest records hashes, assumptions, source identity, and publication policy. Completed deterministic packages are reused, and incomplete staging is discarded on normal interruption.

## Prescriptive methods

Merchandising ranks positive synthetic sales value into ABC at 80% and 95% cumulative thresholds. XYZ uses prospective weekly coefficient of variation with cutoffs of 0.50 and 1.00 and requires at least four values and a nonzero mean. Zero-value products remain unclassified in ABC. Productivity is per simulated week. Sell-through divides units sold by opening units plus receipts. Age is an assumption. Aged stocked products selling two or fewer units in four weeks flag slow movement; zero units flag potential dead stock. The category share and assortment concentration are synthetic. Reported observed sales types use the configured Fashion taxonomy.

The weekly inventory model assumes lost sales, no backorders, no pre-existing commitments, and orders placed before that week's demand. ATP represents currently available units under these assumptions. Forecast cover is ending stock divided by average remaining forecast; days of inventory is weeks of supply times seven. Missing forecast coverage stays blank. Stockout risk compares ending stock with available lead-time forecast. Overstock is quantity above lead time plus two weeks of modeled coverage. Excess is priced at cost. Safety stock uses a normal-quantile heuristic applied to forecast variation, and EOQ assumes steady volume and positive holding cost. The lead-time calculation repeats the last available prediction when the horizon is shorter than the lead, and the order report counts those assumed weeks. Neither heuristic establishes a guaranteed service level.

Baseline uses configured historical-rate assumptions. Forecast-driven and optimized policies use frozen Phase 3 predictions at the origin. All policies see the same starting stocks, demand and constraints. Review occurs after receipts and before sales. Net flow is opening units plus receipts less fulfilled units. Fill rate is fulfilled divided by demanded units. Cycle service is measured on complete, demand-bearing receipt-to-receipt cycles. Weekly review service is reported separately. Holding uses average weekly stock. Ordering and shortage expenses use explicit assumed unit prices. Report unfavorable outcomes and ties alongside potential benefits.

The integer solver searches each product-store order in whole case packs, with zero or at least MOQ. It respects weekly purchasing budget, product supply, free storage including pipeline, store limits, and optional hard minimum units for service where representable. The standard demonstration uses service targets through safety stock. Working capital is monitored separately. The objective maximizes priority-weighted contribution and avoided shortage on units that close the order-up-to gap, minus one-week carrying and fixed order cost. The solver searches this finite feasible space using an optimistic additive upper bound. A fixed node cap distinguishes a validated incumbent, no solution found, or a proven optimum. A priority-ordered greedy allocation provides the heuristic comparison. Every proposal is independently checked. Infeasibility yields no fabricated units.

## Finance and scenarios

Monthly and quarterly views assign each whole planning week to its start month and quarter. Inventory is weighted by week. Revenue equals served units times scenario price. COGS values units at assumed cost; markdown is list minus realized selling value. Gross profit equals revenue minus COGS. Period GMROI divides gross profit by average cost-valued inventory. Turnover divides period COGS by the same denominator. No annualization is implicit. The working-capital measure is inventory plus in-transit commitments at cost, with payables and receivables excluded.

Required retail receipts equal ending list valuation plus net sales plus markdowns less opening list valuation. Required cost receipts replace retail sales and markdowns with COGS and use cost-valued endpoints. Open-to-buy subtracts opening order commitments due in the period. The receipts and valuation bridges are reconciled and a negative open-to-buy is retained. Budget comparisons use modeled purchasing and forecast-to-plan differences. No synthetic outcome is presented as actual accounting.

The eleven named scenarios and seven one-factor sensitivity cases vary demand, price, unit cost, lead time, supply, budget, service or holding assumptions. The launch adds a labeled synthetic product. Promotions and clearance use posited volume changes and support no causal claim. The exception register prioritizes infeasibility and overspend as critical, potential stockout, excess working capital, margin deterioration, supplier delay and invalid data as high, and overstock and forecast quality warnings as medium. All records have source references, suggested roles and human review status.

## Phase 6 data contract

| Artifact group | Grain and join rule |
|---|---|
| `observed_commercial_performance.csv` | Join only within `source_snapshot`, `domain`, `level`, `entity_key`, and applicable store, currency, or date fields. Values with the `x10000_source_scale` suffix are raw parsed values, and a currency may be unknown. |
| Assortment, inventory health, risk, replenishment, and purchasing CSVs | Use `forecast_snapshot`, `domain`, `scenario`, `evaluation`, `policy`, `sku`, `store`, and week where applicable. Category belongs to the product-store scenario. |
| Policy comparison, simulation, optimization and constraint CSVs | Policy comparisons are scenario and evaluation totals. Weekly solver records support status, feasibility, objective, utilization, binding constraints, and unallocated units. Simulation facts include SKU-store-week. |
| Open-to-buy, working capital, finance, and budget variance CSVs | Scenario, evaluation, policy, `period_type`, `period`, and basis where applicable. Monthly and quarterly rows are separate rollups. Monetary values use integer USD cents except explicit average-valued measures. |
| Scenario and sensitivity CSVs | Scenario, evaluation and policy summaries with assumption values and matched baseline deltas. |
| Copilot and exception registries | Exception evidence IDs point to specific private rows and referenced files. Copilot answers are deterministic, and the manifest records source hashes and assumptions. |

Seven reports cover weekly merchandising, weekly inventory exceptions, monthly demand, monthly finance, the executive brief, scenario comparison, and the management action plan. Start with `executive_planning_brief.md`. Contract keys are ready for Phase 6 integration design. Production displays still require validated operating definitions, and observed data remains private. No Excel, Power BI, Streamlit, or presentation deliverables were created.
