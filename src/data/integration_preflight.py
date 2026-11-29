"""Validate effective source contracts with bounded samples before hashing."""

from collections import Counter
from contextlib import contextmanager
import csv
from datetime import date, datetime
from itertools import islice
from zipfile import BadZipFile

from src.data.extended_retail import (
    FLAGS, NULLS, OPTIONAL_NUMBERS, csv_encoding, day_value, header_mapping, records,
    resolved_columns, retail_number, return_indicator, source_value,
)
from src.data.pipeline import open_csv, settings
from src.data.retail import INVENTORY, MONEY_SCALE, SALES, normalize_inventory, normalize_sales

SAMPLE_SIZE = 64
INPUT_ERRORS = (OSError, ValueError, TypeError, KeyError, csv.Error, BadZipFile)


@contextmanager
def beauty_records(path, member):
    with open_csv(path, member) as handle:
        reader = csv.DictReader(handle, strict=True)
        yield reader.fieldnames or [], reader


def sample(open_records, resolve, check, encoding):
    with open_records() as (headers, rows):
        if any(not name.strip() or "\x00" in name for name in headers):
            raise ValueError("Empty or unreadable header. Check the source encoding.")
        if len({name.strip().casefold() for name in headers}) != len(headers):
            raise ValueError("Duplicate source headers after trimming and case normalization.")
        mapping, profile = resolve(headers)
        warnings, nulls = Counter(), Counter()
        sampled = 0
        for raw in islice(rows, SAMPLE_SIZE):
            sampled += 1
            if None in raw or set(raw) != set(headers) or (
                encoding != "Parquet" and any(value is None for value in raw.values())
            ):
                warnings["malformed_record"] += 1
                continue
            row = {key: source_value(raw[header]).strip() for key, header in mapping.items()}
            for key, value in row.items():
                if value.casefold() in NULLS and (key not in {"sku", "store"} or not value):
                    nulls[value.casefold() or "blank"] += 1
                    row[key] = ""
            check(row, warnings, profile)
        if not sampled:
            warnings["empty_sample"] += 1
        return {
            "headers": headers, "mapping": mapping, "schema_profile": profile,
            "encoding": encoding, "sampled_records": sampled, "warnings": dict(warnings),
            "null_representations": dict(nulls),
        }


def extended(path, config):
    def check(row, warnings, profile):
        try:
            day_value(row["day"], config.get("date_formats"))
        except ValueError:
            warnings["invalid_or_missing_observation_date"] += 1
        if not row["sku"] or not row["store"]:
            warnings["missing_business_key"] += 1
        if not row["units"]:
            warnings["missing_units"] += 1
        numeric = OPTIONAL_NUMBERS | {
            "units", "stock_unit_cost", "stock_unit_price", "days_since_receipt",
            "days_since_sale", "latest_inventory", "aging",
        }
        for key in numeric & row.keys():
            value = row[key]
            if not value:
                continue
            if key == "discount_rate" and profile == "extended_retail_v1" and "discount_rate_is_percent" not in config:
                value = value.removesuffix("%").strip()
            scale = 1 if key in {"units", "inventory", "latest_inventory", "days_since_sale", "days_since_receipt"} else MONEY_SCALE
            if key == "discount_rate" and config.get("discount_rate_is_percent"):
                scale = 100
            try:
                retail_number(value, scale)
            except ValueError:
                warnings[f"invalid_numeric_format_{key}"] += 1
        for key in ("last_sale", "last_replenishment"):
            if row.get(key):
                try:
                    day_value(row[key], config.get("date_formats"))
                except ValueError:
                    warnings[f"invalid_date_format_{key}"] += 1
        for key in ("active", "return_indicator", "discontinued", "anomaly"):
            if row.get(key) and (return_indicator(row[key]) is None if key == "return_indicator" else row[key].casefold() not in FLAGS):
                warnings[f"invalid_boolean_format_{key}"] += 1

    return sample(lambda: records(path), lambda headers: resolved_columns(headers, config["columns"]),
                  check, encoding_of(path))


def encoding_of(path):
    return "Parquet" if path.suffix.lower() == ".parquet" else csv_encoding(path)


def optional(sources, config, phase2):
    """Return independently usable sources and preflight results for every optional feed."""
    usable = dict(sources, beauty=[])
    results = dict(sources.get("discovery_failures", {}))

    def inspect(label, reader, resolve, check, encoding):
        try:
            results[label] = sample(reader, resolve, check, encoding())
        except INPUT_ERRORS as error:
            results[label] = {"status": "Rejected optional input", "message": str(error)}
            return False
        return True

    for role, defaults, normalize in (
        ("sales", SALES, normalize_sales), ("inventory", INVENTORY, normalize_inventory),
    ):
        path = sources[role]
        if not path:
            continue
        try:
            fashion = settings(phase2)
            mapping = defaults | fashion[role + "_mapping"]
            if mapping.keys() != defaults.keys():
                raise ValueError("Invalid Fashion mapping keys.")
        except (ValueError, TypeError, KeyError) as error:
            results[role] = {"status": "Rejected optional input", "message": str(error)}
            usable[role] = None
            continue

        def check(row, warnings, _):
            try:
                normalize(row, fashion | {"analysis_cutoff": fashion.get("analysis_cutoff") or date(9998, 12, 31)})
            except ValueError as error:
                warnings[str(error)] += 1

        if not inspect(role, lambda: beauty_records(path, None),
                       lambda headers: (header_mapping(headers, mapping, defaults.keys()), "fashion_" + role),
                       check, lambda: "utf-8-sig"):
            usable[role] = None

    for name, path, member, size in sources["beauty"]:
        columns = {key: key for key in ("event_time", "event_type", "product_id", "price")}

        def check(row, warnings, _):
            try:
                stamp = datetime.fromisoformat(row["event_time"].replace(" UTC", "+00:00"))
                if stamp.utcoffset() is None:
                    raise ValueError("Missing time zone.")
            except ValueError:
                warnings["invalid_event_timestamp"] += 1
            if row["event_type"] not in {"view", "cart", "remove_from_cart", "purchase"}:
                warnings["invalid_event_type"] += 1
            check_price(row, warnings, None)

        if inspect(name, lambda: beauty_records(path, member),
                   lambda headers: (header_mapping(headers, columns, columns.keys()), "cosmetics"),
                   check, lambda: "utf-8-sig"):
            usable["beauty"].append((name, path, member, size))

    if path := sources["catalog"]:
        required = {"sku", "brand", "category", "country", "currency", "price"}
        if not inspect("catalog", lambda: records(path),
                       lambda headers: (header_mapping(headers, config["catalog"]["columns"], required), "catalog"),
                       check_price, lambda: encoding_of(path)):
            usable["catalog"] = None
    usable.pop("discovery_failures", None)
    return usable, results


def check_price(row, warnings, _):
    if row.get("price"):
        try:
            retail_number(row["price"], MONEY_SCALE)
        except ValueError:
            warnings["invalid_price_format"] += 1
