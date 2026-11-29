# Inventory methodology

Observed sales are constrained by availability. Unknown availability leaves unconstrained demand unidentifiable. All Phase 1 inventory policy inputs are proposed simulation assumptions.

Opening on-hand plus receipts and resalable customer returns minus fulfilled shipments, write-offs and net outbound transfers equals closing on-hand. Nonresalable returns use a separate disposition. Each released PO enters pipeline once, then receipts or cancellations reduce outstanding quantities. Demand unmet at order time is either lost or backordered under the configured policy. Fulfilled backlog is shipped once and prior outstanding backlog is excluded from new demand.

| Metric | Definition |
|---|---|
| Inventory position | Sellable on-hand + firm open PO quantities − backorders; distinguish dated available-to-promise |
| Weeks of supply | Sellable stock divided by forward weekly expected units; zero demand returns unavailable plus zero-demand flag |
| Turnover and DIO | Period COGS / average inventory cost; DIO = period days / turnover, unavailable with zero or missing denominator |
| Safety stock and reorder point | Quantile of lead-time demand less its mean; reorder point is that quantile. Include review period for periodic review. Use simulation under variable lead time or intermittent demand. |
| Cycle service level | Fraction of replenishment cycles with no stockout |
| Fill rate | Immediately fulfilled demand units / requested demand units, unavailable at zero demand |
| Risk | Simulated probability of a stockout within horizon, or projected remaining units above the approved coverage threshold |

Recommend replenishment when projected stock position falls below threshold, then size to order-up-to needs with pack sizes, MOQ, budget and available supplier capacity. Carrying cost accrues on average inventory value at the scenario annual rate prorated to period. Model lead times as release-to-receipt distributions calibrated where possible. Report aged pipeline and projected out-of-stock date, and disclose all scenario settings.
