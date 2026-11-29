"""Fashion CSV contracts and normalization. All money uses exact 10^-4 units."""

import csv
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
import re

SALES = dict(zip(
    "day sales_type is_return return_reason supplier sku description division category subcategory segment store channel quantity sales cogs transaction_count".split(),
    ["Transaction Date", "Sales Type", "Is Return", "Reason of Return", "Supplier", "Product No",
     "Product Description", "Product Division", "Product Category", "Product Subcategory",
     "Product Segment", "Store", "Sales Channel", "Qty Sold", "Sales Amount", "Cogs",
     "Number of Transactions"], strict=True,
))
INVENTORY = dict(zip(
    "start end status supplier sku description division category subcategory segment store store_type channel quantity selling_value cost unit_price unit_cost".split(),
    ["Start Date", "End Date", "Stock Status", "Supplier", "Product No", "Product Description",
     "Product Division", "Product Category", "Product Subcategory", "Product Segment", "Store",
     "Store Type", "Sales Channel", "Qty on hand", "Stocks Selling Amount", "Cost of Stocks",
     "Stock Unit Selling Price", "Stock Unit Cost Price"], strict=True,
))
MONEY_SCALE = 10_000
NUMERIC = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)")


def number(value: str, scale: int = 1) -> int:
    if not NUMERIC.fullmatch(value) or len(value) > 30:
        raise ValueError("invalid_number")
    try:
        result = Decimal(value) * scale
    except InvalidOperation as error:
        raise ValueError("invalid_number") from error
    # Bound values conservatively before SQLite integer summation.
    if result != result.to_integral_value() or abs(result) > 10**12:
        raise ValueError("invalid_number")
    return int(result)


def quantity(value: str) -> int:
    try:
        return number(value)
    except ValueError as error:
        raise ValueError("invalid_quantity") from error


def parse_date(value: str, formats: list[str]) -> date:
    candidates = set()
    for fmt in formats:
        try:
            candidates.add(datetime.strptime(value, fmt).date())
        except ValueError:
            continue
    if len(candidates) != 1:
        raise ValueError("invalid_or_ambiguous_date")
    return candidates.pop()


def mapped_rows(handle, expected: dict, overrides: dict):
    mapping = expected | overrides
    if mapping.keys() != expected.keys() or len(set(mapping.values())) != len(mapping):
        raise ValueError("Invalid or ambiguous configured header mapping")
    reader = csv.DictReader(handle)
    headers = reader.fieldnames or []
    missing = set(mapping.values()) - set(headers)
    if missing or len(headers) != len(set(headers)):
        raise ValueError(f"CSV schema invalid. Missing headers: {', '.join(sorted(missing))}")
    for line, source in enumerate(reader, start=2):
        if None in source or any(source[header] is None for header in mapping.values()):
            yield line, None
            continue
        yield line, {field: source[header] for field, header in mapping.items()}


def signature(original: dict) -> str:
    return sha256(json.dumps(original, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def normalize_sales(row: dict, config: dict) -> dict:
    is_return = row["is_return"].casefold()
    flags = {value.casefold(): flag for values, flag in (
        (config["true_return"], 1), (config["false_return"], 0)
    ) for value in values}
    if is_return not in flags:
        raise ValueError("invalid_return_flag")
    result = {
        "day": parse_date(row["day"], config["date_formats"]).isoformat(),
        "is_return": flags[is_return],
        "raw_quantity": quantity(row["quantity"]),
        "raw_sales": number(row["sales"], MONEY_SCALE),
        "raw_cogs": number(row["cogs"], MONEY_SCALE),
        "transaction_count": number(row["transaction_count"]),
        "quantity": None, "sales": None, "cogs": None,
    }
    if result["transaction_count"] < 0:
        raise ValueError("negative_transaction_count")
    policy = config["return_sign"]
    if policy != "unverified":
        factor = -1 if result["is_return"] else 1
        input_sign = factor if policy == "signed" else 1
        values = {name: result[f"raw_{name}"] for name in ("quantity", "sales", "cogs")}
        if any(value * input_sign < 0 for value in values.values()):
            result["sign_conflict"] = True
        else:
            result.update({name: value * input_sign * factor for name, value in values.items()})
    return result


def normalize_inventory(row: dict, config: dict) -> dict:
    first = parse_date(row["start"], config["date_formats"])
    source_end = date.max if row["end"] == "9999-12-31" else parse_date(row["end"], config["date_formats"])
    cutoff = config["analysis_cutoff"]
    if source_end < first or (source_end == first and config["interval_end"] == "exclusive"):
        raise ValueError("invalid_interval")
    end = None
    if config["interval_end"] != "unverified" and first <= cutoff:
        cap = cutoff + timedelta(days=1)
        end = cap if source_end == date.max else min(
            cap, source_end + timedelta(days=config["interval_end"] == "inclusive")
        )
    return {
        "start_day": first.isoformat(), "source_end": source_end.isoformat(),
        "end_exclusive": end.isoformat() if end else None,
        "quantity": quantity(row["quantity"]),
        **{key: number(row[key], MONEY_SCALE) for key in ("selling_value", "cost", "unit_price", "unit_cost")},
    }
