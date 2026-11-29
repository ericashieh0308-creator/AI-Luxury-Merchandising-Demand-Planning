"""Discover only named local inputs and refuse ambiguous matches."""

from pathlib import Path
from zipfile import BadZipFile

from src.data.beauty_etl import MONTHS
from src.data.pipeline import FASHION_FILES, archive_members

NAMES = {"csv": "sales_txn.csv", "parquet": "sales_txn.parquet", **FASHION_FILES}
CATALOG_NAMES = {"sephora_catalog.csv", "sephora_catalog_2026_11.csv", "sephora_november_2026.csv"}


def one(paths, label):
    options = sorted({path.resolve() for path in paths})
    if len(options) > 1:
        raise ValueError(f"Multiple candidates for {label}. Supply a specific input path: " +
                         ", ".join(str(path) for path in options))
    return options[0] if options else None


def identity(path, allowed):
    if not path.is_file() or path.suffix.lower() not in allowed:
        raise ValueError(f"Expected an existing {' or '.join(sorted(allowed))} input: {path}")
    return path.resolve()


def discover(roots, explicit=None, *, csv_only=False):
    explicit = explicit or {}
    if csv_only and explicit.get("parquet"):
        raise ValueError("CSV-only mode cannot be combined with an explicit Parquet input.")
    root_files = set()
    for root in roots:
        if root.is_dir():
            root_files.update(path for path in root.rglob("*") if path.is_file())
    found = {}
    for key, name in NAMES.items():
        if csv_only and key == "parquet":
            found[key] = None
        elif explicit.get(key):
            found[key] = identity(explicit[key], {Path(name).suffix})
        else:
            found[key] = one((path for path in root_files if path.name.casefold() == name.casefold()), name)
    if explicit.get("catalog"):
        found["catalog"] = identity(explicit["catalog"], {".csv", ".parquet"})
    else:
        found["catalog"] = one((path for path in root_files if path.name.casefold() in CATALOG_NAMES), "Sephora catalog")

    # An explicit archive or directory takes precedence over automatic discovery.
    beauty = explicit.get("cosmetics")
    if beauty and beauty.is_file():
        beauty_files = {identity(beauty, {".zip"})}
    elif beauty and beauty.is_dir():
        beauty_files = {path for path in beauty.rglob("*") if path.is_file()}
    elif beauty:
        raise ValueError("The explicit Cosmetics input must be an archive or directory")
    else:
        beauty_files = root_files
    monthly = {name: one((p for p in beauty_files if p.name.casefold() == name.casefold()), name) for name in MONTHS}
    archives = {}
    if not all(monthly.values()):
        for path in {file.resolve() for file in beauty_files if file.suffix.lower() == ".zip"}:
            try:
                members = archive_members(path)
            except BadZipFile:
                if beauty and beauty.is_file():
                    raise
                continue
            if set(members) == set(MONTHS):
                archives[path] = members
    archive = one(archives.keys(), "complete Cosmetics archive")
    if beauty and not archive and not all(monthly.values()):
        raise ValueError("Explicit Cosmetics source must contain all five expected monthly files")
    if archive:
        found["beauty"] = [(name, archive, archives[archive][name].filename, archives[archive][name].file_size)
                           for name in MONTHS]
    else:
        found["beauty"] = [(name, path, None, path.stat().st_size) for name, path in monthly.items() if path]
    return found
