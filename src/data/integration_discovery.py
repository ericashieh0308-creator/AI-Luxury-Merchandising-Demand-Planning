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


def discover(roots, explicit=None, *, csv_only=False, mode="all"):
    explicit = explicit or {}
    if csv_only and explicit.get("parquet"):
        raise ValueError("CSV-only mode cannot be combined with an explicit Parquet input.")
    enabled = {
        "all": {"csv", "parquet", "sales", "inventory", "catalog", "beauty"},
        "core": {"csv", "parquet", "sales", "inventory"},
        "beauty": {"beauty"},
        "catalog": {"catalog"},
    }[mode]
    filenames = {name.casefold() for key, name in NAMES.items()
                 if key in enabled and not (key == "parquet" and csv_only)}
    if "catalog" in enabled:
        filenames.update(CATALOG_NAMES)
    if "beauty" in enabled:
        filenames.update(name.casefold() for name in MONTHS)
    root_files = set()
    for root in roots:
        if root.is_dir():
            root_files.update(path for path in root.rglob("*")
                              if (path.name.casefold() in filenames
                                  or ("beauty" in enabled and path.suffix.lower() == ".zip"))
                              and path.is_file())
    found, failures = {}, {}

    def resolve(key, name, suffixes):
        if explicit.get(key):
            return identity(explicit[key], suffixes)
        names = {name} if isinstance(name, str) else name
        return one((path for path in root_files if path.name.casefold() in names), key)

    for key, name in NAMES.items():
        try:
            found[key] = None if key not in enabled or (csv_only and key == "parquet") else resolve(key, name, {Path(name).suffix})
        except (ValueError, OSError) as error:
            if key in {"csv", "parquet"}:
                raise
            found[key] = None
            failures[key] = {"status": "Rejected optional input", "message": str(error)}
    try:
        found["catalog"] = resolve("catalog", CATALOG_NAMES, {".csv", ".parquet"}) if "catalog" in enabled else None
    except (ValueError, OSError) as error:
        found["catalog"] = None
        failures["catalog"] = {"status": "Rejected optional input", "message": str(error)}
    try:
        found["beauty"] = discover_beauty(root_files, explicit.get("cosmetics")) if "beauty" in enabled else []
    except (ValueError, OSError, BadZipFile) as error:
        found["beauty"] = []
        failures["beauty"] = {"status": "Rejected optional input", "message": str(error)}
    if failures:
        found["discovery_failures"] = failures
    return found


def discover_beauty(root_files, beauty):
    # An explicit archive or directory takes precedence over automatic discovery.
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
        return [(name, archive, archives[archive][name].filename, archives[archive][name].file_size)
                for name in MONTHS]
    return [(name, path, None, path.stat().st_size) for name, path in monthly.items() if path]
