# Phase 2.2 integration and forecasting readiness

## Run on Windows
The current default is fast core ingestion. See the [Phase 2.3 handoff](phase-2-3-handoff.md) for independent optional workflows and cache behavior.

From the existing development branch checkout, run the following PowerShell command for production CSV ingestion. It stops for local changes except the known untracked local configuration file. The fast-forward merge also refuses to overwrite ignored files.

```powershell
if ((git branch --show-current) -ne 'build/merchandising-demand-intelligence' -or (git status --porcelain | Where-Object { $_ -ne '?? config/integration.local.toml' })) { throw 'Use the development branch and resolve other local changes first.' }; git fetch origin build/merchandising-demand-intelligence; if ($LASTEXITCODE -ne 0) { throw 'Fetch failed.' }; git merge --ff-only --no-overwrite-ignore FETCH_HEAD; if ($LASTEXITCODE -ne 0) { throw 'Fast-forward update failed. Local files were preserved.' }; .\scripts\run_phase22.ps1 -CsvOnly
```

The script checks the Windows Downloads known folder, this repository's `data/`, and a sibling `Luxury-Beauty-Commercial-Intelligence/data/`. It also accepts `-Search`, `-Downloads`, and explicit file paths through `-Csv`, `-Parquet`, `-Sales`, `-Inventory`, `-Cosmetics`, and `-Catalog`. Explicit paths resolve ambiguous downloads. Original files are read in place. Supply `-DryRun` to inspect selected headers, mappings, sample checks, and disk requirements without hashing or writing a snapshot. An unmapped primary schema reports the available headers. Supply `-Fixture` to run with fictional inputs and no downloads.

The wrapper creates or reuses a Python 3.12 virtual environment. When the retail input requires Parquet, it installs the pinned optional reader if missing. The direct Python entry point is `python -m scripts.ingest_phase22`. To enable Parquet for that entry point, install `requirements-parquet.txt` into the same environment. The supplied Extended Retail headers and the canonical fixture headers are recognized automatically. An explicitly requested `-Config` file can still override mappings and is merged over the defaults. The known `config/integration.local.toml` file is preserved and remains opt-in. Pass `-FashionConfig` for existing verified Phase 2 settings.

| Domain | Input | Behavior |
|---|---|---|
| Extended Retail | `sales_txn.csv`, `sales_txn.parquet`, or both | Required. CSV wins by default. If both are present, compare before loading exactly one. |
| Fashion Retail | `retail_sales_ml_apl.csv` and `retail_inventory_ml_apl.csv` | Independent optional Phase 2 feeds. Stock-only loads need an explicit cutoff. |
| Historical Beauty | Original complete ZIP or five loose monthly Cosmetics CSVs | Stream the archive without extraction. Partial loose sets can be profiled but fail the coverage gate. Counts are events. |
| Contemporary Beauty | Existing authorized Project 1 catalog export | Auto-discover `sephora_catalog.csv`, `sephora_catalog_2026_11.csv`, or `sephora_november_2026.csv`; use `-Catalog` for other names. Only assortment, price, promotion and attributes are supported. |
| Synthetic Luxury Planning | Versioned `config/planning_scenarios.toml` | Explicit ASSUMPTION values for lead time, MOQ, budget, open-to-buy, service, carrying cost, launches, promotion, sell-in/out and working capital. |

A valid primary run can complete when optional inputs are missing or have a rejected schema. Automatic discovery stops on ambiguous primary file matches. Ambiguous or unreadable optional inputs are reported independently. Purchases divided by views is an event ratio and can exceed 100%. Customer-level conversion requires verified session or cohort attribution and is not derived here.

## Source mapping and controls

The tentative primary grain is SKU × store × observation date. The four required mapping keys are `day`, `sku`, `store`, and `units`. Optional fields map hierarchy, product and store attributes, financial amounts, discount, inventory, lifecycle and anomaly fields. See [integration configuration](../config/integration.toml). Use ISO dates or configure `date_formats`. Amounts use integers scaled by 10,000; the discount-rate default expects a fraction. Set `discount_rate_is_percent = true` only for verified percentage points. Amount and unit fields with invalid precision or values stay visible as issues. Missing optional fields are reported separately from blank values. Accepted and rejected rows keep local source pointers and raw values.

Currency, unit, return treatment, grain, complete panel semantics and historic inventory timing require separate evidence. Defaults withhold affected readiness or commercial conclusions. Verified signed net records with negative sales are identified as return or negative observations and excluded from nonnegative demand characterization. Overlapping or duplicate daily business keys remain visible and incomplete for the affected period. Zero sales alongside verified zero historical stock are classified as potential stockout observations. Negative stock and out-of-range discounts are flagged without repair. Aging, dead stock, turnover, days and weeks of inventory, overstock, discount exposure and replenishment priority require the inputs documented in the reconciliation report before calculations can be approved.

