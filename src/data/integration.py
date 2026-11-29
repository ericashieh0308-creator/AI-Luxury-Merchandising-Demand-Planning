"""Publish content-addressed private integration snapshots after successful validation."""

from contextlib import closing
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
from tempfile import TemporaryDirectory

from src.data.config import ROOT, load_config
from src.data.extended_retail import comparison_difference, header_mapping, ingest, records, REQUIRED, select
from src.data.integration_domains import optional_domains
from src.data.pipeline import digest, SCHEMA, write_json
from src.forecasting.extended_readiness import evaluate, feature_registry

MIGRATION = ROOT / "sql/migrations/003_extended_retail.sql"
ACTIVE_SOURCES = ("extended_retail", "fashion", "cosmetics", "sephora_catalog", "public_demo")


def artifact_csv(path, rows, default_field):
    fields = list(dict.fromkeys(key for row in rows for key in row)) or [default_field]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def ensure_private(path):
    path = path.resolve()
    try:
        relative = path.relative_to(ROOT.resolve())
    except ValueError:
        return
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", "--quiet", "--", (relative / ".privacy-probe").as_posix()],
        cwd=ROOT, check=False,
    )
    if result.returncode != 0 or relative.parts[:1] != ("output",):
        raise ValueError("In-repository snapshots must be under the Git-ignored output directory")


def source_manifest(sources, selected, other, progress):
    inputs = [(key, path, None, path.stat().st_size)
              for key, path in sources.items() if key != "beauty" and path]
    inputs.extend((name, path, member, size) for name, path, member, size in sources["beauty"])
    checksums = {}
    entries = []
    for role, path, member, size in inputs:
        if path not in checksums:
            progress(f"Hashing {path.name}")
            checksums[path] = digest(path)
        entries.append({
            "role": role, "name": path.name, "member": member, "sha256": checksums[path],
            "checksum_scope": "whole_archive" if member else "file", "uncompressed_bytes": size,
            "extended_retail_role": "selected" if path == selected else "comparison" if path == other else None,
        })
    return entries, checksums


def commercial_summary(db, profile, config):
    fields = {"revenue", "cogs"}
    verified = (config["commercial_semantics_verified"] and config["grain_verified"]
                and config["currency"] != "UNKNOWN" and not profile["rejected"] and profile["loaded"]
                and fields <= profile["mapping"].keys())
    unresolved = db.execute("""SELECT 1 FROM extended_issue WHERE code IN (
        'invalid_revenue','invalid_cogs','currency_unverified_or_mixed','duplicate_business_key',
        'negative_unverified','assortment_conflict','unit_unverified_or_mixed') LIMIT 1""").fetchone()
    sums = db.execute("""SELECT SUM(revenue),SUM(cogs),COUNT(revenue),COUNT(cogs)
                         FROM extended_observation""").fetchone()
    usable = bool(verified and not unresolved and sums[2] == sums[3] == profile["loaded"])
    revenue, cogs = sums[:2] if usable else (None, None)
    margin = revenue - cogs if usable else None
    return {
        "currency": config["currency"], "money_scale": 10_000, "net_revenue": revenue,
        "net_cogs": cogs, "gross_margin": margin,
        "gross_margin_percentage": margin / revenue if usable and revenue > 0 else None,
        "withheld": {
            "margin": None if usable else "Requires verified accounting semantics, currency, complete amounts and unique grain",
            "inventory_turnover_and_days": "Requires verified stock valuation and time-weighted cost coverage",
            "weeks_of_supply_and_overstock": "Requires verified as-of stock and an approved demand horizon",
            "slow_moving_dead_stock_and_aging": "Requires known on-hand snapshot timing and approved activity definitions",
            "markdown_and_promotional_mix": "Requires verified discount and promotion classification",
            "replenishment_priority": "Requires verified inventory availability, demand and replenishment policy",
        },
    }


