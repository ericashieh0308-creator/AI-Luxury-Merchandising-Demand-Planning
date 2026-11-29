"""Offline validation with pinned, unmodified Microsoft schema resources."""

from functools import lru_cache
import gzip
import json
from pathlib import Path

from jsonschema import Draft7Validator, validators
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT7

from src.data.config import ROOT

PREFIX = "https://developer.microsoft.com/json-schemas/"
PBIP = PREFIX + "fabric/pbip/pbipProperties/1.0.0/schema.json"
PBIR = PREFIX + "fabric/item/report/definitionProperties/2.0.0/schema.json"
EDITOR = PREFIX + "fabric/item/semanticModel/editorSettings/1.0.0/schema.json"
PBISM = PREFIX + "fabric/item/semanticModel/definitionProperties/1.0.0/schema.json"
SCHEMA = PREFIX + "fabric/item/report/definition"
VERSION = f"{SCHEMA}/versionMetadata/1.0.0/schema.json"
REPORT = f"{SCHEMA}/report/1.2.0/schema.json"
PAGES = f"{SCHEMA}/pagesMetadata/1.0.0/schema.json"
PAGE = f"{SCHEMA}/page/1.3.0/schema.json"
VISUAL = f"{SCHEMA}/visualContainer/1.7.0/schema.json"
THEME = "reportThemeSchema-2.142.json"
SCHEMA_DIR = ROOT / "third_party/microsoft_powerbi"


@lru_cache(maxsize=1)
def catalog():
    schemas = {}
    for path in sorted(SCHEMA_DIR.rglob("*.json")):
        value = json.loads(path.read_text(encoding="utf-8-sig"))
        schemas[value["$id"]] = value
        schemas[PREFIX + path.relative_to(SCHEMA_DIR).as_posix()] = value
    with gzip.open(SCHEMA_DIR / f"{THEME}.gz", "rt", encoding="utf-8-sig") as stream:
        schemas[THEME] = json.load(stream)
    registry = Registry().with_resources(
        (uri, Resource.from_contents(data, default_specification=DRAFT7))
        for uri, data in schemas.items()
    )
    return schemas, registry


@lru_cache
def validator(schema):
    schemas, registry = catalog()
    cls = validators.validator_for(schemas[schema], default=Draft7Validator)
    return cls(schemas[schema], registry=registry)


def validate_file(path: Path, schema: str):
    if not path.is_file():
        raise ValueError(f"Missing required file: {path.name}")
    try:
        document = json.loads(path.read_text(encoding="utf-8-sig"))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(f"Invalid JSON in {path.name}: {error}") from error
    error = next(validator(schema).iter_errors(document), None)
    if error is not None:
        position = ".".join(map(str, error.absolute_path)) or "root"
        raise ValueError(f"Microsoft schema rejected {path.name} at {position}: {error.message}")
    return document
