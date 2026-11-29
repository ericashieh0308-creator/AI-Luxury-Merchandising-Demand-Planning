# Phase 6 presentation products

## Build on Windows

Run the following single command from the development checkout. It preserves the known local config and refuses a merge that would overwrite ignored files. The wrapper installs the pinned presentation dependencies in the existing virtual environment and builds without source reingestion or forecast retraining.

```powershell
if ((git branch --show-current) -ne 'build/merchandising-demand-intelligence' -or (git status --porcelain | Where-Object { $_ -ne '?? config/integration.local.toml' })) { throw 'Use the development branch and resolve other local changes first.' }; git fetch origin build/merchandising-demand-intelligence; if ($LASTEXITCODE -ne 0) { throw 'Fetch failed.' }; git merge --ff-only --no-overwrite-ignore FETCH_HEAD; if ($LASTEXITCODE -ne 0) { throw 'Fast-forward update failed. Local files were preserved.' }; .\scripts\run_phase6.ps1
```

The command prints the completed directory under `output/phase6/`. The public workbook is `public/Luxury_Merchandising_Demand_Planning.xlsx`. The public PBIP is `public/PowerBI/Luxury_Merchandising.pbip`. The manifest, reconciliation report, and KPI registry are at the package root. When an eligible existing Phase 4–5 actual descriptive package is available, a separate `private/` directory contains a workbook, a PBIP with a disconnected descriptive extract, and `private_data.json`. The public build never reads that extract. Completed packages with verified artifact hashes are reused.

## Launch Streamlit

Run `.\.venv\Scripts\python.exe -m streamlit run streamlit_app.py` from the repository root. Repository-root `requirements.txt`, `.streamlit/config.toml`, the entry point, and the approved synthetic JSON bundle are sufficient for Streamlit Community Cloud. Select Python 3.12. No service, credential, external data, or deployment is required. The application has eleven pages and downloads only projected synthetic reports. The scenario form uses the existing planning engine and recalculates all three policies after Run Scenario. The Copilot is deterministic and cannot place orders. For local private analysis only, set `PHASE6_PRIVATE_DATA` to the generated private JSON before launch. Do not set it in public deployment.

The public bundle is projected from isolated repository fixtures and validated by a strict filename and column allowlist, provenance controls and SHA-256. Regenerate that committed bundle only with the fixture-only generator. The reported Windows pipeline outputs were not accessed here. Actual production forecasting and planning remain unsupported and the CSV/Parquet discrepancy remains open.

## Native verification

Open the workbook in desktop Excel. Confirm the dashboard and audit cells at default inputs. Change the volume or price factor on sheet 03, force recalculation, and compare the resulting P&L with the model equations. Restore the inputs. Excel stores native formulas, input validation and cached default values. Scenario and policy quantities are model outputs; use Streamlit to reoptimize. Cloud verification checks formula references, reconciles workbook caches and independently checks the financial bridges. Native Excel recalculation has not been run here.

Run `.\.venv\Scripts\python.exe -m scripts.configure_powerbi --open` to open a separate local validation copy of the newest public PBIP. To verify a generated private PBIP, pass its directory with `--project`. The script sets the local Power Query parameter in that copy and preserves the portable original. In Power BI Desktop, enable PBIP and enhanced PBIR support if prompted, select Refresh, then check all 12 pages and compare the four executive cards against `cross_platform_reconciliation.csv`. Validate slicers on detail pages, inspect label clipping, and confirm source paths point only to the configured Data folder. The generated project uses a native by-path report and TMDL semantic model. The static validator checks geometry, field bindings, relationships, model columns, DAX references, and Power Query source paths using offline structural checks. Native Desktop opening, rendering, refresh and DAX execution have not been run here.

## Units and filter scope

The executive defaults use base optimized forward monthly finance and the matched base holdout for policy comparisons. Cost open-to-buy uses the cost valuation basis. Ending investment uses the latest monthly position. Major ratios aggregate their numerators and denominators. Holdout MAE is an equal-weight average of 12-week SKU-store MAE. Power BI detail amounts carry cents in their column names, while currency measures use USD. Undefined denominators and missing bounds remain blank. Observed amounts stay in source scale and may have unknown currency. The disconnected observed table cannot propagate to synthetic finance.

The bundle, workbook and BI facts share the KPI registry. Exported Power BI finance contains monthly rows only. Evaluation and policy distinguish forward and holdout records. Product, store, date, scenario and policy dimensions have unique keys and single-direction relationships. The generated dictionary lists composite fact grains. Forecasts and policy comparisons are scoped separately, and no actual and synthetic results are added together.

The three products support Phase 7 integration design. Native Excel and Power BI sign-off remains a Windows task. No portfolio PDF, LinkedIn post, or public deployment is part of Phase 6.

For an existing build affected by missing Power BI metadata, use the [Phase 6.1 Power BI-only repair](phase-6-1-power-bi-repair.md).
