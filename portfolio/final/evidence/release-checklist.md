# Release candidate checklist

## Automated checks

- [x] Approved synthetic bundle checksum, artifact allowlist and manifest.
- [x] Canonical KPI reconciliation and matched policy comparisons.
- [x] Excel sheet organization, assumptions, formula references and caches, monthly and quarterly P&L, and open-to-buy.
- [x] Microsoft JSON schemas, TMDL, model and visual bindings, navigation, and paths.
- [x] All 11 Streamlit pages, filters, scenario recalculation, downloads, and Copilot.
- [x] README internal links and release publication audit.
- [x] PDF page counts, content bounds, page rendering, and text review.

## Author-reported native evidence

- [x] Phase 6.2 opened in Power BI Desktop. The author visually reviewed Executive Overview and Forecast Performance.
- [x] The author saved `Luxury_Merchandising_Demand_Planning_FINAL.pbix` locally. It remains outside the release.

## Pending checks

- [ ] Recalculate in native Excel. Exercise inputs, restore defaults, and inspect chart and print layout.
- [ ] Refresh in Power BI Desktop and exercise all tabs, slicers, and native DAX results.
- [ ] Obtain authorization before deployment or publishing a GitHub release. Verify the deployed public app in a signed-out browser.

Public analytics use synthetic inputs. Actual-source forecasting eligibility and verified stock aging remain open.
