# AI-Assisted Luxury Merchandising & Demand Planning

Phase 1 defines the data and decision architecture for SKU-level demand planning, replenishment and merchandise finance. It includes a deterministic synthetic demo, a transaction quality gate, a SQLite sales model and a local cosmetics CSV profiler. The planning specifications cover the forecasting, optimization and decision workflows.

All demo transactions are fictional. Beauty and luxury retailers inform the industry context only. The project has no affiliation with them and uses no proprietary company data.

## Run locally

From the repository root in Windows PowerShell (the Python Launcher requires Python 3.12 installed):

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m scripts.validate_demo
Get-Content output/demo-quality.json
```

The equivalent POSIX commands use `python3.12 -m venv .venv` and `.venv/bin/python` for each Python command. In PyCharm, select the existing virtual environment under `.venv` and run modules from the repository root. The synthetic run requires no network or credentials after setup.

- [Phase 1 handoff](docs/phase-1-handoff.md) and [acceptance criteria](docs/acceptance-criteria.md)
- [Project charter](docs/project-charter.md), [business requirements](docs/business-requirements.md) and [roadmap](docs/development-roadmap.md)
- [Architecture](docs/system-architecture.md), [data dictionary](docs/data-dictionary.md), [dataset evaluation](docs/data-source-evaluation.md) and [governance](docs/data-governance.md)
- [Forecasting](docs/forecasting-methodology.md), [merchandising](docs/merchandising-methodology.md), [inventory](docs/inventory-methodology.md), [finance](docs/financial-planning-methodology.md) and [optimization](docs/optimization-methodology.md)
- [Copilot governance](docs/ai-governance.md), [deliverable specification](docs/dashboard-specification.md) and [validation strategy](docs/validation-strategy.md)

## Enterprise data engineering

Phase 2 adds fashion sales and stock-interval ingestion, streaming beauty event ingestion from CSV or ZIP, source reconciliation, commercial KPIs and forecast-readiness diagnostics. Fashion, beauty and the synthetic demo use independent data domains.

On Windows run `.\scripts\run_phase2.ps1 -Fixture` for the synthetic enterprise workflow or `.\scripts\run_phase2.ps1` for authorized local inputs. The workflow performs schema and quality checks, builds a private SQLite snapshot and writes machine-readable diagnostics under `output/phase2/`.

- [Phase 2 handoff and expected files](docs/phase-2-handoff.md)
- [Source-to-target mapping](docs/source-to-target-mapping.md), [lineage](docs/data-lineage.md) and [KPI definitions](docs/kpi-definitions.md)

### Multi-source integration and forecasting readiness

Phase 2.2 adds an independent Extended Retail ingestion path with CSV and optional Parquet comparison, five separated domains, intermittent sales diagnostics, and a temporal feature registry. Run `python -m scripts.ingest_phase22 --fixture` for the fictional end-to-end workflow. [Windows workflow, mapping and validation gates](docs/phase-2-2-handoff.md)

Phase 2.3 defaults to fast core ingestion for Extended Retail and Fashion. Historical Beauty and Sephora run independently on request. [Fast core command and readiness reports](docs/phase-2-3-handoff.md)

Phase 2.4 and Phase 3 reuse a validated core snapshot for return evidence, weekly readiness diagnostics, and controlled forecasting experiments. [Windows workflow and forecast data contract](docs/phase-3-handoff.md)

Phases 4 and 5 add private commercial analysis, synthetic inventory simulations, constrained purchasing, financial planning, and an evidence-grounded Planning Copilot. [Planning and reporting workflow](docs/phase-4-5-handoff.md)

Phase 6 delivers a 20-sheet Excel model, 12-page Power BI project, and 11-page Streamlit app. The app's default mode uses the approved synthetic bundle and needs no private files or credentials. [Presentation build, local launch, and native verification](docs/phase-6-handoff.md)
