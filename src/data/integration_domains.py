"""Independent Fashion, Beauty, catalog, and synthetic planning integrations."""

from contextlib import contextmanager
import csv
from datetime import date
import re
from zipfile import BadZipFile

from src.data import beauty_etl, retail_etl
from src.data.config import ROOT, load_config
from src.data.extended_retail import header_mapping, records, source_value
from src.data.pipeline import FASHION_FILES, infer_cutoff, open_csv, settings
from src.data.retail import MONEY_SCALE, number
from src.finance.commercial import commercial, inventory_metrics, reconcile_analytics
from src.forecasting.readiness import write_beauty_panels, write_fashion_panels
from src.inventory.intervals import day_after, overlap_candidates
from src.validation.enterprise import Quality


@contextmanager
def optional_load(db, quality=None):
    """Keep a malformed optional feed from blocking the primary snapshot."""
    db.execute("SAVEPOINT optional_feed")
    counts = quality.counts.copy() if quality else None
    missing = quality.missing.copy() if quality else None
    try:
        yield
    except (ValueError, OSError, csv.Error, KeyError, BadZipFile):
        db.execute("ROLLBACK TO optional_feed")
        if quality:
            quality.counts, quality.missing = counts, missing
        raise
    finally:
        db.execute("RELEASE optional_feed")


def optional_domains(db, sources, fingerprints, phase2, config, stage, provenance, progress, *, include_assumptions=True):
    results = {}
    quality = Quality(db)
    fashion = settings(phase2) if sources["sales"] or sources["inventory"] else {}
    files = {}
    sequence = 0 if sources["sales"] or sources["inventory"] else 2
    for role in FASHION_FILES:
        path = sources[role]
        if not path:
            continue
        if role == "inventory" and not sources["sales"] and not fashion.get("analysis_cutoff"):
            files[role] = {"status": "Skipped without sales or configured inventory cutoff"}
            continue
        progress(f"Loading Fashion {role} into its independent domain")
        sequence += 1
        try:
            with optional_load(db, quality):
                db.execute("INSERT INTO input_file VALUES (?,?,?,?,?,?)",
                           (sequence, "fashion", role, path.name, fingerprints[path], provenance))
                cfg = fashion if role == "sales" else fashion | {
                    "analysis_cutoff": infer_cutoff(db, fashion.get("analysis_cutoff"))
                }
                with open_csv(path, None) as handle:
                    files[role] = retail_etl.ingest(db, handle, sequence, role, cfg, quality)
        except (ValueError, OSError, csv.Error, KeyError, BadZipFile) as error:
            files[role] = {"status": "Rejected optional input", "message": str(error)}
            quality.summarize(f"invalid_fashion_{role}_input", "HIGH")
    results["fashion"] = {"status": "Loaded" if any("loaded_records" in item for item in files.values())
                          else "No usable input" if files else "Unavailable", "files": files}
    if sources["sales"] and db.execute("SELECT 1 FROM retail_sale LIMIT 1").fetchone():
        cutoff = infer_cutoff(db, fashion.get("analysis_cutoff"))
        end = day_after(cutoff.isoformat())
        start, = db.execute("SELECT MIN(day) FROM retail_sale WHERE day < ?", (end,)).fetchone()
        if start:
            trusted = files["sales"]["complete"]
            kpis = commercial(db, start, end, trusted)
            results["fashion"].update(
                kpis=kpis, analytical_reconciliation=reconcile_analytics(db, kpis, start, end),
                inventory=inventory_metrics(db, start, end, cutoff.isoformat(), fashion, kpis["total"],
                                            files.get("inventory", {}).get("complete", False)),
                readiness=write_fashion_panels(db, stage, cutoff, fashion["stock_statuses"],
                                               config["forecast"], trusted, provenance),
            )
    quality.summarize("fashion_inventory_overlap_candidates", "HIGH", overlap_candidates(db))
    monthly = {}
    for name, path, member, _ in sources["beauty"]:
        sequence += 1
        progress(f"Streaming Beauty input {name}")
        try:
            with optional_load(db, quality):
                db.execute("INSERT INTO input_file VALUES (?,?,?,?,?,?)",
                           (sequence, "beauty", "events", name, fingerprints[path], provenance))
                with open_csv(path, member) as handle:
                    monthly[name] = beauty_etl.ingest(db, handle, sequence, quality, progress=progress)
        except (ValueError, OSError, csv.Error, KeyError, BadZipFile) as error:
            monthly[name] = {"status": "Rejected optional input", "message": str(error)}
            quality.summarize("invalid_beauty_month_input", "HIGH")
    usable = sum("loaded_records" in result for result in monthly.values())
    results["beauty"] = {
        "status": "Complete file set" if usable == len(beauty_etl.MONTHS) else "Partial or invalid" if monthly else "Unavailable",
        "files": monthly, "target": "Purchase event rows",
    }
    last, = db.execute("SELECT MAX(day) FROM beauty_event").fetchone()
    if last:
        duplicates, = db.execute("""SELECT COALESCE(SUM(n-1),0)
            FROM (SELECT COUNT(*) n FROM beauty_event GROUP BY signature HAVING n > 1)""").fetchone()
        quality.summarize("beauty_duplicate_candidates", "MEDIUM", duplicates)
        eligible = len(monthly) == len(beauty_etl.MONTHS) and not duplicates and all(
            result.get("complete", False) for result in monthly.values()
        )
        results["beauty"]["readiness"] = write_beauty_panels(
            db, stage, date.fromisoformat(last), config["forecast"], eligible, provenance
        )
        event_counts = dict(db.execute("SELECT event_type,COUNT(*) FROM beauty_event GROUP BY event_type"))
        views = event_counts.get("view", 0)
        results["beauty"].update(events=event_counts, duplicate_candidates=duplicates,
                                 purchase_to_view_event_ratio=event_counts.get("purchase", 0) / views if views else None)
    try:
        with optional_load(db):
            results["catalog"] = catalog(db, sources["catalog"], config["catalog"]["columns"])
    except (ValueError, OSError, csv.Error, KeyError, BadZipFile) as error:
        results["catalog"] = {"status": "Rejected optional input", "message": str(error)}
        quality.summarize("invalid_catalog_input", "HIGH")
    assumptions = load_config(ROOT / "config/planning_scenarios.toml") if include_assumptions else {}
    for scenario, values in assumptions.items():
        for metric, value in values.items():
            unit = "USD" if metric.endswith("_usd") else "units" if metric.endswith("_units") else (
                "days" if metric.endswith("_days") else "fraction"
            )
            db.execute("INSERT INTO planning_assumption VALUES (?,?,?,?, 'ASSUMPTION')",
                       (scenario, metric, str(value), unit))
    results["synthetic"] = {"status": "Loaded", "provenance": "ASSUMPTION", "scenarios": list(assumptions)}
    return results, quality.report()


