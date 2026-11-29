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
from time import monotonic

from src.data.config import ROOT, load_config
from src.data.extended_retail import comparison_difference, ingest, retail_input_profile, RETURN_POLICIES, select
from src.data.integration_cache import copy_domain, materialize
from src.data.integration_domains import optional_domains
from src.data.integration_preflight import extended, INPUT_ERRORS, optional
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


def source_manifest(sources, selected, other, progress, output, dry_run):
    inputs = [(key, path, None, path.stat().st_size)
              for key, path in sources.items() if key != "beauty" and path]
    inputs.extend((name, path, member, size) for name, path, member, size in sources["beauty"])
    needed = 64 * 1024**2 + 5 * sum(size for *_, size in inputs)
    existing = next(path for path in (output.resolve(), *output.resolve().parents) if path.exists())
    free = shutil.disk_usage(existing).free
    if free < needed:
        raise ValueError(f"Insufficient free disk space for ingestion. Estimated need: {needed:,} bytes.")
    checksums = {}
    entries = []
    for role, path, member, size in inputs:
        if not dry_run and path not in checksums:
            started = monotonic()
            progress(f"Hashing {path.name}")
            checksums[path] = digest(path)
            progress(f"Hashed {path.name} in {monotonic() - started:.1f}s")
        entries.append({
            "role": role, "name": path.name, "member": member, "sha256": checksums.get(path),
            "checksum_scope": "whole_archive" if member else "file", "uncompressed_bytes": size,
            "extended_retail_role": "selected" if path == selected else "comparison" if path == other else None,
        })
    return entries, checksums, {"estimated_required_bytes": needed, "status": "Sufficient"}


def commercial_summary(db, profile, config):
    fields = {"revenue", "cogs"}
    verified = (config["commercial_semantics_verified"] and config["grain_verified"]
                and config["currency"] != "UNKNOWN" and config["return_policy"] != "unverified"
                and not profile["rejected"] and profile["loaded"]
                and fields <= profile["mapping"].keys())
    unresolved = db.execute("""SELECT 1 FROM extended_issue WHERE code IN (
        'invalid_revenue','invalid_cogs','currency_unverified_or_mixed','duplicate_business_key',
        'negative_unverified','return_policy_unverified','invalid_return_indicator',
        'assortment_conflict','unit_unverified_or_mixed') LIMIT 1""").fetchone()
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
    retail = config["retail"]
    if retail["return_policy"] not in RETURN_POLICIES:
        raise ValueError("Unsupported return_policy")
    for key in ("grain_verified", "panel_coverage_verified", "historical_inventory_verified",
                "commercial_semantics_verified", "discount_rate_is_percent"):
        if key in retail and type(retail[key]) is not bool:
            raise ValueError(f"retail.{key} must be a TOML boolean.")
    if "date_formats" in retail and (not isinstance(retail["date_formats"], list)
            or not retail["date_formats"] or any(not isinstance(item, str) or not item for item in retail["date_formats"])):
        raise ValueError("retail.date_formats must be a nonempty TOML array of date formats.")
    if not re.fullmatch(r"[A-Z]{3}|UNKNOWN", retail["currency"]):
        raise ValueError("Configure an ISO currency code or UNKNOWN")


def verify_inputs(checksums, paths):
    if any(digest(path) != checksums[path] for path in paths):
        raise ValueError("An input changed during processing. Run again against immutable files.")


