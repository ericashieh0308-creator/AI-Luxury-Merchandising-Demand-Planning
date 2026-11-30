# AI-Assisted Luxury Merchandising & Demand Planning

**Integrated Commercial Planning & Predictive Analytics Work Sample**

Erica Hsieh (Ya-Cheng Hsieh) · M.S. in Management & Analytics, New York University

How should a retail planner prioritize weekly purchases when sales are intermittent, supplier constraints limit the order, and finance must approve the inventory commitment? This independent portfolio connects data quality, SKU-store forecasting, replenishment, constrained buying, and open-to-buy in one decision workflow.

**[Launch Live Interactive Dashboard](https://ai-luxury-merchandising-demand-planning-ft8nsdzftultmtaoiyqkkk.streamlit.app/)** · **[Read the Ultimate 15-page Job Application Work Sample](portfolio/final/Erica_Hsieh_Luxury_Merchandising_Demand_Planning_Work_Sample.pdf)**

[Technical Integrated Work Sample — 15 pages](portfolio/final/Integrated_Commercial_Planning_Work_Sample.pdf) · [Two-page Executive Decision Brief](portfolio/final/Executive_Decision_Brief.pdf)

[Executive Decision Brief](portfolio/final/Executive_Decision_Brief.pdf) · [Role briefs](portfolio/final/README.md#role-briefs) · [Architecture](#architecture) · [Methods](#methods-and-governance) · [Interactive demo](portfolio/final/demo/demo-and-deployment.md)

## Decision evidence

| Matched synthetic holdout policy | Fill rate | Relevant cost |
|---|---:|---:|
| Baseline | 73.0% | $948.95 |
| Forecast-driven | 79.9% | $722.63 |
| Optimized | 79.9% | $722.63 |

Forecast-driven and optimized tied. Both increased simulated fill rate by 6.9 percentage points and reduced relevant cost by 23.8% versus baseline. The **separate forward base plan** modeled **58.3% gross margin** and **$865.00 ending inventory investment**.

## Architecture

```mermaid
flowchart LR
    A["Independent source domains"] --> B["Schema checks and reconciled SQLite snapshots"]
    B --> C["Private observed descriptive analysis"]
    D["Approved synthetic inputs"] --> E["Rolling-origin forecasts and holdout"]
    E --> F["Inventory simulation and constrained buying"]
    F --> G["P&L, open-to-buy, and scenario review"]
    G --> H["Excel, Power BI, Streamlit, and PDF exhibits"]
    H --> I["Evidence-linked actions and human approval"]
```

The platform supports ABC-XYZ segmentation, intermittent demand profiling, safety stock, reorder decisions, matched policy evaluation, and deterministic Copilot responses with evidence references. The stack includes Python 3.12, SQLite and SQL, Excel formulas and named assumptions, PBIP/PBIR/TMDL and DAX, Plotly, and Streamlit.

## Explore the deliverables

| Deliverable | What to review |
|---|---|
| [Portfolio PDFs](portfolio/final/README.md) | A 15-page work sample, two-page decision brief, and three one-page role briefs. The PDFs include programmatically generated analytical exhibits. |
| [20-sheet Excel model](docs/phase-6-handoff.md) | Reconciled KPI caches, editable assumptions, monthly and quarterly P&L, and open-to-buy bridges. |
| [12-page Power BI project](docs/phase-6-2-power-bi-dashboard.md) | Executive KPIs, forecast and assortment evidence, inventory decisions, and 16 DAX measures. |
| [11-page Streamlit app](portfolio/final/demo/demo-and-deployment.md) | Public synthetic demo, scenario recalculation, downloads, and evidence-grounded Copilot. |
| [Career materials](portfolio/final/README.md#career-and-demonstration-materials) | Tailored resume bullets, interview questions, demo script, and LinkedIn copy. |

## Run locally

Use Python 3.12 in an isolated environment.

```text
python -m pip install -r requirements.txt
python -m streamlit run streamlit_public.py
```

Install `requirements-portfolio.txt` and run `python -m scripts.finalize_portfolio` to verify the release and build missing presentation artifacts. For the full test suite, also install `requirements-dev.txt` and `requirements-parquet.txt`, then run `python -m pytest -q`. See the [release checklist](portfolio/final/evidence/release-checklist.md) and [Community Cloud guide](portfolio/final/demo/demo-and-deployment.md).

## Provenance and limitations

Public exhibits contain approved synthetic records. In a previous local run, the author reported 491,857 accepted private Extended Retail records from December 31, 2023 through April 20, 2026. That run completed 24 synthetic forecast experiments and zero observed-source forecast experiments. Actual-source forecast eligibility, CSV/Parquet equivalence, source semantics, and verified inventory aging remain open.

The author opened the Phase 6.2 Power BI project and visually reviewed Executive Overview and Forecast Performance. Full native Power BI refresh and interaction testing and native Excel recalculation remain pending. This independent project has no retailer affiliation or claim of business adoption.

## Methods and governance

[Data governance](docs/data-governance.md) · [Forecasting methodology](docs/forecasting-methodology.md) · [Financial methodology](docs/financial-planning-methodology.md) · [Optimization methodology](docs/optimization-methodology.md) · [Phase handoffs](docs/development-roadmap.md)
