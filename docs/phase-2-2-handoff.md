# Phase 2.2 integration and forecasting readiness

## Run on Windows

From the existing development branch checkout, run this PowerShell command. It stops if the branch differs or the worktree has local changes. The update accepts only a fast-forward.

```powershell
if ((git branch --show-current) -ne 'build/merchandising-demand-intelligence' -or (git status --porcelain)) { throw 'Use a clean checkout of the development branch.' }; git pull --ff-only origin build/merchandising-demand-intelligence; if ($LASTEXITCODE -ne 0) { throw 'Update failed. Resolve Git status before running ingestion.' }; .\scripts\run_phase22.ps1
```

The script checks the Windows Downloads known folder, this repository's `data/`, and a sibling `Luxury-Beauty-Commercial-Intelligence/data/`. It also accepts `-Search`, `-Downloads`, and explicit file paths through `-Csv`, `-Parquet`, `-Sales`, `-Inventory`, `-Cosmetics`, and `-Catalog`. Explicit paths resolve ambiguous downloads. Original files are read in place. Supply `-DryRun` to inspect selected headers, mappings and SHA-256 values. An unmapped primary schema reports the available headers. Supply `-Fixture` to run with fictional inputs and no downloads.

The wrapper creates or reuses a Python 3.12 virtual environment. When the retail input requires Parquet, it installs the pinned optional reader if missing. The direct Python entry point is `python -m scripts.ingest_phase22`. To enable Parquet for that entry point, install `requirements-parquet.txt` into the same environment. The requested one-command path uses the default mapping. If headers differ, copy the template to ignored `config/integration.local.toml`, map the keys against the actual file, and supply it with `-Config`. Pass `-FashionConfig` for existing verified Phase 2 settings.

| Domain | Input | Behavior |
|---|---|---|
| Extended Retail | `sales_txn.csv`, `sales_txn.parquet`, or both | Required. CSV wins by default. If both are present, compare before loading exactly one. |
| Fashion Retail | `retail_sales_ml_apl.csv` and `retail_inventory_ml_apl.csv` | Independent optional Phase 2 feeds. Stock-only loads need an explicit cutoff. |
| Historical Beauty | Original complete ZIP or five loose monthly Cosmetics CSVs | Stream the archive without extraction. Partial loose sets can be profiled but fail the coverage gate. Counts are events. |
| Contemporary Beauty | Existing authorized Project 1 catalog export | Auto-discover `sephora_catalog.csv`, `sephora_catalog_2026_11.csv`, or `sephora_november_2026.csv`; use `-Catalog` for other names. Only assortment, price, promotion and attributes are supported. |
| Synthetic Luxury Planning | Versioned `config/planning_scenarios.toml` | Explicit ASSUMPTION values for lead time, MOQ, budget, open-to-buy, service, carrying cost, launches, promotion, sell-in/out and working capital. |

A valid primary run can complete when optional inputs are missing or have a rejected schema. Automatic discovery stops on ambiguous file matches. Purchases divided by views is an event ratio and can exceed 100%. Customer-level conversion requires verified session or cohort attribution and is not derived here.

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

When a known discrepancy remains unresolved and CSV is authoritative for this run, append `-CsvOnly` to the Windows command above. The equivalent Python flag is `--csv-only`. The run requires a CSV and excludes Extended Retail Parquet from discovery, hashing, and comparison. Optional Fashion, Historical Beauty, and Sephora inputs remain available. The source governance report and manifest record the selected file and unresolved comparison. Both originals stay in place.
