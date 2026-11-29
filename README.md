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
