# Demo and Community Cloud setup

## 83-second demo

| Time | Screen | Narration |
|---|---|---|
| 0–15 sec | Executive Decision Brief | "This retail work sample asks which orders to prioritize under uncertain demand and a buying budget." |
| 15–33 sec | Power BI or Streamlit Executive Overview | "On matched synthetic demand, forecast-driven and optimized reached 79.9% fill rate at $722.63 in relevant cost. Baseline reached 73.0% at $948.95." |
| 33–48 sec | Forecast Model Performance | "I select candidates with rolling chronological origins and assess the champion on a separate holdout against naive." |
| 48–64 sec | Excel Commercial P&L | "Forward finance uses a separate scope. The workbook reconciles margin, ending investment, and open-to-buy by valuation basis." |
| 64–83 sec | Scenario Simulator, then Copilot | "Change lead time, compare feasible outcomes, and review a cited action. Purchasing requires human review, and public exhibits use synthetic data." |

Use the generated PDF exhibits if native screenshots are unavailable. To add screenshots later, open the public synthetic artifact, retain its provenance label, and omit local paths, account details, and private data.

## Local synthetic demo

Install `requirements.txt` in Python 3.12, then run `python -m streamlit run streamlit_public.py`. The root Streamlit config sets the Ivory and Champagne theme. The public entry uses the hash-verified synthetic bundle and needs no secrets or source files.

## Community Cloud

1. In Streamlit Community Cloud, create an app for `ericashieh0308-creator/AI-Luxury-Merchandising-Demand-Planning` and branch `main` once the release pull request has merged.
2. Set the main file path to `streamlit_public.py` and select Python 3.12 in advanced settings. Runtime dependencies come from root `requirements.txt`.
3. Leave secrets empty. Once deployment is authorized, validate the URL while signed out and exercise filters, downloads, scenarios, and Copilot.
4. Share the URL after the signed-out checks pass.

Deployment configuration is ready. A public URL has yet to be verified.