def catalog(db, path, columns):
    if not path:
        return {"status": "Unavailable", "records": 0}
    rejected = invalid_price = 0
    with records(path) as (headers, rows):
        mapping = header_mapping(headers, columns, {"sku", "brand", "category", "country", "currency", "price"})
        for index, raw in enumerate(rows, start=2):
            row = {key: source_value(raw.get(header)).strip() for key, header in mapping.items()}
            if None in raw or not row["sku"] or not row["country"] or not re.fullmatch("[A-Z]{3}", row["currency"]):
                rejected += 1
                continue
            try:
                price = number(row["price"], MONEY_SCALE) if row["price"] else None
                if price is not None and price < 0:
                    raise ValueError("Negative catalog price")
            except ValueError:
                invalid_price += 1
                price = None
            db.execute("INSERT INTO catalog_snapshot VALUES (?,?,?,?,?,?,?,?,?)", (
                index, row["sku"], row["brand"] or None, row["category"] or None, row["country"],
                row["currency"], price, row.get("promotion") or None, row.get("attributes") or None,
            ))
    segments = [
        {"country": country, "currency": currency, "category": category, "records": count,
         "minimum_price_scaled": low, "maximum_price_scaled": high, "average_price_scaled": mean}
        for country, currency, category, count, low, high, mean in db.execute("""
            SELECT country,currency,category,COUNT(*),MIN(price),MAX(price),AVG(price)
            FROM catalog_snapshot GROUP BY 1,2,3 ORDER BY 1,2,3
        """)
    ]
    duplicates, = db.execute("""
        SELECT COALESCE(SUM(n-1),0)
        FROM (SELECT COUNT(*) n FROM catalog_snapshot GROUP BY sku,country,currency HAVING n>1)
    """).fetchone()
    return {"status": "Loaded", "records": sum(row["records"] for row in segments),
            "rejected": rejected, "invalid_prices": invalid_price, "duplicate_candidates": duplicates,
            "price_positioning": segments, "observation_type": "Catalog assortment"}
