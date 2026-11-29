# System architecture

```mermaid
flowchart LR
    R["External files, gated by rights"] --> P["Local source profiling"]
    S["Versioned synthetic generator"] --> Q["Normalized records and quality gates"]
    P -. "Future approved adapter" .-> Q
    Q --> D["SQLite dimensions and sales fact"]
    Q --> A["Local quality report"]
    D -.-> F["Forecast and independent evaluation"]
    F -.-> I["Replenishment and inventory simulation"]
    I -.-> M["Merchandise finance and optimization"]
    M -.-> C["Evidence, approvals and reporting"]
    S --> E["Synthetic aggregate export gate"]
```

Use standard-library CSV streaming and SQLite STRICT tables for Phase 1. SQLite is portable to Windows and sufficient for schema checks and compact extracts. Generate validated tables in memory during the demo. Add DuckDB with Parquet only if representative profiling shows CSV or SQLite import/storage/query bottlenecks. Parquet offers typed, compressed, column-selective scans, while DuckDB supports analytical scans without a database service. Keep SQLite as the portable contract at the reporting boundary until an alternative is validated.

Each fact joins dimensions on a unique key, with dimension-to-fact filter direction. Flatten brand/category attributes onto product for Power BI. Future cross-fact comparisons aggregate separately to shared grain, such as SKU/week/scenario/currency. Use source-namespaced product identifiers and separate facts for events, projections and decisions.

| Path | Purpose |
|---|---|
| config, src/data, src/validation, sql, scripts, tests | Source registry, executable ingestion feasibility, validation and schema |
| data/{raw,staging,processed,synthetic,reference} | Private input, validated intermediates, analytical data, generated demo and approved local lookups |
| src/{forecasting,merchandising,inventory,finance,optimization,ai,reporting} | Future modules with boundaries documented in methodology specs |
| notebooks, models, output | Exploration, local model artifacts, generated results |
| dashboard/{powerbi,streamlit}, excel, reports, portfolio, assets | Deliverable definitions, future implementations and approved media |
