"""Build immutable, private SQLite snapshots and versioned analysis reports."""

from contextlib import closing, contextmanager
from datetime import date, timedelta
from hashlib import file_digest, sha256
import io
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from src.data import beauty_etl, retail_etl
from src.data.config import ROOT, load_config
from src.data.retail import MONEY_SCALE
from src.finance.commercial import commercial, inventory_metrics, reconcile_analytics
from src.forecasting.readiness import write_beauty_panels, write_fashion_panels
from src.inventory.intervals import day_after, overlap_candidates
from src.validation.enterprise import Quality

FASHION_FILES = {
    "sales": "retail_sales_ml_apl.csv", "inventory": "retail_inventory_ml_apl.csv",
}
SCHEMA = ROOT / "sql" / "migrations" / "002_enterprise.sql"


def digest(path):
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def resolve(root, value):
    path = Path(value)
    return path if path.is_absolute() else root / path


def locate(directory, names):
    if directory.is_file():
        return {}
    found = {}
    for name in names:
        matches = sorted(directory.rglob(name))
        if len(matches) > 1:
            raise ValueError(f"Multiple inputs found for {name}")
        if matches:
            found[name] = matches[0]
    return found


def archive_members(path):
    with ZipFile(path) as archive:
        result = {}
        for member in archive.infolist():
            name = PurePosixPath(member.filename).name
            if name in beauty_etl.MONTHS:
                if name in result:
                    raise ValueError(f"Duplicate archive member for {name}")
                result[name] = member
        return result


def discover(fashion, cosmetics):
    sources = []
    fashion_files = locate(fashion, FASHION_FILES.values())
    for role, name in FASHION_FILES.items():
        if name not in fashion_files:
            raise ValueError(f"Missing fashion input {name}")
        path = fashion_files[name]
        sources.append(("fashion", role, name, path, None, path.stat().st_size))

    monthly = locate(cosmetics, beauty_etl.MONTHS)
    if monthly and len(monthly) != len(beauty_etl.MONTHS):
        raise ValueError("Partial loose Cosmetics input. Supply all five CSVs or one complete ZIP.")
    if monthly:
        for name in beauty_etl.MONTHS:
            path = monthly[name]
            sources.append(("beauty", "events", name, path, None, path.stat().st_size))
        return sources
    archives = [cosmetics] if cosmetics.is_file() else sorted(cosmetics.rglob("*.zip"))
    candidates = [(path, archive_members(path)) for path in archives]
    complete = [(path, members) for path, members in candidates if len(members) == len(beauty_etl.MONTHS)]
    if len(complete) != 1:
        raise ValueError("Supply exactly one Cosmetics ZIP containing all five expected monthly CSVs")
    path, members = complete[0]
    for name in beauty_etl.MONTHS:
        member = members[name]
        sources.append(("beauty", "events", name, path, member.filename, member.file_size))
    return sources


@contextmanager
def open_csv(path, member):
    if member is None:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            yield handle
    else:
        with ZipFile(path) as archive, archive.open(member) as source:
            with io.TextIOWrapper(source, encoding="utf-8-sig", newline="") as handle:
                yield handle


