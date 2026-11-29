# Validation strategy

Synthetic execution checks required columns and values, types, duplicate source-event IDs, valid UTC timestamps, price and quantity domains, known SKU and category, currency, source/scenario references, date span, missing ISO weeks and event semantics. Outliers emit warnings and are retained. Coverage warnings are dataset-level and cannot establish SKU availability. The separate as-of helper detects unavailable or future realized observations. Real-source validation also needs SKU-specific completeness, source identity and duplicate semantics, currency/source policy and availability audits.

The SQLite smoke run checks loaded fact count, sums, foreign keys and the synthetic export aggregate. Tests induce invalid inputs and validate source restrictions, profiler isolation, config and reproducibility, local doc links, imports and Gitignore. JSON reports are generated under ignored output and omit personal records. Test the acquisition adapter on authorized files before fitting. CI is configured for Linux and Windows Python 3.12.

Later gates include chronological holdout reproduction, OTB and stock conservation, optimizer feasibility with boundary cases, copilot evidence resolution, refresh and DAX reconciliation, and a public artifact review. Keep implemented results separate from planned validation and verify native Windows applications on Windows.