The SQLite database uses separate domain tables and independent identifier namespaces. The private manifest records source SHA-256, selected input, implementation and configuration. CSV/Parquet equivalence compares column names and all rows as a disk-backed, order-independent multiset after scalar-to-text normalization. Lexical differences, including leading zeros and decimal formatting, fail conservatively. Disk space is estimated before a build. Identical inputs, implementation and settings reuse a completed content-addressed snapshot. Failed builds leave no completed snapshot. An interrupted build restarts from the original files.

## Demand and temporal readiness

Demand characterization uses valid nonnegative observed sales days. ADI divides characterized days by positive-sale days. CV squared divides the population variance of positive observations by the squared positive mean and requires at least two positive values. Thresholds are ADI 1.32 and CV squared 0.49. Low/low is Smooth, high/low is Intermittent, low/high is Erratic, and high/high is Lumpy. These are sales-pattern diagnostics. Missing days are counted without zero fill, inactive days are shown separately, and available assortment flags are source-reported.

Test 4-, 8- and 12-week horizons at SKU, SKU-store, category, store and total. Aggregates use a conservative fixed roster from observed pairs. A week needs seven valid days, and every member must contribute once per day. Require 12 training weeks, three development origins, a terminal contiguous run, and a horizon-sized independent holdout after development. Annual recommendations also require 104 training weeks before evaluation. The registry excludes latest stock, aging, last sale, replenishment date, discontinuation, historical stock and realized discount fields from historical features until effective and availability times are independently verified. The exported daily and weekly tables contain observations, and no point-in-time feature matrix is produced.

## Output and evidence

Open `executive_data_readiness.md` first in the private snapshot under `output/phase22/`. Review `source_profile.json`, `data_quality_report.json`, `reconciliation_report.json`, `demand_characterization.csv`, `forecasting_readiness.csv`, `feature_availability_registry.csv`, `inventory_anomaly_summary.csv` and `source_governance_report.json`. The jurisdiction, exact terms, depositor and schema of Extended Retail remain unverified. Zenodo returned a proxy 403. Reported preliminary counts and date ranges were not used as validation totals. Project 1 sources were unavailable in this workspace. Keep all snapshots private; use the existing synthetic public-demo control for approved aggregates.

Phase 3 can use synthetic fixtures to design experiments. Real-source model eligibility requires successful local ingestion, source-rights and business-semantics review, and independent verification of availability timestamps. The diagnostics do not establish forecasting accuracy.

## Resolve an Extended Retail format conflict

Strict comparison remains the default when both formats are discovered. A mismatch reports differing column names, malformed structure, differing row counts, or differing normalized values. For equal-count value mismatches, inspect null representation, date formatting, precision, and substantive values. The comparison does not infer which difference caused the mismatch.

The Windows command above uses `-CsvOnly` and records the reported discrepancy as unresolved. The equivalent Python flag is `--csv-only`. The run requires a CSV and excludes Extended Retail Parquet from discovery, hashing, and comparison. Optional Fashion, Historical Beauty, and Sephora inputs remain available. The source governance report and manifest record the selected file and unresolved comparison. Both originals stay in place.

## Production schema preflight

Before hashing, ingestion validates the effective configuration, resolves source headers, reads up to 64 records per available input, and checks the disk estimate. The report records encoding, null tokens, and sample warnings for dates, numeric fields, and indicators. Structural failures block the primary source or exclude only the affected optional input. The full load still validates and reconciles all accepted records. Preflight samples do not certify an entire file.

The production profile maps `TXN_DT`, `PRODUCT_NO`, `STORE`, and `QTY_SOLD` to the required fields. It also recognizes the supplied hierarchy, financial, stock, and time-dependent fields. Identifiers retain their original text, including leading zeroes. Unambiguous date, numeric, and indicator formats are accepted while original fields remain in the private snapshot. Unverified discount rates are retained in raw fields. Return flags are profiled without assigning a signed accounting policy. Currency, stock timing, and panel semantics remain unverified by default. Historical feature and publication restrictions continue to apply.

The previous CLI only loaded the local file when passed explicitly. An explicit override replaced the whole configuration, and the TOML reader did not accept a UTF-8 BOM. These are reproducible failure modes. The exact contents of the user's local override were unavailable. An explicit partial override now layers over the default configuration and accepts a UTF-8 BOM.
