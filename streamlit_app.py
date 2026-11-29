"""Ivory and Champagne planning dashboard, with synthetic-only public mode."""

import csv
import io
import os
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

from src.ai.planning_copilot import respond
from src.forecasting.snapshot import read_json
from src.presentation.data import load_public
from src.presentation.design import BURGUNDY, CHAMPAGNE, ESPRESSO, SAGE, SAND, WHITE
from src.presentation.kpis import calculate, registry
from src.presentation.scenario import recalculate

PAGES = (
    "Executive Overview", "Sales and Assortment Intelligence", "Demand Forecasting", "Forecast Model Performance",
    "Inventory Health and Risk", "Replenishment Planning", "Purchasing Optimization",
    "Commercial Finance and Open-to-Buy", "Scenario Simulator", "AI Planning Copilot", "Data Quality and Governance",
)

st.set_page_config(page_title="Luxury Merchandising Planning", page_icon="▰", layout="wide")


@st.cache_data(show_spinner=False)
def public_data():
    return load_public()


@st.cache_data(show_spinner=False, max_entries=12)
def simulate_scenario(bundle, settings):
    return recalculate(bundle, settings)


def polished(figure, title, y_title):
    figure.update_layout(title={"text": title, "font": {"family": "Georgia", "size": 23}},
                         font={"family": "Arial", "size": 13, "color": ESPRESSO},
                         paper_bgcolor=WHITE, plot_bgcolor=WHITE, margin={"l": 45, "r": 24, "t": 62, "b": 44},
                         legend={"orientation": "h", "y": -0.22}, height=350)
    figure.update_yaxes(title_text=y_title, gridcolor=SAND, zerolinecolor=SAND)
    figure.update_xaxes(showgrid=False)
    st.plotly_chart(figure, use_container_width=True)


def rate(value):
    return "Unavailable" if value is None else f"{value:.1%}"


def money(value):
    return "Unavailable" if value is None else f"${value/100:,.2f}"


def table(records, fields=None):
    if not records:
        st.info("No rows match this selection.")
        return
    if fields:
        records = [{key: row.get(key) for key in fields} for row in records]
    clean = []
    for row in records:
        formatted = {}
        for key, value in row.items():
            if key.endswith("_cents"):
                formatted[key[:-6].replace("_", " ").title() + " ($)"] = value/100 if value is not None else None
            elif key in {"fill_rate", "gross_margin", "budget_utilization", "sell_through", "interval_coverage", "wape"}:
                formatted[key.replace("_", " ").title() + " (%)"] = round(value*100, 2) if value is not None else None
            else:
                formatted[key.replace("_", " ").title()] = value
        clean.append(formatted)
    st.dataframe(clean, hide_index=True, use_container_width=True)


