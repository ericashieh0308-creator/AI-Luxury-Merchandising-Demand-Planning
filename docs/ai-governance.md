# Planning copilot governance

The default engine uses rules over validated metric snapshots, with no external API. Example prioritization is imminent projected stockout first where confidence and financial exposure exceed approved thresholds, then budget overcommitment and aging exposure. An unavailable quality/forecast input routes the issue to a data review queue. Each draft action includes the metric definition and value, source and run IDs, as-of date, scenario, signal provenance, uncertainty, impact range, owner and review due date.

Store an append-only action history with rule version, evidence IDs, generated text, decision, reviewer and timestamps. Approval is a workflow state. The assistant has no capability to place orders. Evidence links must resolve to approved extracts. Coalesce repeated exceptions by SKU, scenario and action type while retaining decision history.

Optional replaceable LLM adapter starts disabled. It may summarize approved structured evidence and require schema validation and evidence-ID checks. Keep eligibility and prioritization deterministic, send no sensitive records, and fall back to templates on any failure. Label assumptions and forecasts, block unsupported numbers and require human approval before operational use.
