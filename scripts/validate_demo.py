"""Run the synthetic quality gate and reconcile the analytical database."""

from contextlib import closing
import json
import logging
import sqlite3

from src.data.config import ROOT, load_config
from src.data.database import build_demo
from src.data.publication import demo_aggregate
from src.data.synthetic import PRODUCTS, generate
from src.validation.quality import validate


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return json.dumps({
            "timestamp": self.formatTime(record), "level": record.levelname,
            "event": record.getMessage(),
        })


def main() -> int:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter())
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    config = load_config()
    registry = load_config(ROOT / "config" / "sources.toml")
    rows = generate(config["demo"])
    report = validate(rows, PRODUCTS, config["validation"], set(registry))
    report.update({"source_id": "public_demo", "provenance": "SIMULATED", "scenario_id": config["demo"]["scenario"]})
    if report["passed"]:
        with closing(sqlite3.connect(":memory:")) as connection:
            build_demo(connection, rows, PRODUCTS, config["demo"])
            facts, units = connection.execute("SELECT COUNT(*), SUM(quantity) FROM fact_sales").fetchone()
            foreign_keys = connection.execute("PRAGMA foreign_key_check").fetchall()
            aggregate_units = sum(row["units"] for row in demo_aggregate(rows, report))
            report["database"] = {"facts": facts, "units": units, "foreign_key_violations": len(foreign_keys)}
            report["passed"] = facts == len(rows) and not foreign_keys and units == aggregate_units
    output = ROOT / "output"
    output.mkdir(exist_ok=True)
    (output / "demo-quality.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    logging.log(logging.INFO if report["passed"] else logging.ERROR, "demo_validation_passed" if report["passed"]
                else "demo_validation_failed")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