def approved_download(name, records, fields):
    file = io.StringIO(newline="")
    writer = csv.DictWriter(file, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(records)
    st.download_button(f"Download synthetic {name}", file.getvalue(), f"synthetic_{name}.csv", "text/csv")


def selection(records, *, scenario=True, period=None, product=True, evaluation="planning"):
    result = list(records)
    if evaluation:
        result = [row for row in result if row.get("evaluation", evaluation) == evaluation]
    keys = [("scenario", "Scenario")] if scenario else []
    if product:
        keys.extend((("category", "Category"), ("store", "Store"), ("sku", "Product")))
    for field, label in keys:
        choices = sorted({row[field] for row in result if row.get(field)})
        if choices:
            if field == "scenario" and "base" in choices:
                choices = ["base", *[value for value in choices if value != "base"]]
            selected = st.sidebar.selectbox(label, (["All"] + choices) if field != "scenario" else choices)
            if selected != "All":
                result = [row for row in result if row[field] == selected]
    if period:
        choices = sorted({row[period] for row in result if row.get(period)})
        if choices:
            chosen = st.sidebar.selectbox("Period", ["All", *choices])
            if chosen != "All":
                result = [row for row in result if row[period] == chosen]
    return result


def overview(tables):
    kpi = calculate(tables)
    for col, name, value in zip(st.columns(4), ("Holdout fill rate", "Holdout relevant cost", "Forward gross margin", "Ending investment"),
                                (rate(kpi["fill_rate"]), money(kpi["relevant_cost"]), rate(kpi["gross_margin"]),
                                 money(kpi["investment"])), strict=True):
        col.metric(name, value)
    policies = [row for row in tables["policy"] if row["scenario"] == "base" and row["evaluation"] == "holdout"]
    figure = go.Figure(go.Bar(x=[row["policy"].title() for row in policies], y=[100*row["fill_rate"] if row["fill_rate"] is not None else None
                                                                             for row in policies],
                              marker_color=[CHAMPAGNE, SAGE, BURGUNDY], hovertemplate="%{x}: %{y:.1f}%<extra></extra>"))
    polished(figure, "Fill rate on matched synthetic holdout", "Fill rate (%)")
    by_policy = {row["policy"]: row for row in policies}
    if (by_policy["forecast"]["fill_rate"], by_policy["forecast"]["total_relevant_cost_cents"]) == (
            by_policy["optimized"]["fill_rate"], by_policy["optimized"]["total_relevant_cost_cents"]):
        st.info("Forecast-driven and optimized policies tied on holdout fill rate and relevant cost.")
    st.caption("Base scenario. Holdout policy metrics and forward investment are shown separately.")
    table(policies, ["policy", "fill_rate", "cycle_service_level", "total_relevant_cost_cents", "holding_cents", "shortage_cents"])


def forecast_page(tables):
    forecast = tables["forecast"]
    if not forecast:
        st.info("Synthetic forecast rows are unavailable.")
        return
    keys = sorted({(row["series_key"], row["store_key"]) for row in forecast})
    key = st.sidebar.selectbox("Product and store", keys, format_func=lambda item: " / ".join(item))
    horizons = sorted({row["horizon_weeks"] for row in forecast if (row["series_key"], row["store_key"]) == key})
    horizon = st.sidebar.selectbox("Horizon (weeks)", horizons, index=len(horizons)-1)
    selected = [row for row in forecast if (row["series_key"], row["store_key"]) == key and row["horizon_weeks"] == horizon]
    selected.sort(key=lambda row: row["target_week"])
    figure = go.Figure()
    dates = [row["target_week"] for row in selected]
    if all(row["lower"] is not None and row["upper"] is not None for row in selected):
        figure.add_scatter(x=dates, y=[row["lower"] for row in selected], mode="lines", line={"color": CHAMPAGNE},
                           name="Lower bound")
        figure.add_scatter(x=dates, y=[row["upper"] for row in selected], mode="lines", line={"color": CHAMPAGNE},
                           fill="tonexty", fillcolor="rgba(197,165,114,0.20)", name="Upper bound")
    else:
        st.caption("Calibrated prediction bounds are unavailable for this selection.")
    figure.add_scatter(x=dates, y=[row["prediction"] for row in selected], mode="lines+markers",
                       name="Forward forecast", line={"color": SAGE, "width": 3})
    polished(figure, "Weekly synthetic sales forecast", "Units")
    table(selected, ["target_week", "model", "prediction", "lower", "upper", "interval_status"])
    approved_download("forecast", selected, ["series_key", "store_key", "horizon_weeks", "target_week", "prediction", "lower", "upper", "interval_status"])


def simulator(bundle):
    st.caption("Every run applies the same starting stock and simulated demand path to all three policies.")
    with st.form("scenario_controls"):
        left, right = st.columns(2)
        demand = left.slider("Demand uplift (%)", -50, 100, 0)
        discount = right.slider("Selling price discount (%)", 0, 50, 0)
        cost = left.slider("Unit cost change (%)", -25, 50, 0)
        lead = right.slider("Additional supplier lead time (weeks)", 0, 6, 0)
        supply = left.slider("Available supply (% of base)", 0, 150, 100)
        budget = right.slider("Purchasing budget (% of base)", 0, 150, 100)
        service = left.slider("Service-level target (%)", 50, 99, 90)
        holding = right.slider("Annual holding cost (%)", 0, 50, 24)
        submitted = st.form_submit_button("Run Scenario")
    if submitted:
        settings = {"demand": 1+demand/100, "discount": discount/100, "cost": 1+cost/100, "extra_lead": lead,
                    "supply": supply/100, "budget": budget/100, "service": service/100, "holding": holding/100}
        st.session_state["scenario_run"] = (settings, simulate_scenario(bundle, settings))
    if "scenario_run" not in st.session_state:
        st.info("Set the assumptions and select Run Scenario to calculate purchasing and financial outcomes.")
        return
    settings, result = st.session_state["scenario_run"]
    st.subheader("Matched policy outcomes")
    table(result["metrics"], ["policy", "revenue_cents", "gross_profit_cents", "gross_margin", "fill_rate",
                              "ending_inventory_value_cents", "working_capital_cents", "total_relevant_cost_cents", "budget_utilization"])
    no_solution = [row for row in result["constraints"] if not row["feasible"]]
    if no_solution:
        st.warning(f"{len(no_solution)} policy weeks are infeasible. Review before proposing an order.")
    st.subheader("Optimized purchasing and constraints")
    table([row for row in result["orders"] if row["policy"] == "optimized"],
          ["week_start", "sku", "recommended_order_units", "unallocated_units", "review_status"])
    table([row for row in result["constraints"] if row["policy"] == "optimized"],
          ["week_start", "status", "budget_utilization", "storage_units_used", "storage_units_available", "binding_constraints"])
    with st.expander("Applied assumptions"):
        st.json({"changes": settings, "effective_limits": result["settings"]})


def main(*, allow_private=True):
    try:
        bundle = public_data()
    except (OSError, ValueError, KeyError) as error:
        st.error(f"The approved synthetic bundle could not be loaded. {error}")
        st.stop()
    private_path = os.environ.get("PHASE6_PRIVATE_DATA") if allow_private else None
    observed = None
    if private_path:
        try:
            value = read_json(Path(private_path))
            if (value.get("data_class") != "PRIVATE_LOCAL" or value.get("public_export") is not False
                    or not isinstance(value.get("observed"), list)):
                raise ValueError("Invalid private dataset")
            observed = value["observed"]
        except (OSError, ValueError):
            st.error("The configured private extract is unavailable or failed validation.")
            st.stop()
    tables = bundle["tables"]
    st.sidebar.title("Luxury Merchandising")
    page = st.sidebar.radio("Navigation", PAGES)
    st.title(page)
    st.caption("SIMULATED | Approved synthetic planning and separately labeled holdout evidence"
               if observed is None else "PRIVATE LOCAL | Synthetic planning pages and an isolated observed sales extract")
    if page == PAGES[0]:
        overview(tables)
    elif page == PAGES[1]:
        st.subheader("ABC-XYZ and category productivity")
        table(selection(tables["assortment"]))
        if observed is not None:
            st.subheader("Observed descriptive evidence (private)")
            st.caption("Amounts use original source scale and may have unknown currency. This view is separate from synthetic finance.")
            domains = sorted({row["domain"] for row in observed})
            if domains:
                domain = st.selectbox("Observed source", domains)
                table([row for row in observed if row["domain"] == domain][:1000])
            else:
                st.info("No private observed rows are available.")
    elif page == PAGES[2]:
        forecast_page(tables)
    elif page == PAGES[3]:
        horizon = st.sidebar.selectbox("Horizon (weeks)", [4, 8, 12], index=2)
        st.subheader("Champion holdout metrics")
        table([row for row in tables["accuracy"] if row["horizon_weeks"] == horizon])
        st.subheader("Development leaderboard")
        table([row for row in tables["leaderboard"] if row["horizon_weeks"] == horizon])
    elif page == PAGES[4]:
        selected = selection(tables["inventory"], period="week_start")
        table(selected)
        st.subheader("Potential stockout and excess")
        table([row for row in selected if row["potential_stockout"] or row["excess_inventory_cents"]])
    elif page == PAGES[5]:
        st.caption("Review replenishment quantities and assumptions before approving any orders.")
        table(selection(tables["replenishment"], period="week_start"))
    elif page == PAGES[6]:
        decisions = selection(tables["optimizer"], period="week_start", product=False)
        table(decisions)
        st.subheader("Budget allocation")
        filters = {(row["scenario"], row["week_start"]) for row in decisions}
        table([row for row in tables["allocation"] if (row["scenario"], row["week_start"]) in filters])
    elif page == PAGES[7]:
        tab1, tab2, tab3 = st.tabs(["Commercial P&L", "Open-to-buy", "Working capital"])
        with tab1:
            finance = selection(tables["finance"], period="period", product=False)
            table(finance)
        with tab2:
            keys = {(row["scenario"], row["period"]) for row in finance}
            table([row for row in tables["otb"] if (row["scenario"], row["period"]) in keys])
        with tab3:
            table([row for row in tables["capital"] if (row["scenario"], row["period"]) in keys])
    elif page == PAGES[8]:
        simulator(bundle)
        with st.expander("Reference scenarios and sensitivities"):
            table([row for row in tables["scenario"] if row["evaluation"] == "planning"])
            table(tables["sensitivity"])
    elif page == PAGES[9]:
        st.caption("Evidence-grounded, rule-based planning assistant. Consequential decisions require human approval.")
        suggested = st.selectbox("Suggested business question", tuple(bundle["copilot"]["questions"].values()))
        prompt = st.text_input("Or enter a planning question")
        if st.button("Review evidence"):
            answer = respond(prompt or suggested, bundle["copilot"]["answers"])
            st.markdown(f"**{answer['answer']}**")
            if answer["supporting_metrics"]:
                table(answer["supporting_metrics"])
            for caption, value in (("Evidence", ", ".join(answer["references"])), ("Scenario assumptions", ", ".join(answer["assumptions"])),
                                   ("Provenance", answer["data_provenance"]), ("Limitations", answer["evidence_limitations"]),
                                   ("Recommended action", answer["recommended_action"])):
                st.write(f"**{caption}** {value or 'Unavailable'}")
    else:
        st.write("Public files contain only approved synthetic records. The CSV/Parquet discrepancy remains unresolved. Actual production planning remains unsupported.")
        table(registry())
        st.subheader("Management actions")
        table(tables["actions"][:30], ["severity", "description", "suggested_owner", "review_status"])
        approved_download("actions", tables["actions"], ["scenario", "evaluation", "severity", "description", "review_status"])


if __name__ == "__main__":
    main()