def validate(config):
    forecast = config["forecast"]
    values = [*forecast["horizons"], forecast["min_training_weeks"],
              forecast["min_validation_origins"], forecast["annual_training_weeks"]]
    if not forecast["horizons"] or any(type(value) is not int or value < 1 for value in values):
        raise ValueError("Forecast horizons and thresholds must be positive integers")
    if not re.fullmatch(r"[A-Z]{3}|UNKNOWN", config["retail"]["currency"]):
        raise ValueError("Configure an ISO currency code or UNKNOWN")


def exchange(db, sources, selected, other, checksums, config, phase2, staging, provenance, progress, format_policy):
    db.executescript(SCHEMA.read_text(encoding="utf-8"))
    db.executescript(MIGRATION.read_text(encoding="utf-8"))
    db.execute("PRAGMA temp_store=FILE")
    if other:
        progress("Comparing CSV and Parquet without combining their records")
        difference = comparison_difference(db, selected, other)
        if difference is not None:
            raise ValueError(f"CSV and Parquet are not equivalent under the source comparison contract. {difference}")
    progress(f"Loading Extended Retail from {selected.name}")
    profile, reconciliation = ingest(db, selected, config["retail"])
    profile["format_comparison"] = format_policy["comparison_status"]
    if not reconciliation["balanced"]:
        raise ValueError("Extended Retail source-to-database reconciliation failed")
    domains, optional_issues = optional_domains(db, sources, checksums, phase2, config, staging, provenance, progress)
    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Data relationships failed SQLite foreign key validation")
    if any(digest(path) != value for path, value in checksums.items()):
        raise ValueError("An input changed during processing. Run again against immutable files.")
    with (
        (staging / "extended_daily_observations.jsonl").open("w", encoding="utf-8") as daily,
        (staging / "extended_weekly_observations.jsonl").open("w", encoding="utf-8") as weekly,
    ):
        demand, ready = evaluate(
            db, config["forecast"], config["retail"], profile,
            lambda row: daily.write(json.dumps(row | {"input_provenance": provenance}) + "\n"),
            lambda row: weekly.write(json.dumps(row | {"input_provenance": provenance}) + "\n"),
        )
    issues = [
        {"severity": severity, "code": code, "count": count}
        for severity, code, count in db.execute("""
            SELECT severity,code,COUNT(*) FROM extended_issue GROUP BY 1,2 ORDER BY 1,2
        """)
    ]
    inventory = [issue for issue in issues if any(word in issue["code"] for word in (
        "inventory", "last_sale", "last_replenishment", "discount"
    ))]
    artifact_csv(staging / "inventory_anomaly_summary.csv", inventory, "code")
    artifact_csv(staging / "demand_characterization.csv", demand, "level")
    artifact_csv(staging / "forecasting_readiness.csv", ready, "level")
    artifact_csv(staging / "feature_availability_registry.csv", list(feature_registry(profile["mapping"])), "feature")
    catalog_result = domains["catalog"]
    context = {"input_provenance": provenance, "public_export": False}
    counts = {domain: data.get("status") for domain, data in domains.items()}
    write_json(staging / "source_profile.json", {**context, "extended_retail": profile, "other_domains": domains})
    write_json(staging / "data_quality_report.json", {
        **context, "extended_retail": issues, "related_domains": optional_issues,
        "foreign_keys_valid": True,
        "readiness_blocks": sorted({item["reason"] for item in ready if item["reason"]}),
        "catalog_exceptions": {key: catalog_result[key] for key in (
            "rejected", "invalid_prices", "duplicate_candidates"
        ) if key in catalog_result},
    })
    write_json(staging / "reconciliation_report.json", {
        **context, "extended_retail": reconciliation,
        "extended_retail_commercial": commercial_summary(db, profile, config["retail"]),
        "fashion": {key: domains["fashion"][key] for key in (
            "files", "analytical_reconciliation", "kpis", "inventory"
        ) if key in domains["fashion"]},
        "beauty_files": domains["beauty"]["files"],
    })
    registry = load_config(ROOT / "config/sources.toml")
    write_json(staging / "source_governance_report.json", {
        **context, "sources": {key: registry[key] for key in ACTIVE_SOURCES},
        "extended_retail_input_policy": format_policy,
        "provenance_classes": ["OBSERVED", "DERIVED", "FORECAST", "SIMULATED", "ASSUMPTION"],
    })
    eligible = sum(item["eligible"] for item in ready)
    notes = [
        "# Executive data readiness", "", f"Input provenance: {provenance}. Snapshot distribution: private.",
        f"Extended Retail loaded {profile['loaded']} records and quarantined {profile['rejected']}.",
        f"Chronological coverage supports {eligible} of {len(ready)} series and horizon combinations under the configured gates.",
        f"Extended Retail format comparison: {format_policy['comparison_status']}.",
        "Readiness measures coverage. Predictive accuracy and as-of feature availability remain unverified.",
        "Source financial totals reconcile for parsed records. Review quality findings before using commercial metrics.",
        "", "## Independent domains", "", *[f"- {key.capitalize()}: {value}" for key, value in counts.items()],
    ]
    (staging / "executive_data_readiness.md").write_text("\n".join(notes) + "\n", encoding="utf-8")


