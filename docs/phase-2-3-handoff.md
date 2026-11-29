# Phase 2.3 fast core ingestion

The default Phase 2.3 workflow reads Extended Retail CSV and the available Fashion Retail feeds. It does not inspect Cosmetics archives or catalog files. This limits the work required to establish whether the core retail data supports financial reconciliation, demand characterization, and forecast eligibility. CSV remains authoritative for the run, and the CSV/Parquet discrepancy remains open.

## Windows execution

Run this single command from the repository root. It permits the existing untracked local integration configuration and refuses to overwrite ignored files during the fast-forward update. Existing source files and configuration overrides stay in place.

```powershell
if ((git branch --show-current) -ne 'build/merchandising-demand-intelligence' -or (git status --porcelain | Where-Object { $_ -ne '?? config/integration.local.toml' })) { throw 'Use the development branch and resolve other local changes first.' }; git fetch origin build/merchandising-demand-intelligence; if ($LASTEXITCODE -ne 0) { throw 'Fetch failed.' }; git merge --ff-only --no-overwrite-ignore FETCH_HEAD; if ($LASTEXITCODE -ne 0) { throw 'Fast-forward update failed. Local files were preserved.' }; .\\scripts\\run_phase22.ps1 -Mode core -CsvOnly
```

Historical Beauty and Sephora can run independently with the same wrapper in `-Mode beauty` or `-Mode catalog`. Neither mode requires Extended Retail or Fashion. Use `-Mode all` to opt into the combined workflow. Both optional workflows retain the existing preflight, source isolation, and publication controls.

## Reports and interruption recovery

Start with `executive_data_readiness.md` in the printed private snapshot directory. It reports date coverage, load and quarantine counts, unknown return indicators, and series and horizon eligibility. Review the detail reports for preflight format issues, financial reconciliation, demand characterization, and feature eligibility. The complete return profile in `return_indicator_profile.json` reports exact source tokens, frequencies, and recognition status. The full-column profile runs before Extended Retail transformation. Only explicit boolean forms and unambiguous return labels map automatically. Unknown tokens remain unmapped, and recognized flags establish no accounting sign convention.

Source caches are keyed by content hashes, relevant configuration, implementation, and provenance. Fashion sales and inventory share a cache because the inventory cutoff and reporting universe depend on sales. Each successful domain cache is promoted from a staging directory after reconciliation and foreign-key checks. Completed domains survive an interrupted composite run and can be reused. An interrupted domain or composite is never promoted. Hashes still run for selected files, and cached SQLite data and artifacts are copied into the assembled private snapshot. Cache directories remain under the ignored output location and require additional local storage.

The CLI reports elapsed time for hashing and ingestion. Extended Retail reports percentage and approximate remaining time once the complete record count is known. Optional streams with unknown totals report processed records and elapsed time.

## Measured development benchmark

The baseline profiler identified Extended Retail row transformation and Historical Beauty parsing as the largest stages. Repeated master data lookups and readiness panel construction were also visible costs. The implementation batches fact writes, caches conflict-free master lookups, and groups SKU-store days once for the readiness panels.

A single Linux synthetic comparison used 60,000 Extended Retail rows, 150,000 Beauty rows, and small Fashion and catalog fixtures. The previous all-source workflow took 13.50 seconds. The new cold core workflow took 5.60 seconds while excluding Beauty and the catalog. After changing only the Fashion inventory input, core rebuilt the composite in 0.50 seconds and reused the validated Extended Retail cache. These measurements compare different workloads and show the effect of exclusion and cache reuse on this fixture. They do not establish a Windows runtime or a speedup for the user's 2.4 GB source.

The actual Windows sources and return values were unavailable in the cloud. Use the local report to establish their actual coverage, reconciliation, and return conventions before Phase 3. Temporal features with unverified availability remain excluded.
