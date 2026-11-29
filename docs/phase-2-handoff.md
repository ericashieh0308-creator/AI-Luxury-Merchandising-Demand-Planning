# Phase 2 handoff

The enterprise ingestion pipeline builds private SQLite snapshots for Fashion Retail Planning and Beauty Intelligence. Synthetic Luxury Beauty Planning continues through the Phase 1 demo; compatible fictional Phase 2 files also exercise the complete enterprise ingestion path. The domains retain separate fact tables and SKU namespaces. M5 is an inactive historical candidate.

## Windows execution

Install Python 3.12 with the Windows Python Launcher. From the repository root in PowerShell:

```powershell
# Optional, runs without third-party data or Python packages
.\scripts\run_phase2.ps1 -Fixture

# Complete ingestion using default local folders
.\scripts\run_phase2.ps1

# Complete ingestion using an original Cosmetics ZIP and alternate local paths
.\scripts\run_phase2.ps1 -Fashion 'D:\Planning\Fashion' -Cosmetics 'D:\Planning\Beauty.zip' -Config 'config\ingestion.toml'
```

The wrapper reuses or creates `.venv`. For PyCharm, select that interpreter and run module `scripts.ingest_phase2` from the repository root. The standard library is sufficient. If script execution is disabled by local policy, use `py -3.12 -m scripts.ingest_phase2` directly. The same module runs on Linux. To run QA in a PyCharm or PowerShell venv, install `requirements-dev.txt`, run `python -m pip check` and run `python -m pytest -q`.

```text
data/raw/
  fashion/
    retail_sales_ml_apl.csv
    retail_inventory_ml_apl.csv
  cosmetics/
    archive.zip
    # or all five loose CSVs:
    2019-Oct.csv
    2019-Nov.csv
    2019-Dec.csv
    2020-Jan.csv
    2020-Feb.csv
```

Review publisher terms before obtaining the [fashion files](https://data.mendeley.com/datasets/27x8mjm8k4/1) and [beauty files](https://www.kaggle.com/datasets/mkechinov/ecommerce-events-history-in-cosmetics-shop). Open the publisher's versioned listing, document depositor, version and terms, then use the publisher's authorized download. The format contract is UTF-8 comma-delimited CSV with headers. Supply an ignored `config/ingestion.local.toml` copied from the template if the verified field names or source conventions differ. Set verified currency, return policy, date formats, stock status pool and interval convention independently. Confirm cost totals and price scaling before enabling stock-cost metrics. An unset analysis cutoff defaults to the last accepted fashion sales day. Files used in one run should be immutable.

## Read the results

The command prints the snapshot path under the ignored `output/phase2/`. Start with `executive-quality.md` and `quality.json`, then review `completeness.json`, `reconciliation.json`, and `forecast-readiness.json`. Counts and sums can balance for accepted rows while the source is incomplete. Incomplete fashion sales or exact duplicate candidates withhold aggregated normalized KPI values. JSON null signals unavailable measures, with missing observation periods reported separately. The database retains severity and file/row references for exceptions. Fatal schema or structural errors emit a CRITICAL JSON message on stderr, return nonzero and leave no completed snapshot.

A matching input/config/implementation checksum reuses a completed snapshot. Interrupted builds restart from the source files. One original ZIP is hashed as a whole and processed one member at a time without extraction. The free-space estimate is a preflight heuristic, with four times uncompressed bytes plus 64 MiB as a starting point. Private snapshots and local reports must remain private.

## Verified and pending

On Linux, all 30 pytest cases passed with Python 3.12, including the 20 Phase 1 cases. The Phase 2 fixtures include 141 fashion sales/return records, one open-ended stock interval and five beauty purchase events. Accepted source records and database summaries reconcile, and normalized financial group totals reconcile to the database. Baseline readiness in the clean fixture supports the configured four-week horizon; eight and twelve are withheld. Exception-path fixtures test overlaps, gaps, zero/negative stock, multiple statuses, invalid and ambiguous dates, return sign conflicts, duplicate retention and hierarchy conflicts. The Windows wrapper is configured in CI; PowerShell execution was unavailable in this cloud. There was no actual-data validation or performance benchmark.

Mendeley Data, DOI resolution and Kaggle publisher requests received outbound proxy 403 responses. The fashion DOI and expected filenames are project inputs. Actual data headers, depositor, exact license, publication permissions, currency, return signs and interval semantics remain unverified. The production settings withhold affected KPIs by default. Third-party exports remain disabled.

Phase 3 synthetic model development can begin. For real-series modeling, first run authorized local files, resolve critical and high issues, verify scenario-independent source grain and coverage, approve thresholds, and confirm known-at feature timestamps. An eligibility flag indicates chronological sample availability and does not certify what was known at forecast origin.