def run(sources, config, phase2, output, *, preference="csv", dry_run=False, csv_only=False,
        provenance="OBSERVED", progress=print):
    validate(config)
    if csv_only and (sources["parquet"] or preference == "parquet"):
        raise ValueError("CSV-only mode cannot be combined with Parquet selection.")
    if csv_only and not sources["csv"]:
        raise ValueError("CSV-only mode requires sales_txn.csv or an explicit CSV path.")
    selected, other = select(sources["csv"], sources["parquet"], preference)
    format_policy = {
        "selection_mode": "CSV-only" if csv_only else "Default",
        "selected_file": selected.name,
        "comparison_status": "Unresolved; comparison skipped by request" if csv_only else (
            "Pending ingestion" if dry_run and other else "Verified equivalent" if other else "No alternate supplied"
        ),
    }
    if csv_only:
        format_policy.update(
            authoritative_format="CSV",
            discrepancy="The reported CSV/Parquet discrepancy remains unresolved. The alternate was excluded from discovery and comparison for this run.",
        )
    ensure_private(output)
    inputs, checksums = source_manifest(sources, selected, other, progress)
    if dry_run:
        # Primary schema inspection for the selected format. No analytical outputs are written.
        with records(selected) as (headers, _):
            mapping = header_mapping(headers, config["retail"]["columns"], REQUIRED)
        return {"inputs": inputs, "selected_headers": headers, "mapping": mapping,
                "equivalence": format_policy["comparison_status"], "extended_retail_input_policy": format_policy}
    output.mkdir(parents=True, exist_ok=True)
    needed = 64 * 1024**2 + 5 * sum(entry["uncompressed_bytes"] for entry in inputs)
    if shutil.disk_usage(output).free < needed:
        raise ValueError(f"Insufficient free disk space for ingestion. Estimated need: {needed:,} bytes.")
    paths = [SCHEMA, MIGRATION, *sorted((ROOT / "src").rglob("*.py")),
             ROOT / "config/sources.toml", ROOT / "config/planning_scenarios.toml"]
    identity = {"inputs": inputs, "config": config, "phase2": phase2, "input_provenance": provenance,
                "extended_retail_input_policy": format_policy,
                "implementation_sha256": sha256("".join(digest(path) for path in paths).encode()).hexdigest()}
    identity = json.loads(json.dumps(identity, default=str))
    key = sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    target = output / key
    if (target / "manifest.json").is_file() and (target / "integration.sqlite").is_file():
        progress("Reusing the completed private snapshot")
        return target
    with TemporaryDirectory(dir=output, prefix=".integration-") as work:
        staging = Path(work) / "snapshot"
        staging.mkdir()
        with closing(sqlite3.connect(staging / "integration.sqlite")) as db, db:
            exchange(db, sources, selected, other, checksums, config, phase2, staging, provenance, progress, format_policy)
        write_json(staging / "manifest.json", identity | {"snapshot": key, "public_export": False})
        try:
            staging.rename(target)
        except OSError:
            if not ((target / "manifest.json").is_file() and (target / "integration.sqlite").is_file()):
                raise
    return target
