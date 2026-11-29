# Commercial KPI definitions

Fashion monetary totals use exact integers scaled by 10,000 per major currency unit. Output percentages are fractions. The ASP KPI uses major currency units; observation panel prices retain the 10,000 scale. Unknown currency precludes publication of monetary KPIs. Sales type shares are descriptive and carry no causal attribution.

| KPI | Period definition |
|---|---|
| Gross sales and gross units | Sum normalized values on non-return records |
| Net sales and net units | Signed sales and units across sales and returns |
| Returned units | Magnitude of signed return units |
| Net COGS | Signed source cost across sales and returns |
| Gross profit | Net sales − net COGS |
| Gross margin | Gross profit / positive net sales |
| ASP | Gross sales / positive gross units |
| Return rate | Returned units / gross units |
| Full-price, promotional, markdown and clearance shares | Gross sales classified in the relevant type / all gross sales. The unknown share exposes unmapped values. |
| SKU, store and supplier performance | Same additive and ratio definitions computed within each grain, with no cross-fact join |
| Inventory value | Sum validated cost snapshots at cutoff, for all keys in the period universe |
| Time-weighted inventory | Sum over SKU/store of checked cost-days divided by calendar days in the period; requires each key to have full valid cost coverage |
| Turnover and GMROI | Period net COGS or period gross profit divided by time-weighted inventory at cost |

Return rate and sales shares are unavailable at zero denominator. Inventory KPIs require signed financial totals as applicable, verified status coverage and a trusted cost basis. Turnover and GMROI are period metrics without annualization. Negative profit is retained. Money arithmetic is exact through the raw and normalized totals; averages and ratios use fractional or display numeric values.
