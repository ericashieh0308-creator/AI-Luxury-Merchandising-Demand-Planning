# Business requirements

| Decision | Owner and cadence | Inputs | Output and acceptance |
|---|---|---|---|
| Agree demand outlook | Demand planning, weekly | As-of sales signal, eligible SKU history, scenario calendar | 4/8/12-week forecast and confidence band with baseline comparison |
| Review assortment | Merchandising, monthly | Category and brand mix, ABC-XYZ, availability | Retain, trial or review list with minimum history flags |
| Release receipts | Inventory planning, weekly | Position, dated pipeline, lead time, forecast distribution, service target | Feasible SKU order quantities requiring approval |
| Approve budget | Finance, monthly | OTB, gross margin, carrying costs, demand scenarios | Reconciled cash and inventory exposure under shared assumptions |
| Prioritize exceptions | Commercial lead, weekly | Quality, accuracy, inventory and financial outputs | Evidence-linked decisions, accountable owners and due dates |

The workflow must isolate scenario, source, currency, unit and as-of date. Every shared metric needs a documented denominator and an explicit unavailable state. Data gaps and protected sources must remain visible. Local development targets Windows PowerShell, PyCharm and Python 3.12. Excel and Power BI Desktop are future Windows deliverables.
