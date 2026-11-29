"""Keep validated domain snapshots private and publish them atomically."""

from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory

TABLES = {
    "extended": ("extended_product", "extended_store", "extended_observation", "extended_issue", "extended_rejected"),
    "fashion": ("input_file", "calendar", "retailer_product", "retailer_store", "retailer_supplier",
                "retailer_channel", "sales_type", "stock_status", "retail_sale", "stock_interval", "ingestion_exception"),
    "beauty": ("input_file", "calendar", "beauty_product", "beauty_event", "ingestion_exception"),
    "catalog": ("catalog_snapshot",),
}


def cache_key(identity):
    return sha256(json.dumps(identity, sort_keys=True, default=str).encode()).hexdigest()


def materialize(root, domain, identity, schema, build, consume, progress):
    """Publish only completed, reconciled builds. Discard interrupted staging."""
    folder = root / domain
    folder.mkdir(parents=True, exist_ok=True)
    key = cache_key(identity)
    target = folder / key
    if complete(target, key):
        progress(f"Reusing validated {domain} snapshot")
        consume(target, load_summary(target, key))
        return
    with TemporaryDirectory(dir=folder, prefix=".building-") as work:
        staging = Path(work) / "snapshot"
        staging.mkdir()
        with closing(sqlite3.connect(staging / "domain.sqlite")) as db, db:
            for script in schema:
                db.executescript(script)
            db.execute("PRAGMA temp_store=FILE")
            payload, cacheable = build(db, staging)
            if db.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError(f"{domain.capitalize()} snapshot failed its foreign key check.")
        if not cacheable:
            consume(staging, payload)
            return
        (staging / "summary.json").write_text(
            json.dumps({"key": key, "summary": payload}, ensure_ascii=False), encoding="utf-8",
        )
        try:
            staging.rename(target)
        except OSError:
            if not complete(target, key):
                raise
        consume(target, payload)


def complete(path, key):
    if not (path / "domain.sqlite").is_file():
        return False
    try:
        load_summary(path, key)
    except (OSError, ValueError, KeyError):
        return False
    return True


def load_summary(path, key):
    value = json.loads((path / "summary.json").read_text(encoding="utf-8"))
    if value["key"] != key:
        raise ValueError("Cache identity does not match.")
    return value["summary"]


def copy_domain(db, domain, source, output):
    database = source / "domain.sqlite"
    # Each domain commits inside an unpublished destination. Detach before staging cleanup.
    db.execute(f"ATTACH DATABASE ? AS {domain}_cache", (database.resolve().as_uri() + "?mode=ro",))
    try:
        with db:
            for table in TABLES[domain]:
                insert = "INSERT OR IGNORE" if table == "calendar" else "INSERT"
                db.execute(f"{insert} INTO main.{table} SELECT * FROM {domain}_cache.{table}")
    finally:
        db.execute(f"DETACH DATABASE {domain}_cache")
    for artifact in source.iterdir():
        if artifact.suffix in {".csv", ".jsonl"}:
            shutil.copyfile(artifact, output / artifact.name)
