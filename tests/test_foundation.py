from contextlib import closing
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

import pytest

from src.data.config import ROOT, load_config
from src.data.cosmetics import profile
from src.data.database import build_demo
from src.data.publication import demo_aggregate
from src.data.synthetic import PRODUCTS, generate
from src.validation.quality import validate


def test_demo_reconciliation_and_constraints(demo):
    rows, config, sources = demo
    assert rows == generate(config["demo"])
    report = validate(rows, PRODUCTS, config["validation"], sources)
    assert report["passed"] and not report["issues"]
    public_rows = demo_aggregate(rows, report)
    assert all("event_id" not in row and "product_id" not in row for row in public_rows)
    with closing(sqlite3.connect(":memory:")) as connection:
        build_demo(connection, rows, PRODUCTS, config["demo"])
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert connection.execute("SELECT COUNT(*) FROM dim_date").fetchone() == (104 * 7,)
        assert connection.execute("SELECT COUNT(*), SUM(quantity) FROM fact_sales").fetchone() == (
            len(rows), sum(row["units"] for row in public_rows)
        )
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
            connection.execute("UPDATE fact_sales SET product_id = 'missing'")
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            connection.execute("UPDATE fact_sales SET target_kind = 'purchase_events', quantity = 2")


def test_publication_policy(demo):
    rows, config, sources = demo
    report = validate(rows, PRODUCTS, config["validation"], sources)
    registry = load_config(ROOT / "config" / "sources.toml")
    assert {name for name in registry if registry[name]["public_export"]} == {"public_demo"}
    with pytest.raises(ValueError):
        demo_aggregate(rows, {"passed": False})
    rows[0]["source_id"] = "cosmetics"
    with pytest.raises(ValueError):
        demo_aggregate(rows, report)
    rows[0]["source_id"] = "public_demo"
    rows[0]["quantity"] += 1
    with pytest.raises(ValueError):
        demo_aggregate(rows, report)


def test_streaming_profile_excludes_identifiers(tmp_path: Path):
    csv = tmp_path / "synthetic-cosmetics-format.csv"
    csv.write_text("event_time,event_type,product_id,price,user_id\n"
                   "2020-02-01 11:34:00 UTC,purchase,Demo-1,10.50,fictional-user\n"
                   "invalid,purchase,Demo-1,-1,fictional-user\n"
                   "2020-02-02 11:34:00 UTC,view,Demo-1,10.50,fictional-user\n", encoding="utf-8")
    result = profile(csv)
    assert result["events"] == {"purchase": 2, "view": 1}
    assert result["purchase_rows_by_utc_month"] == {"2020-02": 1}
    assert result["issues"] == {"invalid_purchase_timestamp": 1, "invalid_purchase_price": 1}
    assert "fictional-user" not in str(result)
    assert result["earliest_purchase"] == "2020-02-01T11:34:00+00:00"


def test_docs_and_gitignore():
    for doc in [ROOT / "README.md", *(ROOT / "docs").glob("*.md")]:
        paths = re.findall(r"\]\(([^\s)]+)\)", doc.read_text(encoding="utf-8"))
        for path in paths:
            if "://" not in path and not path.startswith("#"):
                assert (doc.parent / path.split("#")[0]).exists(), (doc, path)
    samples = ["data/raw/private.csv", "data/staging/private.json", "data/processed/private.parquet",
               "output/derived.json", "data/synthetic/demo.json", ".env", ".env.local", "token.pem",
               "kaggle.json", "analytics.sqlite", "excel/book.xlsx", "dashboard/powerbi/report.pbix"]
    result = subprocess.run(["git", "check-ignore", *samples], cwd=ROOT, check=True, capture_output=True, text=True)
    assert set(result.stdout.splitlines()) == set(samples)
    subprocess.run([sys.executable, "-c", "import src.data.cosmetics, src.validation.quality"], cwd=ROOT, check=True)
