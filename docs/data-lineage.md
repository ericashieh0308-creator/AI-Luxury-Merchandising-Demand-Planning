# Data lineage

```mermaid
flowchart LR
  F["Fashion sales and inventory CSVs"] --> H["SHA256 and immutable file ledger"]
  B["Beauty ZIP or five monthly CSVs"] --> H
  H --> N["Schema, normalization and exception checks"]
  N --> S["Private SQLite facts and domain dimensions"]
  S --> Q["Completeness and accepted-record reconciliation"]
  S --> A["Daily and weekly observations"]
  S --> K["Commercial and inventory metrics"]
  A --> R["Rolling-origin coverage diagnostics"]
```

The manifest carries file names, SHA256 and its byte scope, configured semantics, implementation fingerprint and input provenance. Every accepted fact and row-level exception points to a file ID and logical CSV row number starting at two. Exact duplicate signatures are calculated over mapped original fashion fields. Beauty uses a privacy-safe normalized signature, excludes user/session identifiers, and reports candidates rather than declaring duplicates proven. No cross-source identifier joins are used.

Observation extracts carry effective observation dates and input provenance. Gaps are absent periods, with explicit internal missing-day and missing-week counts. A row with verified zero gross and returned units is a recorded zero at its reported grain. Source exhaustiveness, true demand and absent-row zero sales remain unverified. Beauty purchase-event rows are counts of logged events. Other events can establish some SKU activity without proving exhaustive purchase capture.

Period sales type, actual sales, returns and endpoint inventory are historical observations. Future-realized values are excluded by cutoff and may enter future features only after verifying their available dates. The as-of helper excludes unknown publication dates and rows effective or available after origin. Exported observation panels have no certified available date. Rolling diagnostics count only contiguous completed weeks with all seven days represented at the requested grain, reserve a final horizon-sized holdout, and require minimum training and development origins. One-year coverage flags do not establish annual seasonality.
