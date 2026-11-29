# Phase 1 handoff

Development branch `build/merchandising-demand-intelligence`. Use `git rev-parse HEAD` for the exact checked-out commit and `git diff --name-status origin/main...HEAD` for its file inventory.

The [README](../README.md) provides exact PowerShell setup and validation commands. The [data source comparison](data-source-evaluation.md) documents the preferred Cosmetics case, independent M5 benchmark, UCI fallback, Olist and UCSD references, and provisional source facts. Rights and file contents need publisher verification. The synthetic workflow and SQLite model are independent of external access.

## Obtain local files

1. Open the publisher links in the source comparison. Review current terms before downloading. Do not enter credentials into the project or commit downloads.
2. For Cosmetics, use Kaggle's Download control after sign-in if required. Extract only needed monthly CSVs under `data/raw/cosmetics/`. Confirm filenames with the downloaded version. For example, for a file named `2019-Oct.csv` run:

   ```powershell
   .\.venv\Scripts\python.exe -m scripts.profile_cosmetics data/raw/cosmetics/2019-Oct.csv
   Get-Content output/cosmetics-profile.json
   ```

   Repeat for each monthly CSV and preserve the local profiles under distinct names if comparing. The profiler expects event_time, event_type, product_id and price. It counts purchase rows prior to deduplication. Resolve source timezone, currency and event uniqueness before normalization.
3. For M5, use the competition Data tab after accepting the rules when permitted. Place the supplied sales training, calendar and sell price CSVs in `data/raw/m5/`. Verify official split and filenames against the download. Preserve holdout files independently.
4. Optional Olist downloads stay in `data/raw/olist/`. Keep the original orders, item, product and category translation tables separate. For UCI fallback, obtain the publisher-provided workbook under `data/raw/uci/` and verify sheets, terms and currency. There is no implemented loader for these alternatives.
5. Record local file checksums with `Get-FileHash -Algorithm SHA256` and keep source terms, version and attribution evidence alongside the local files. Treat any unverified rights as a publication gate.

## Phase 2 readiness

The synthetic pathway can support baseline and inventory simulation development. Real-world model work requires authorized files, duplicate and SKU coverage analysis, and tested use rights. Short-history Cosmetics horizons are conditional. Independent M5 access and native Windows Power BI/Excel validation remain outstanding.

## Observed validation results

Linux cloud with Python 3.12.14. All 20 pytest cases passed, pip check succeeded, and the synthetic workflow produced a passing local JSON report. The fixture contains 277 simulated purchase records totaling 917 fictional units across 104 configured weeks. SQLite and the public aggregate reconciled with zero foreign-key violations and zero quality issues. The cosmetics profiler was exercised against a fictional CSV in tests. Native Windows, Power BI and Excel were not run here. The GitHub Actions matrix is configured for Windows and Linux.