def build_extended(db, stage, selected, other, config, contract, checksums, provenance, progress):
    if other:
        progress("Comparing CSV and Parquet without combining their records")
        difference = comparison_difference(db, selected, other)
        if difference is not None:
            raise ValueError(f"CSV and Parquet are not equivalent under the source comparison contract. {difference}")
    progress(f"Profiling return indicators before loading {selected.name}")
    returns = retail_input_profile(selected, contract["mapping"], progress)
    profile, reconciliation = ingest(
        db, selected, config["retail"], (contract["mapping"], contract["schema_profile"]),
        expected_records=returns["source_records"], progress=progress,
    )
    if not reconciliation["balanced"] or profile["source_records"] != returns["source_records"]:
        raise ValueError("Extended Retail source-to-database reconciliation failed")
    verify_inputs(checksums, {selected, other} - {None})
    progress("Building demand and forecasting readiness reports")
    with (
        (stage / "extended_daily_observations.jsonl").open("w", encoding="utf-8") as daily,
        (stage / "extended_weekly_observations.jsonl").open("w", encoding="utf-8") as weekly,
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
    artifact_csv(stage / "inventory_anomaly_summary.csv", inventory, "code")
    artifact_csv(stage / "demand_characterization.csv", demand, "level")
    artifact_csv(stage / "forecasting_readiness.csv", ready, "level")
    artifact_csv(stage / "feature_availability_registry.csv", list(feature_registry(profile["mapping"])), "feature")
    return {
        "profile": profile, "reconciliation": reconciliation, "returns": returns, "issues": issues,
        "commercial": commercial_summary(db, profile, config["retail"]),
        "eligible": sum(item["eligible"] for item in ready), "opportunities": len(ready),
        "readiness_blocks": sorted({item["reason"] for item in ready if item["reason"]}),
    }, True


def initialize(db, schema):
    for script in schema:
        db.executescript(script)


def optional_snapshots(db, sources, checksums, config, phase2, staging, provenance, progress,
                       cache, implementation, schema):
    empty = {"sales": None, "inventory": None, "beauty": [], "catalog": None}
    results, issues = optional_domains(db, empty, {}, phase2, config, staging, provenance, progress)
    for domain, names in (("fashion", ("sales", "inventory")), ("beauty", ("beauty",)), ("catalog", ("catalog",))):
        subset = empty | {name: sources[name] for name in names}
        if not any(subset[name] for name in names):
            continue
        paths = {path for name in names if name != "beauty" and (path := subset[name])}
        paths.update(path for _, path, _, _ in subset["beauty"])
        files = ([(name, subset[name].name, checksums[subset[name]]) for name in names if name != "beauty" and subset[name]]
                 + [(name, path.name, checksums[path], member) for name, path, member, _ in subset["beauty"]])
        settings = {
            "fashion": (phase2["fashion"], config["forecast"]),
            "beauty": config["forecast"],
            "catalog": config["catalog"],
        }[domain]

        def build(source_db, stage):
            related, findings = optional_domains(
                source_db, subset, checksums, phase2, config, stage, provenance, progress, include_assumptions=False,
            )
            result = related[domain]
            verify_inputs(checksums, paths)
            outcomes = list(result.get("files", {}).values()) if domain != "catalog" else [result]
            valid = bool(outcomes) and all(
                entry.get("balanced", domain == "catalog") and not entry.get("status", "").startswith("Rejected")
                for entry in outcomes
            )
            if any(entry.get("balanced") is False for entry in outcomes):
                raise ValueError(f"{domain.capitalize()} source-to-database reconciliation failed.")
            if domain == "fashion" and not all(
                item["balanced"] for item in result.get("analytical_reconciliation", {}).values()
            ):
                raise ValueError("Fashion database-to-analytical reconciliation failed.")
            return {"result": result, "issues": findings}, valid

        def consume(folder, payload):
            copy_domain(db, domain, folder, staging)
            results[domain] = payload["result"]
            issues.extend(payload["issues"])

        materialize(cache, domain, (implementation, files, settings, provenance), schema, build, consume, progress)
    return results, issues


def exchange(db, sources, selected, other, checksums, config, phase2, staging, provenance, progress,
             format_policy, preflight, cache, implementation, mode):
    schema = [SCHEMA.read_text(encoding="utf-8"), MIGRATION.read_text(encoding="utf-8")]
    initialize(db, schema)
    output = {}

    def consume(folder, result):
        copy_domain(db, "extended", folder, staging)
        output.update(result)

    if selected is not None:
        contract = preflight["primary"]
        materialize(
            cache, "extended",
            (implementation, selected.name, checksums[selected], checksums.get(other), config["retail"],
             config["forecast"], contract, provenance),
            schema,
            lambda source_db, stage: build_extended(
                source_db, stage, selected, other, config, contract, checksums, provenance, progress,
            ),
            consume, progress,
        )
    profile = output.get("profile", {})
    if selected is not None:
        profile["format_comparison"] = format_policy["comparison_status"]
        write_json(staging / "return_indicator_profile.json", output["returns"] | {"input_provenance": provenance})
    domains, optional_issues = optional_snapshots(
        db, sources, checksums, config, phase2, staging, provenance, progress, cache, implementation, schema,
    )
    for domain in ("fashion", "beauty", "catalog"):
        if domain in {"beauty", "catalog"} and mode not in ("all", domain):
            domains[domain]["status"] = "Excluded by mode"
        if domain == "fashion" and mode in {"beauty", "catalog"}:
            domains[domain]["status"] = "Excluded by mode"
    rejected = {key: finding for key, finding in preflight["optional"].items() if "status" in finding}
    for role, finding in rejected.items():
        if role in {"sales", "inventory"}:
            domains["fashion"]["files"][role] = finding
            if domains["fashion"]["status"] == "Unavailable":
                domains["fashion"]["status"] = "No usable input"
        elif role in {"catalog", "beauty"}:
            domains[role].update(finding)
        else:
            domains["beauty"]["files"][role] = finding
            if domains["beauty"]["status"] == "Unavailable":
                domains["beauty"]["status"] = "Partial or invalid"
    write_json(staging / "ingestion_preflight.json", preflight)
    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Data relationships failed SQLite foreign key validation")
    catalog_result = domains["catalog"]
    context = {"input_provenance": provenance, "public_export": False}
    counts = {domain: data.get("status") for domain, data in domains.items()}
    write_json(staging / "source_profile.json", {**context, "extended_retail": profile, "other_domains": domains})
    write_json(staging / "data_quality_report.json", {
        **context, "extended_retail": output.get("issues", []), "related_domains": optional_issues,
        "foreign_keys_valid": True, "optional_preflight_failures": rejected,
        "readiness_blocks": output.get("readiness_blocks", []),
        "catalog_exceptions": {key: catalog_result[key] for key in (
            "rejected", "invalid_prices", "duplicate_candidates"
        ) if key in catalog_result},
    })
    write_json(staging / "reconciliation_report.json", {
        **context, "extended_retail": output.get("reconciliation"),
        "extended_retail_commercial": output.get("commercial"),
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
    notes = [
        "# Executive data readiness", "", f"Input provenance: {provenance}. Snapshot distribution: private.",
        *([
            f"Extended Retail loaded {profile['loaded']:,} records and quarantined {profile['rejected']:,}.",
            f"Date coverage: {profile['first']} through {profile['last']}.",
            f"Chronological coverage supports {output['eligible']} of {output['opportunities']} series and horizon combinations.",
            f"Extended Retail format comparison: {format_policy['comparison_status']}.",
            f"Unknown return-indicator records: {output['returns']['unknown_records']:,}.",
        ] if selected is not None else []),
        "Readiness measures coverage. Predictive accuracy and as-of feature availability remain unverified.",
        "Source financial totals reconcile for parsed records. Review quality findings before using commercial metrics.",
        "", "## Independent domains", "", *[f"- {key.capitalize()}: {value}" for key, value in counts.items()],
    ]
    (staging / "executive_data_readiness.md").write_text("\n".join(notes) + "\n", encoding="utf-8")


def run(sources, config, phase2, output, *, preference="csv", dry_run=False, csv_only=False,
        provenance="OBSERVED", progress=print, mode="all"):
    validate(config)
    if mode == "core":
        sources = sources | {"beauty": [], "catalog": None, "discovery_failures": {
            name: finding for name, finding in sources.get("discovery_failures", {}).items()
            if name in {"sales", "inventory"}
        }}
    elif mode in {"beauty", "catalog"}:
        excluded = {"csv": None, "parquet": None, "sales": None, "inventory": None}
        excluded.update({"catalog": None} if mode == "beauty" else {"beauty": []})
        sources = sources | excluded | {"discovery_failures": {
            name: finding for name, finding in sources.get("discovery_failures", {}).items() if name == mode
        }}
    if csv_only and (sources["parquet"] or preference == "parquet"):
        raise ValueError("CSV-only mode cannot be combined with Parquet selection.")
    if mode in {"core", "all"} and csv_only and not sources["csv"]:
        raise ValueError("CSV-only mode requires sales_txn.csv or an explicit CSV path.")
    selected, other = (None, None) if mode in {"beauty", "catalog"} else select(
        sources["csv"], sources["parquet"], preference,
    )
    format_policy = {
        "selection_mode": "CSV-only" if csv_only else "Default",
        "selected_file": selected.name if selected else None,
        "comparison_status": "Unresolved; comparison skipped by request" if csv_only else (
            "Pending ingestion" if dry_run and other else "Verified equivalent" if other else "No alternate supplied"
        ),
    }
    if selected is None:
        format_policy = {"selection_mode": "Optional only", "comparison_status": "Not applicable"}
    elif csv_only:
        format_policy.update(
            authoritative_format="CSV",
            discrepancy="The reported CSV/Parquet discrepancy remains unresolved. The alternate was excluded from discovery and comparison for this run.",
        )
    ensure_private(output)
    progress("Checking source formats, effective configuration, and available disk space")
    failures = []

    def inspect(path):
        if path is None:
            return None
        try:
            finding = extended(path, config["retail"])
        except INPUT_ERRORS as error:
            failures.append(f"{path.name}: {error}")
            return None
        if finding["warnings"]:
            progress(f"{path.name} sample warnings: {json.dumps(finding['warnings'], sort_keys=True)}")
        if path == selected:
            count = finding["sampled_records"]
            if not count:
                failures.append("Extended Retail is empty. Verify the selected source file.")
            elif finding["warnings"].get("invalid_or_missing_observation_date") == count:
                failures.append("No observation dates in the preflight sample could be parsed.")
        return finding

    primary, alternate = inspect(selected), inspect(other)
    sources, optional_results = optional(sources, config, phase2)
    for label, finding in optional_results.items():
        if "status" in finding:
            progress(f"Optional input {label}: {finding['message']}")
        elif finding["warnings"]:
            progress(f"{label} sample warnings: {json.dumps(finding['warnings'], sort_keys=True)}")
    if failures:
        raise ValueError("Preflight rejected the primary input set. " + " ".join(failures))
    inputs, checksums, disk = source_manifest(sources, selected, other, progress, output, dry_run)
    preflight = {"primary": primary, "alternate": alternate, "optional": optional_results, "disk": disk}
    if dry_run:
        return {"inputs": inputs, "selected_headers": (primary or {}).get("headers"), "mapping": (primary or {}).get("mapping"),
                "equivalence": format_policy["comparison_status"], "extended_retail_input_policy": format_policy,
                "preflight": preflight}
    output.mkdir(parents=True, exist_ok=True)
    paths = [SCHEMA, MIGRATION, *sorted((ROOT / "src").rglob("*.py")),
             ROOT / "config/sources.toml", ROOT / "config/planning_scenarios.toml", ROOT / "config/integration.toml"]
    implementation = sha256("".join(digest(path) for path in paths).encode()).hexdigest()
    identity = {"mode": mode, "inputs": inputs, "config": config, "phase2": phase2, "input_provenance": provenance,
                "extended_retail_input_policy": format_policy, "preflight": preflight,
                "implementation_sha256": implementation}
    identity = json.loads(json.dumps(identity, default=str))
    key = sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    target = output / key
    if (target / "manifest.json").is_file() and (target / "integration.sqlite").is_file():
        progress("Reusing the completed private snapshot")
        return target
    started = monotonic()
    with TemporaryDirectory(dir=output, prefix=".integration-") as work:
        staging = Path(work) / "snapshot"
        staging.mkdir()
        with closing(sqlite3.connect(staging / "integration.sqlite", uri=True)) as db, db:
            exchange(
                db, sources, selected, other, checksums, config, phase2, staging, provenance, progress,
                format_policy, preflight, output / ".source-cache", implementation, mode,
            )
        write_json(staging / "manifest.json", identity | {"snapshot": key, "public_export": False})
        try:
            staging.rename(target)
        except OSError:
            if not ((target / "manifest.json").is_file() and (target / "integration.sqlite").is_file()):
                raise
    progress(f"Completed private snapshot in {monotonic() - started:.1f}s")
    return target
