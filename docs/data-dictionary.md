# Analytical data dictionary

SQLite contract is in [schema.sql](../sql/schema.sql). TEXT keys and UTC timestamps are case-sensitive. Dates are ISO YYYY-MM-DD and weeks use ISO week-year. Money uses INTEGER minor units with explicit ISO currency and source-specific minor-unit exponent. Amounts of different currencies cannot be summed without a documented translation. Counts and quantities are INTEGER. Missing dimension metadata should use a documented unknown member after quality review; missing keys or financial measures must never be filled with zero by default.

| Implemented table | Grain and PK | Relationships and checks |
|---|---|---|
| dim_date | One calendar date, TEXT date_key | Non-null ISO year and week 1–53 |
| dim_brand, dim_category | One brand or category, TEXT ID | Non-null dimension values |
| dim_source, dim_scenario | One registry source or simulation scenario, TEXT ID | Source mandatory on facts, scenario mandatory for simulated rows |
| dim_product | One normalized SKU, TEXT product_id | Non-null brand and category FKs |
| fact_sales | One source occurrence, PK (source_id, event_id) | Date, product, source FKs and nullable scenario FK. UTC timestamp matches date. Nonnegative price, positive quantity magnitude. Units allow purchase and return, with return sign applied at aggregation. Purchase-event proxy allows purchase only and quantity exactly one. |

The primary-grain identity policy for cosmetics remains undecided pending source evidence. An arbitrary row ID is a lineage pointer and cannot prove event uniqueness. Never add event counts to unit volume or interpret purchase-event price sums as verified revenue.

## Deferred entities and candidate grains

| Entity | Proposed composite grain and required foreign keys | Measures, provenance and constraints |
|---|---|---|
| dim_channel, dim_location, dim_supplier, dim_model | One source-scoped member or model version each | Activate only when populated by a validated source or named simulation |
| fact_forecast | model version / origin date / target week / product / scenario / target kind | Expected quantity, interval and coverage target; FORECAST, target after origin |
| fact_forecast_evaluation | forecast key / observed source / evaluation version | Actual, error and interval hit; DERIVED with as-of provenance and unavailable actuals explicit |
| fact_inventory | product / location / scenario / date | On-hand, backlog and pipeline distinct; integer stock; SIMULATED absent approved balances |
| fact_purchase_orders | scenario / PO line; product, location and supplier FKs | Release and expected receipt dates, ordered and received units, cost and currency; SIMULATED |
| fact_sell_in, fact_sell_out | source / transaction line, or scenario / simulated line; product and channel FKs | Event types, integer units, currency and return handling. Do not copy sales facts into both channels. |
| fact_replenishment | run / product / location / supplier / scenario | Integer proposal and reason code, references forecast and inventory snapshot; SIMULATED |
| fact_merchandise_plan, fact_financial_impact | plan version / period / category or SKU / scenario / currency / valuation basis | Minor-unit flows and reconciled balances; ASSUMPTION inputs and SIMULATED outputs in separate fields |
| fact_optimization | solver run / decision variable (SKU/location/supplier/period) / scenario | Ordered units, objective contribution, status and active constraints; SIMULATED |
| fact_recommendations | recommendation ID / revision; evidence, scenario and run references | Rule, state, approver, timestamp, uncertainty and provenance of each input |

Introduce versioned model, origin and snapshot keys before data is materialized. Record source-file checksum and transform version for every observed or derived load. Preserve currency, unit and scenario filters across joins.

## Phase 2 canonical tables

The additive [enterprise schema](../sql/migrations/002_enterprise.sql) targets private snapshots. `input_file` assigns an INTEGER ID to a source domain, role, original file name, SHA256 and OBSERVED or SIMULATED provenance. `calendar` has one ISO date key and ISO week/year, Monday and weekday. The fashion product, store, supplier, channel, sales type and stock status dimensions have nonblank text keys. The beauty product master has an independent key space and nullable brand/category attributes.

| Fact or ledger | Grain | Storage and relationships |
|---|---|---|
| retail_sale | One source summary record, PK file ID and row number | Calendar and retail dimensions; input return flag, reported transaction count, exact raw and nullable normalized signed quantity/amount/cost. UNKNOWN currency until verified. |
| stock_interval | One source stock-status record, PK file ID and row number | Retail product, store, supplier, channel and status; original end and normalized nullable exclusive end; integer quantity, source value and costs scaled by 10,000. |
| beauty_event | One logged event, PK file ID and row number | Calendar, nullable beauty SKU, UTC timestamp, event type and optional exact scaled price. No verified units or revenue. |
| ingestion_exception | One finding on a source file and logical row | Foreign key to file, severity, issue code and rejected indicator. |

See the [source mapping](source-to-target-mapping.md) and [KPI definitions](kpi-definitions.md) for calculation and scale contracts.

## Phase 2.2 integration snapshot

The [extended retail schema](../sql/migrations/003_extended_retail.sql) keeps a local source row key on each observation. SKU, store and date form a candidate business key audited independently of the physical source row key. `extended_product` and `extended_store` contain independent master records. `extended_issue` and `extended_rejected` point to source records for review. `catalog_snapshot` stores independent assortment observations in source currency and has no quantities or demand fields. `planning_assumption` stores versioned scenario parameters with ASSUMPTION provenance. Phase 2 Fashion and historical Beauty retain their own tables. The private manifest links sources to their snapshot and checksum.