def settings(config):
    fashion = config["fashion"]
    if fashion["return_sign"] not in {"unverified", "positive_magnitude", "signed"}:
        raise ValueError("Invalid return_sign policy")
    if fashion["interval_end"] not in {"unverified", "inclusive", "exclusive"}:
        raise ValueError("Invalid interval_end policy")
    if not re.fullmatch(r"[A-Z]{3}|UNKNOWN", fashion["currency"]):
        raise ValueError("Use an ISO three-letter currency or UNKNOWN")
    if not fashion["date_formats"]:
        raise ValueError("Supply at least one source date format")
    labels = [item.casefold() for key in ("true_return", "false_return") for item in fashion[key]]
    categories = [item.casefold() for key in ("full_price","promotion","markdown","clearance") for item in fashion[key]]
    if len(labels) != len(set(labels)) or len(categories) != len(set(categories)):
        raise ValueError("Overlapping return or sales-type labels")
    cutoff = fashion.get("analysis_cutoff")
    if cutoff is not None and type(cutoff) is not date:
        raise ValueError("analysis_cutoff must be a TOML date in YYYY-MM-DD form")
    if cutoff == date.max:
        raise ValueError("analysis_cutoff must be before 9999-12-31")
    forecast = config["forecast"]
    if (not forecast["horizons"] or any(type(n) is not int or n <= 0 for n in forecast["horizons"])
            or any(type(forecast[key]) is not int or forecast[key] < 1
                   for key in ("min_training_weeks","min_validation_origins"))):
        raise ValueError("Forecast horizons and thresholds must be positive integers")
    return fashion


def infer_cutoff(connection, configured):
    if configured:
        return configured
    maximum, = connection.execute("SELECT MAX(day) FROM retail_sale").fetchone()
    if maximum is None:
        raise ValueError("An explicit analysis_cutoff is required when no valid fashion sales date exists")
    return date.fromisoformat(maximum)


