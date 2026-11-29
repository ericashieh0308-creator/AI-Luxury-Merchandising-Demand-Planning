# Project language standard

Use professional American English in every development phase. This applies to all project-authored content, including documentation, source code, comments, docstrings, schemas, column and measure names, configuration, tests, interface labels, errors, logs, and generated reports. Apply the same standard to workbook and worksheet names, dashboards, charts, tooltips, Planning Copilot responses, presentations, PDFs, and interview materials.

Write Git commit messages, pull request descriptions, release notes, Codex progress updates, technical findings, implementation summaries, and final reports in American English, regardless of the language used by the requester.

Use consistent industry terminology. Preserve raw data, official names, proper nouns, and original source identifiers and values exactly where their source meaning matters. Language edits must preserve analytical logic, calculations, and business definitions.

Run `python -m scripts.check_language` and review authored content before committing. The check is a safeguard for unexpected non-ASCII letters and selected spelling variants. Review English usage and terminology manually, including text inside binary deliverables and generated artifacts. If an official name or source identifier needs an exception in tracked text, add its exact spelling and scope to the checker. Keep third-party and multilingual source fixtures in the excluded paths documented in the checker.
