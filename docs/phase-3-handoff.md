# Phase 2.4 and Phase 3 handoff

## Windows workflow

Run this command from the repository root. It permits the known untracked local configuration, and the merge refuses to overwrite ignored files. The workflow opens the latest valid actual CSV-authoritative core snapshot, validates its contents, resolves readiness, runs eligible experiments, and completes separate synthetic validation. It leaves existing source files, configuration, and snapshots in place.

```powershell
if ((git branch --show-current) -ne 'build/merchandising-demand-intelligence' -or (git status --porcelain | Where-Object { $_ -ne '?? config/integration.local.toml' })) { throw 'Use the development branch and resolve other local changes first.' }; git fetch origin build/merchandising-demand-intelligence; if ($LASTEXITCODE -ne 0) { throw 'Fetch failed.' }; git merge --ff-only --no-overwrite-ignore FETCH_HEAD; if ($LASTEXITCODE -ne 0) { throw 'Fast-forward update failed. Local files were preserved.' }; .\\scripts\\run_phase3.ps1 -Mode standard -Workers 2
```

The Windows wrapper uses Python 3.12 and the standard library. It has quick, standard, and research modes. Per level and horizon they schedule at most 2, 12, and 36 eligible series respectively, in deterministic key order. The development origin caps are 8, 16, and 32, subject to the configured minimum. This is a portfolio sample of eligible series. Full eligibility and exclusions remain visible. CPU workers are configurable from one to eight. The Python entry point also supports an explicit snapshot path or snapshot root. If no valid actual snapshot is present, the workflow reports that status and runs synthetic validation. It does not reingest actual files or open Beauty or Sephora datasets.

## Snapshot and source evidence

Validation recomputes the manifest identity, confirms the selected CSV checksum is recorded, checks SQLite and foreign-key integrity, and reconciles row counts, quarantine counts, date bounds, parsed units, revenue, and COGS against the snapshot reports. A SHA-256 digest of the snapshot database keys the local evidence cache. These checks establish internal consistency and identity; they do not recertify the current raw file or publisher definitions.

The audit cross-tabulates exact return tokens against signs of recorded quantity, revenue, COGS, discount amount, discount rate, on-hand inventory and sales type. It separates missing or invalid fields from explicit zeros. A candidate `-1` non-transaction state contributes zero only if every occurrence has recorded zero quantity, at least one corroborating zero financial value, and no contradictory quantity, discount, or financial evidence. A candidate `0` regular sale needs consistent nonnegative quantity and revenue. An ambiguous or contradictory state is excluded. Code `1` contributes no target value and is audited separately, including explicit return labels and signed values. Return rows do not become zero-sale observations. Original tokens remain in the snapshot and audit output. Production use remains blocked for the observed source while business definitions and source verification are unresolved.

Every weekly point requires seven usable dates and one unambiguous record per roster member per date. Aggregate series are evaluated on their own coverage without inheriting a member's horizon eligibility. The fixed observed roster is conservative and is not evidence of active assortment dates. The audit reports internal gaps, duplicate keys, date bounds, explicit activity where available, discontinued flags, and possible stockout-related zeros. Stock-constrained sales remain observed sales. The CSV/Parquet discrepancy and third-party publication restrictions remain in effect.

## Model evaluation

At the weekly level, evaluate naive, seasonal naive, moving average, historical mean, simple exponential smoothing, Holt, damped-trend ETS, Croston, SBA, TSB, conditional seasonal AR (a restricted SARIMA), and deterministic gradient-boosted regression stumps. Candidate selection uses training-only ADI, CV squared, positive observations, and coverage. Annual candidates require two prior seasonal cycles. Croston-family candidates are reserved for sparse demand patterns. Research mode may test a naive and moving-average blend, which must beat the strongest individual model by more than 1% on development MAE and win on a majority of development origins.

Development uses expanding windows. Select the champion by development MAE with a 0.5% simplicity tolerance. The independent terminal holdout stays outside model selection and interval calibration. Forward forecasts refit the same selected model after the holdout has been scored. Historical transformations use only past target lags and deterministic time ordering. No inventory, realized discount, replenishment or discontinuation feature enters the model.

MAE is the mean of absolute errors. RMSE is the square root of mean squared error. WAPE divides total absolute error by total absolute actual quantity. MASE scales MAE by the mean absolute one-step naive difference in training. Development MASE averages defined fold scores. Bias is the mean of prediction minus actual. Forecast Value Added is naive MAE minus champion MAE on matched development or holdout observations. Missing actuals are omitted from metrics; zero denominators or undefined metrics remain blank. Intervals use finite-sample empirical absolute-residual ranks at 90% per lead, with at least nine nonoverlapping calibration blocks after selection. Bounds are clipped at zero. Coverage is the share of applicable holdout actuals within the bounds. Serial dependence and small samples limit interpretation. Insufficient observations yield blank bounds.

## Forecast data contract for later phases

| Output | Grain and intended use |
|---|---|
| `forecast_predictions.csv` | Snapshot, target, level, series key, store key, horizon, origin, forecast step and target week. Contains point forecast and optional bounds, plus analysis status and input provenance. |
| `rolling_backtest_results.csv`, `holdout_evaluation.csv` | Same series and horizon keys with model and phase, training dates, predictions, actuals, and residuals. Holdout includes matched naive predictions. |
| `forecast_accuracy.csv`, `model_leaderboard.csv`, `champion_model_registry.csv` | Horizon-specific holdout metrics, development evidence, and selection rationale. Do not pool overlapping horizons without a distinct reporting design. |
| `demand_pattern_summary.csv`, `forecast_bias_summary.csv`, `forecast_value_added.csv`, `forecast_uncertainty.csv` | Supporting model, series, and uncertainty diagnostics. |
| `forecast_exception_report.csv`, `forecast_target_registry.csv`, `forecast_model_manifest.json` | Exclusion explanations, target definitions, provenance, reproducibility settings and export policy. |
| `forecast_planning_signals.csv` | Horizon sales outlooks in source scale, with inventory and financial actions withheld until operational inputs are verified. |

Uncertainty and holdout accuracy must be attached to the same model, horizon and series. Forecasts across hierarchy levels are independently estimated and are not guaranteed to add up. Phase 4 needs verified units, inventory timing, operational costs, and production-ready forecast evidence. Phase 6 should preserve the target, provenance, analysis status and null semantics in every display. The forecasting reports are private. The existing synthetic publication controls still apply.

Read `executive_readiness_resolution.md` and `executive_forecasting_report.md` in the printed private directories. Evidence and panels are cached. Per-series checkpoints survive interruption and resume without retraining successful experiments. Forecast manifests are written after the corresponding CSV outputs. The reported Windows baseline of 491,857 rows over December 31, 2023 through April 20, 2026 was provided by the user. The user reported zero quarantines, 0 of 3,696 eligible combinations, and raw return counts of 462,376 for `-1`, 28,493 for `0`, and 988 for `1`. Those rows and their model performance were not independently accessed in the cloud. Zenodo returned a proxy 403.