def write_json(path, content):
    path.write_text(json.dumps(content, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def semantic_findings(quality, fashion):
    if fashion["currency"] == "UNKNOWN":
        quality.summarize("fashion_currency_unverified", "HIGH")
    if fashion["return_sign"] == "unverified":
        quality.summarize("fashion_return_sign_unverified", "HIGH")
    if fashion["interval_end"] == "unverified":
        quality.summarize("inventory_interval_boundaries_unverified", "HIGH")
    if not fashion["stock_statuses"]:
        quality.summarize("inventory_status_pool_unapproved", "HIGH")
    if not fashion["stock_cost_verified"]:
        quality.summarize("inventory_cost_semantics_unverified", "HIGH")


def analyze(connection, quality, files, destination, fashion, forecast, provenance, cutoff):
    reconciliations = {file["name"]: file["reconciliation"] for file in files}
    if not all(item["balanced"] for item in reconciliations.values()):
        raise ValueError("Source-to-database reconciliation failed")
    if connection.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Referential integrity check failed")
    semantic_findings(quality, fashion)
    overlap = overlap_candidates(connection)
    quality.summarize("inventory_overlap_candidates", "HIGH", overlap)
    duplicate_beauty, = connection.execute("""
        SELECT COALESCE(SUM(n - 1),0)
        FROM (SELECT COUNT(*) n FROM beauty_event GROUP BY signature HAVING n > 1)
    """).fetchone()
    quality.summarize("beauty_duplicate_candidates", "MEDIUM", duplicate_beauty)
    trusted_sales = reconciliations[FASHION_FILES["sales"]]["complete"]
    trusted_inventory = reconciliations[FASHION_FILES["inventory"]]["complete"]
    end = day_after(cutoff.isoformat())
    first, = connection.execute("SELECT MIN(day) FROM retail_sale WHERE day < ?", (end,)).fetchone()
    start = first or cutoff.isoformat()
    gap_report = {}
    for domain, table, cap in (("fashion", "retail_sale", cutoff.isoformat()), ("beauty", "beauty_event", "9999-12-31")):
        minimum, maximum, days = connection.execute(
            f"SELECT MIN(day), MAX(day), COUNT(DISTINCT day) FROM {table} WHERE day <= ?", (cap,)
        ).fetchone()
        missing_days = (date.fromisoformat(maximum) - date.fromisoformat(minimum)).days + 1 - days if days else 0
        gap_report[domain] = {"first": minimum, "last": maximum, "observed_days": days, "internal_missing_days": missing_days}
        quality.summarize(f"{domain}_internal_missing_activity_days", "MEDIUM", missing_days)
        if days:
            current, last = date.fromisoformat(minimum), date.fromisoformat(maximum)
            while current < last:
                if current.isoformat() > minimum:
                    retail_etl.calendar(connection, current.isoformat())
                current += timedelta(days=1)
    kpis = commercial(connection, start, end, trusted_sales)
    inventory = inventory_metrics(connection, start, end, cutoff.isoformat(), fashion, kpis["total"], trusted_inventory)
    quality.summarize("missing_inventory_sku_store_days", "HIGH", inventory["sku_store_days"].get("missing", 0))
    quality.summarize("overlapping_inventory_sku_store_days", "HIGH", inventory["sku_store_days"].get("overlap", 0))
    reconciliation = reconcile_analytics(connection, kpis, start, end)
    if not all(result["balanced"] for result in reconciliation.values()):
        raise ValueError("Database-to-KPI reconciliation failed")
    fashion_series = write_fashion_panels(connection, destination, cutoff, fashion["stock_statuses"], forecast, trusted_sales, provenance)
    beauty_max, = connection.execute("SELECT MAX(day) FROM beauty_event").fetchone()
    beauty_cutoff = date.fromisoformat(beauty_max) if beauty_max else cutoff
    trusted_events = not duplicate_beauty and all(
        reconciliations[name]["complete"] for name in beauty_etl.MONTHS
    )
    beauty_series = write_beauty_panels(connection, destination, beauty_cutoff, forecast, trusted_events, provenance)
    for domain, series in (("fashion", fashion_series), ("beauty", beauty_series)):
        quality.summarize(f"{domain}_series_internal_week_gaps", "MEDIUM",
                          sum(item["internal_gap_weeks"] > 0 for item in series))
        quality.summarize(f"{domain}_series_with_no_eligible_horizon", "MEDIUM",
                          sum(not any(h["eligible"] for h in item["horizons"].values()) for item in series))
    missing = [{"file_id": file_id, "field": field, "rows": count}
               for (file_id, field), count in sorted(quality.missing.items())]
    context = {"input_provenance": provenance, "public_export": False}
    write_json(destination / "quality.json", {
        **context, "issues": quality.report(), "foreign_keys_valid": True, "quality_status": "REVIEW_REQUIRED" if any(
            issue["severity"] in {"HIGH", "CRITICAL"} for issue in quality.report()
        ) else "COMPLETE_WITH_DIAGNOSTICS",
        "source_reconciliation_balanced": True, "analytics_reconciliation_balanced": True,
    })
    write_json(destination / "completeness.json", {
        **context, "missing": missing, "inventory_days": inventory["sku_store_days"], "activity_coverage": gap_report, "files": reconciliations,
    })
    write_json(destination / "reconciliation.json", {
        **context, "money_scale": MONEY_SCALE, "fashion_period": {"start": start, "end_exclusive": end},
        "files": reconciliations, "analytical_groups": reconciliation, "kpis": kpis, "inventory": inventory,
    })
    write_json(destination / "forecast-readiness.json", {
        **context, "fashion_cutoff": cutoff.isoformat(), "beauty_cutoff": beauty_cutoff.isoformat(),
        "fashion": fashion_series, "beauty": beauty_series, "as_of_features_certified": False,
    })
    lines = ["# Data quality review", "", f"Input provenance: {provenance}", "",
             "Accepted rows reconcile to SQLite. Rejected rows are counted and traceable in the local database.",
             "Financial KPIs require verified conventions. Observational panels require a separate as-of feature build.", "",
             "| Severity | Issue | Count |", "|---|---|---:|"]
    lines.extend(f"| {q['severity']} | {q['code']} | {q['count']} |" for q in quality.report())
    (destination / "executive-quality.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(config, root=ROOT, *, provenance="OBSERVED", progress=print):
    if provenance not in {"OBSERVED", "SIMULATED"}:
        raise ValueError("Unknown input provenance")
    fashion = settings(config)
    paths = {name: resolve(root, value) for name, value in config["paths"].items()}
    repository = ROOT.resolve()
    try:
        relative_output = paths["output"].resolve().relative_to(repository)
    except ValueError:
        pass
    else:
        if relative_output.parts[:1] != ("output",):
            raise ValueError("In-repository output must be under the ignored output directory")
    sources = discover(paths["fashion"], paths["cosmetics"])
    paths["output"].mkdir(parents=True, exist_ok=True)
    fingerprints = {}
    for _, _, _, path, _, _ in sources:
        if path not in fingerprints:
            progress(f"Hashing {path.name}")
            fingerprints[path] = digest(path)
    files = [
        {"domain": domain, "role": role, "name": name, "sha256": fingerprints[path],
         "checksum_scope": "whole_zip" if member else "csv", "uncompressed_bytes": size}
        for domain, role, name, path, member, size in sources
    ]
    code_paths = [SCHEMA, *sorted((ROOT / "src").rglob("*.py"))]
    code = sha256("".join(digest(path) for path in code_paths).encode()).hexdigest()
    key_data = {
        "schema_version": 2, "implementation_sha256": code, "input_provenance": provenance,
        "files": files, "fashion": fashion, "forecast": config["forecast"],
    }
    key = sha256(json.dumps(key_data, sort_keys=True, default=str).encode()).hexdigest()
    target = paths["output"] / key
    if (target / "manifest.json").is_file():
        if not (target / "planning.sqlite").is_file():
            raise ValueError("Cached manifest exists but planning.sqlite is missing")
        progress("Using completed matching snapshot")
        return target
    estimated_space = 64 * 1024**2 + 4 * sum(size for *_, size in sources)
    if shutil.disk_usage(paths["output"]).free < estimated_space:
        raise ValueError(f"Insufficient free disk space. Need an estimated {estimated_space:,} bytes.")
    with TemporaryDirectory(prefix=".phase2-", dir=paths["output"]) as temporary:
        staging = Path(temporary) / "snapshot"
        staging.mkdir()
        with closing(sqlite3.connect(staging / "planning.sqlite")) as connection:
            connection.executescript(SCHEMA.read_text(encoding="utf-8"))
            connection.execute("PRAGMA temp_store=FILE")
            quality = Quality(connection)
            with connection:
                # Load sales first to infer a finite inventory cutoff when none is configured.
                for index, (domain, role, name, path, member, _) in enumerate(sources, start=1):
                    progress(f"Ingesting {index}/{len(sources)}: {name}")
                    fingerprint = fingerprints[path]
                    connection.execute("INSERT INTO input_file VALUES (?, ?, ?, ?, ?, ?)", (
                        index, domain, role, name, fingerprint, provenance,
                    ))
                    with open_csv(path, member) as handle:
                        if domain == "beauty":
                            result = beauty_etl.ingest(connection, handle, index, quality)
                        else:
                            cfg = fashion
                            if role == "inventory":
                                cfg = fashion | {"analysis_cutoff": infer_cutoff(connection, fashion.get("analysis_cutoff"))}
                            result = retail_etl.ingest(connection, handle, index, role, cfg, quality)
                    files[index - 1]["reconciliation"] = result
                for path, expected in fingerprints.items():
                    if digest(path) != expected:
                        raise ValueError(f"Input changed during processing: {path.name}")
                cutoff = infer_cutoff(connection, fashion.get("analysis_cutoff"))
                progress("Reconciling financial totals and assessing forecasting readiness")
                analyze(connection, quality, files, staging, fashion, config["forecast"], provenance, cutoff)
        write_json(staging / "manifest.json", {
            "snapshot_id": key, **key_data, "public_export": False,
        } | {"fashion": {key: value.isoformat() if isinstance(value, date) else value
                         for key, value in fashion.items()}})
        try:
            staging.rename(target)
        except OSError:
            if not (target / "manifest.json").is_file():
                raise
    return target
