import csv
import io
import json

import pytest
from streamlit.testing.v1 import AppTest

import streamlit_app
from scripts import finalize_portfolio as release
from src.data.config import ROOT
from src.presentation.data import load_public
from src.presentation.kpis import reconcile


def test_final_public_documents_and_evidence():
    bundle = load_public()
    checks = reconcile(bundle["tables"])
    assert len(checks) == 12 and all(row["reconciled"] for row in checks)
    release.verify_metrics(bundle, checks)
    assert release.review_portfolio(bundle) == 20
    assert release.check_links([ROOT / "README.md", *release.PORTFOLIO.rglob("*.md")]) >= 25
    assert release.publication_audit() > 0


def test_broken_readme_anchor_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(release, "ROOT", tmp_path)
    (tmp_path / "target.md").write_text("# Existing heading\n", encoding="utf-8")
    source = tmp_path / "README.md"
    source.write_text("[Link](target.md#missing)", encoding="utf-8")
    with pytest.raises(ValueError, match="Broken Markdown anchor"):
        release.check_links([source])


def test_public_entry_ignores_private_configuration(monkeypatch, tmp_path):
    private = tmp_path / "restricted.json"
    private.write_text(json.dumps({
        "data_class": "PRIVATE_LOCAL", "public_export": False,
        "observed": [{"domain": "Privacy QA marker", "records": 1}],
    }), encoding="utf-8")
    monkeypatch.setenv("PHASE6_PRIVATE_DATA", str(private))
    app = AppTest.from_file(str(ROOT / "streamlit_public.py"), default_timeout=35).run()
    for page in app.sidebar.radio[0].options:
        app.sidebar.radio[0].set_value(page).run()
        assert not app.exception and not app.error
        assert app.title[0].value == page
        assert all("PRIVATE LOCAL" not in item.value for item in app.caption)
    app.sidebar.radio[0].set_value("Demand Forecasting").run()
    assert len(app.dataframe[0].value) == 12
    app.sidebar.selectbox[1].set_value(4).run()
    assert len(app.dataframe[0].value) == 4 and not app.exception
    assert len(app.get("download_button")) == 1


def test_synthetic_forecast_csv_projection(monkeypatch):
    deliveries = []
    monkeypatch.setattr(streamlit_app.st, "download_button", lambda *args: deliveries.append(args))
    streamlit_app.approved_download("forecast", [{"sku": "DEMO-001", "prediction": 1.25, "private": "blocked"}],
                                    ["sku", "prediction"])
    label, payload, filename, mime = deliveries[0]
    assert label == "Download synthetic forecast"
    assert filename == "synthetic_forecast.csv" and mime == "text/csv"
    assert list(csv.DictReader(io.StringIO(payload))) == [{"sku": "DEMO-001", "prediction": "1.25"}]


def test_invalid_local_streamlit_path_is_not_exposed(monkeypatch):
    marker = "unavailable_private_extract_marker.json"
    monkeypatch.setenv("PHASE6_PRIVATE_DATA", marker)
    app = AppTest.from_file(str(ROOT / "streamlit_app.py")).run()
    assert not app.exception
    assert "failed validation" in app.error[0].value and marker not in app.error[0].value
