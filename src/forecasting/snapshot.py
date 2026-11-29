"""Open a completed core snapshot without reingesting private source files."""

from contextlib import ExitStack, closing, contextmanager
from hashlib import sha256
import json
import sqlite3

from src.data.pipeline import digest


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


class InvalidSnapshot(ValueError):
    """A candidate failed identity or database validation."""


@contextmanager
def validated_snapshot(path, provenance):
    with ExitStack() as stack:
        try:
            verified = stack.enter_context(_open_verified(path, provenance))
        except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
            raise InvalidSnapshot(str(error)) from error
        yield verified


@contextmanager
def _open_verified(path, provenance):
    manifest = read_json(path / "manifest.json")
    identity = {key: value for key, value in manifest.items() if key not in {"snapshot", "public_export"}}
    key = sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    if (manifest.get("snapshot") != key or manifest.get("mode") != "core"
            or manifest.get("input_provenance") != provenance or manifest.get("public_export") is not False):
        raise ValueError("Snapshot identity, core mode, or provenance is invalid.")
    if manifest.get("extended_retail_input_policy", {}).get("authoritative_format") != "CSV":
        raise ValueError("A completed CSV-authoritative core snapshot is required.")
    selected = [entry for entry in manifest["inputs"] if entry.get("extended_retail_role") == "selected"]
    if len(selected) != 1 or selected[0]["role"] != "csv" or not selected[0].get("sha256"):
        raise ValueError("Snapshot lacks a selected CSV source checksum.")
    profile = read_json(path / "source_profile.json")
    reconciliation = read_json(path / "reconciliation_report.json")["extended_retail"]
    source = profile["extended_retail"]
    database = path / "integration.sqlite"
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA quick_check").fetchall() != [("ok",)] or db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Snapshot database integrity or foreign key validation failed.")
        count, first, last, units, revenue, cogs = db.execute("""
            SELECT COUNT(*), MIN(day), MAX(day), COALESCE(SUM(units),0),
                   COALESCE(SUM(revenue),0), COALESCE(SUM(cogs),0) FROM extended_observation
        """).fetchone()
        rejected, = db.execute("SELECT COUNT(*) FROM extended_rejected").fetchone()
        if (not count or (count, first, last, rejected, count + rejected) != tuple(source[name] for name in
                ("loaded", "first", "last", "rejected", "source_records"))
                or not reconciliation["balanced"]
                or reconciliation["database_totals"] != {"units": units, "revenue": revenue, "cogs": cogs}):
            raise ValueError("Snapshot row counts, date coverage, or parsed financial totals do not reconcile.")
        yield db, manifest, source, digest(database)


def candidate_snapshots(root):
    """Find recent actual core snapshots without probing synthetic databases."""
    candidates = []
    for path in root.glob("*/manifest.json"):
        try:
            manifest = read_json(path)
            if manifest.get("mode") == "core" and manifest.get("input_provenance") == "OBSERVED":
                candidates.append((path.stat().st_mtime_ns, path.parent))
        except (ValueError, OSError):
            continue
    return [path for _, path in sorted(candidates, reverse=True)]
