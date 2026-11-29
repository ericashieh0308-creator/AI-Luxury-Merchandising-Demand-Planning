# Interview guide

## 30-second introduction

I built an independent retail planning work sample that connects SKU-store sales forecasts to inventory, buying limits, and financial decisions. In a matched synthetic holdout, forecast-driven and optimized replenishment tied at 79.9% fill rate and $722.63 in relevant cost, compared with 73.0% and $948.95 for baseline. I present the evidence in Excel, Power BI, and Streamlit.

## 60-second interview answer

Which orders should a retail planner prioritize when demand is intermittent and buying is constrained? I built source-specific ingestion and readiness checks, then used synthetic fixtures to compare forecasting models and replenishment policies on matching demand paths. Forecast-driven and optimized tied on service and cost. I'd use forecast-driven as the comparator and optimization to check feasible allocations. I reconciled forward P&L and open-to-buy separately from the holdout. The workbook, report, and interactive app carry the same KPI scope. Operational use would require verified source semantics, observed-series readiness, and human approval.

## 90-second technical walkthrough

Start with the source boundary. SQLite snapshots keep retail and fashion domains independent. A feature availability registry excludes unverified historical as-of fields. I profile weekly SKU-store series, compare eligible models on rolling development splits, and score the champion on a separate holdout. The simulator drives each policy with the same starting position and matched demand. Allocation applies budget, supply, capacity, case packs, and minimum order rules, then audits the selected orders. Finance reconciles revenue, cost, margin, and investment and separates cost and retail open-to-buy. One approved synthetic bundle feeds all three presentations. The deterministic Copilot attaches source and review actions. Observed data stay private and the previous local run completed zero observed-source experiments.

## Five-minute presentation outline

| Time | Screen | Decision |
|---|---|---|
| 0:00–0:45 | Executive overview | Frame the purchase decision with service, cost, and capital. |
| 0:45–1:40 | Forecast performance | Explain eligibility, rolling origins, holdout, and one metric. |
| 1:40–2:45 | Policy comparison | Explain the tie and the value of feasibility checks. |
| 2:45–3:50 | Excel finance | Reconcile margin, investment, and both valuation bases. |
| 3:50–5:00 | Streamlit Copilot | Explain evidence, approval, and pilot entry gates. |

## Questions and answers

### Business and data engineering

1. **What decision does the project support?** Which SKU-store purchases to review within service, budget, supply, and storage constraints.
2. **Why separate observed and synthetic data?** Private observed descriptors, experiments, and assumed planning inputs have different permissions and inference limits.
3. **How did you choose the fact grain?** Key each fact to its decision level, such as SKU-store-week for stock flow or scenario-policy-month-basis for open-to-buy.
4. **How would you find duplicates in SQL?** Group by the declared key, count records, and investigate groups with counts above one before constructing unique facts.
5. **How did you reconcile ingestion?** Compare accepted and quarantined counts with source counts and reconcile parsed financial totals at the source scale.
6. **Why preserve the CSV/Parquet discrepancy?** Equivalence remains unresolved. The authoritative run selected CSV and preserved both originals.
7. **Why SQLite?** It supports local typed snapshots, transactions, and indexed joins without a hosted service.
8. **What blocks public release?** Missing rights, unapproved source detail, unverified units, or private provenance.

### Forecasting and validation

9. **How were candidate models chosen?** Compare eligible simple, intermittent, and supported statistical or tree candidates based on history and horizon.
10. **What is leakage?** Use of information that would not be available at the forecast origin. Later inventory and unverified availability dates are examples.
11. **Why rolling origins?** They preserve chronology and test performance across different training endpoints.
12. **What is the holdout for?** Evaluating the selected model on later data kept separate from selection and tuning.
13. **What is WAPE?** Total absolute error divided by total absolute actuals. A zero denominator makes it unavailable.
14. **How do MAE and RMSE differ?** MAE averages absolute unit error. RMSE gives larger errors more weight by squaring before averaging.
15. **What is signed bias?** Average prediction minus actual. Negative values indicate underforecasting in the evaluated scope.
16. **What is MASE?** Mean absolute forecast error divided by a historical naive error scale, where usable.
17. **How do you report forecast value added?** Naive MAE minus champion MAE on identical holdout rows. Positive values mean lower error.
18. **What makes demand intermittent?** Gaps between positive observations. Average demand interval and squared variation characterize frequency and magnitude.
19. **Do zero sales prove zero demand?** No. Availability, assortment, and reporting can affect observed sales.
20. **How are forecast bounds evaluated?** Calibrate on development residuals where supported and inspect holdout coverage. Report unavailable bounds explicitly.

### Merchandising, inventory, and buying

21. **What does ABC-XYZ tell a merchant?** Relative commercial contribution and variability guide review cadence and assortment priorities.
22. **What drives safety stock?** Expected uncertainty during replenishment and the assumed service target and lead time.
23. **When do you review a reorder?** Compare inventory position with expected lead-time demand plus safety stock, then verify commitments and constraints.
24. **What does weeks of supply require?** Stock and a comparable forward demand denominator. Terminal coverage can be unavailable.
25. **What buying limits are modeled?** Funding, supply, capacity, minimum order quantity, and pack sizes. Audit the selected quantities independently.
26. **How did you compare policies?** Use the same starting stock, demand, and cost assumptions and evaluate service and cost together.
27. **What does the tie establish?** Both policies produced identical holdout service and cost on the recorded synthetic comparison. Feasibility is a separate optimization benefit.

### Finance, BI, and governance

28. **How is cost open-to-buy calculated?** Ending inventory plus COGS less opening inventory and commitments, all at cost. Retail uses sales and markdowns.
29. **How is working capital treated?** Period-end stock plus in-transit stock is the modeled proxy. Quarter-end uses the final available month's balance.
30. **What financial identities were reconciled?** Revenue less COGS equals gross profit. Margin uses the same revenue base, and receipts less commitments tie to open-to-buy.
31. **How does sensitivity differ from a scenario?** One-at-a-time sensitivity isolates a modeled assumption. A scenario can change multiple assumptions together.
32. **How was Power BI validated?** Check PBIR schemas, model references, DAX bindings, relationships, and paths. Two pages were reviewed natively. Full refresh and interaction checks are pending.
33. **How do Excel assumptions work?** Named inputs revalue the fixed plan. Automation checks default caches and formulas. Native recalculation remains pending.
34. **How is the Copilot governed?** Deterministic evidence selection, cited references, clear limits, and human review.
35. **What limits production use?** Actual-source forecast eligibility, unresolved source definitions and format discrepancy, and unverified stock aging.
36. **What would you recommend first?** Agree on definitions, pilot descriptive reporting, and keep purchasing decisions in simulation until the source and approval gates are met.
