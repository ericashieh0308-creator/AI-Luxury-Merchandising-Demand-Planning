"""Stream configurable daily retail observations without imputing sales."""

from collections import Counter
from contextlib import contextmanager
import csv
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
import json
import re

from src.data.config import ROOT, load_config
from src.data.master import MasterCache
from src.data.retail import MONEY_SCALE, number, parse_date
from src.data.progress import RecordProgress

REQUIRED = {"day", "sku", "store", "units"}
OPTIONAL_NUMBERS = {"revenue", "cogs", "discount", "discount_rate", "inventory"}
RETURN_POLICIES = {"unverified", "signed_net", "nonnegative"}


PRODUCTION_COLUMNS = dict(zip(
    """day store sku division category subcategory segment return_indicator units revenue cogs
    discount discount_rate inventory anomaly stock_unit_cost stock_unit_price latest_inventory stock_status
    sales_type last_replenishment last_sale days_since_receipt days_since_sale discontinued""".split(),
    """TXN_DT STORE PRODUCT_NO PRODUCT_DIVISION PRODUCT_CATEGORY PRODUCT_SUBCATEGORY PRODUCT_SEGMENT
    IS_RETURN QTY_SOLD SALES_AMT COGS DSC_AMT DISCOUNT_PCT QTY_ON_HAND IS_AUDIT_ANOMALY
    STOCK_UNIT_COST_PRICE STOCK_UNIT_SELLING_PRICE LATEST_OH_QTY STOCK_STATUS SALES_TYPE
    LAST_RCPT_DT LAST_SOLD_DT DAYS_SINCE_RECEIPT DAYS_SINCE_SALE IS_PHASING_OUT""".split(), strict=True,
))
NULLS = {"", "null", "none", "na", "n/a", "nan", r"\n"}
FLAGS = {"true": 1, "yes": 1, "1": 1, "1.0": 1, "y": 1, "t": 1,
         "false": 0, "no": 0, "0": 0, "0.0": 0, "n": 0, "f": 0}


RETURN_LABELS = {"return": 1, "returned": 1, "not return": 0, "not returned": 0, "non-return": 0, "non return": 0,
                 "no return": 0, "not a return": 0}


def return_indicator(value):
    token = value.strip().casefold()
    if "." in token and re.fullmatch(r"[01]\.0+", token):
        return int(token[0])
    return FLAGS.get(token, RETURN_LABELS.get(token))


def retail_input_profile(path, mapping, progress):
    """Count exact return tokens in a single streaming pass before transformation."""
    counts = Counter()
    field = mapping.get("return_indicator")
    total = 0
    malformed = 0
    meter = RecordProgress("Return indicator profile", None, progress)
    if path.suffix.lower() == ".csv":
        with path.open(encoding=csv_encoding(path), newline="") as handle:
            reader = csv.reader(handle, strict=True)
            headers = next(reader, [])
            index = headers.index(field) if field else None
            for row in reader:
                if not row:
                    continue
                total += 1
                meter.update(total)
                if len(row) != len(headers):
                    malformed += 1
                elif index is not None:
                    counts[row[index]] += 1
    else:
        with records(path) as (headers, rows):
            for row in rows:
                total += 1
                meter.update(total)
                if field:
                    counts[source_value(row[field])] += 1
    values = []
    for raw, count in sorted(counts.items()):
        parsed = return_indicator(raw)
        status = "Missing" if raw.strip().casefold() in NULLS else "Recognized" if parsed is not None else "Unknown"
        values.append({"source_value": raw, "records": count, "status": status, "boolean": bool(parsed) if parsed is not None else None})
    unknown = sum(entry["records"] for entry in values if entry["status"] == "Unknown")
    meter.update(total, final=True)
    progress(f"Extended Retail profile: {total:,} records, {len(values):,} distinct return values, {unknown:,} unknown indicators")
    return {"source_field": field, "source_records": total, "malformed_records": malformed,
            "unknown_records": unknown, "values": values}


def resolved_columns(headers, configured):
    """Resolve the known retail profile and overlay intentional column overrides."""
    if not isinstance(configured, dict) or any(not isinstance(name, str) or not name.strip()
                                                for name in configured.values()):
        raise ValueError("retail.columns must map canonical fields to nonempty source header names.")
    names = {name.strip().casefold(): name for name in headers}
    if len(names) != len(headers):
        raise ValueError("Duplicate source column names after trimming and case normalization.")
    defaults = load_config(ROOT / "config/integration.toml")["retail"]["columns"]
    overrides = {key: value for key, value in configured.items() if defaults.get(key) != value}
    production_candidates = PRODUCTION_COLUMNS | overrides
    production = (
        any(PRODUCTION_COLUMNS[key].casefold() in names for key in ("day", "sku", "units"))
        and all(production_candidates[key].strip().casefold() in names for key in REQUIRED)
    )
    base = PRODUCTION_COLUMNS if production else defaults
    candidates = base | overrides
    mapping = header_mapping(
        headers, {key: names.get(name.strip().casefold(), name) for key, name in candidates.items()}, REQUIRED,
    )
    return mapping, "extended_retail_v1" if production else "canonical_or_configured"


def mapped_values(original, mapping):
    values = {key: original[field].strip() for key, field in mapping.items()}
    return {key: "" if key not in {"sku", "store"} and value.casefold() in NULLS else value
            for key, value in values.items()}


def retail_number(value, scale=1):
    # Thousands separators are accepted only with an unambiguous decimal point.
    if "," in value and re.fullmatch(r"[+-]?[0-9]{1,3}(?:,[0-9]{3})+\.[0-9]+", value):
        value = value.replace(",", "")
    if ("e" in value or "E" in value) and len(value) <= 30 and re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)[Ee][+-]?[0-9]{1,2}", value):
        decimal = Decimal(value)
        if decimal.adjusted() > 12 or (decimal and decimal.adjusted() < -4):
            raise ValueError("invalid_number")
        value = format(decimal, "f")
    return number(value, scale)


def source_value(value):
    if value is None:
        return ""
    if isinstance(value, datetime) and value.hour == value.minute == value.second == value.microsecond == 0:
        return value.date().isoformat()
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, (float, Decimal)):
        return format(Decimal(str(value)), "f")
    return str(value)


def csv_encoding(path):
    with path.open("rb") as stream:
        prefix = stream.read(4)
    if prefix.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        return "utf-32"
    if prefix.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "utf-16"
    return "utf-8-sig"


@contextmanager
def records(path):
    if path.suffix.lower() == ".parquet":
        try:
            from pyarrow.parquet import ParquetFile
        except ImportError as error:
            raise ValueError("Parquet requires the optional requirements-parquet.txt dependencies") from error
        with ParquetFile(path) as reader:
            headers = reader.schema_arrow.names
            rows = (row for batch in reader.iter_batches(batch_size=8192) for row in batch.to_pylist())
            yield headers, rows
    else:
        with path.open(encoding=csv_encoding(path), newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            yield reader.fieldnames or [], reader


def header_mapping(headers, configured, required):
    if len(headers) != len(set(headers)) or len(configured) != len(set(configured.values())):
        raise ValueError("Duplicate source or configured column names")
    mapping = {key: name for key, name in configured.items() if name in headers}
    missing = required - mapping.keys()
    if missing:
        raise ValueError(f"Missing mapped fields {', '.join(sorted(missing))}. Available headers: {', '.join(headers)}")
    return mapping


def select(csv_path, parquet_path, preference):
    if preference == "parquet" and parquet_path:
        return parquet_path, csv_path
    if csv_path:
        return csv_path, parquet_path
    if parquet_path:
        return parquet_path, None
    raise ValueError("Extended retail input is missing. Supply sales_txn.csv or sales_txn.parquet.")


def comparison_difference(db, first, second):
    """Return a strict comparison failure reason, or None for equivalent files."""
    db.execute("CREATE TEMP TABLE compare (signature TEXT PRIMARY KEY, balance INTEGER)")
    counts = {}
    try:
        for path, increment in ((first, 1), (second, -1)):
            with records(path) as (headers, rows):
                if len(set(headers)) != len(headers):
                    return f"Duplicate column names in {path.name}."
                if increment == 1:
                    expected = set(headers)
                elif set(headers) != expected:
                    return (f"Column names differ. {first.name} only: {sorted(expected - set(headers))}. "
                            f"{second.name} only: {sorted(set(headers) - expected)}.")
                counts[path] = 0
                for line, row in enumerate(rows, start=2):
                    if None in row or set(row) != expected:
                        return f"Malformed record structure in {path.name} at record {line}."
                    counts[path] += 1
                    fields = {key: source_value(value) for key, value in row.items()}
                    fingerprint = sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()
                    db.execute("""INSERT INTO compare VALUES (?, ?)
                        ON CONFLICT(signature) DO UPDATE SET balance=balance+excluded.balance""", (fingerprint, increment))
        if counts[first] != counts[second]:
            return f"Row counts differ: {first.name} has {counts[first]:,}, {second.name} has {counts[second]:,}."
        if db.execute("SELECT 1 FROM compare WHERE balance <> 0 LIMIT 1").fetchone():
            return ("Column names and row counts match, but normalized row values differ. "
                    "Check null representation, date formatting, numeric precision, and substantive values.")
        return None
    finally:
        db.execute("DROP TABLE compare")


def day_value(value, formats):
    if not formats:
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            try:
                if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}[ T].+", value):
                    return datetime.fromisoformat(value).date().isoformat()
            except ValueError:
                pass
            return parse_date(value, ["%Y/%m/%d", "%m/%d/%Y", "%d/%m/%Y"]).isoformat()
    return parse_date(value, formats).isoformat()


def classify(units, active, stock, config):
    if units is None:
        return "missing_units"
    if active == 0:
        return "out_of_assortment" if units == 0 else "assortment_conflict"
    if units < 0:
        return "return_or_negative" if config["return_policy"] == "signed_net" else "negative_unverified"
    if units == 0:
        if config["historical_inventory_verified"] and stock == 0:
            return "potential_stockout_zero"
        return "observed_zero"
    return "positive_sales"


def ingest(db, path, config, schema=None, *, expected_records=None, progress=None):
    if config["return_policy"] not in RETURN_POLICIES:
        raise ValueError("Unsupported return_policy")
    if not re.fullmatch(r"[A-Z]{3}|UNKNOWN", config["currency"]):
        raise ValueError("Configure an ISO currency code or UNKNOWN")
    counts, missing, totals, inventory_counts = Counter(), Counter(), Counter(), Counter()
    meter = RecordProgress("Extended Retail load", expected_records, progress)
    batch = []
    master = MasterCache(db)
    insert = "INSERT INTO extended_observation VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)"
    with records(path) as (headers, rows):
        mapping, profile = schema or resolved_columns(headers, config["columns"])
        unknown_discount = profile == "extended_retail_v1" and "discount_rate_is_percent" not in config
        for line, source in enumerate(rows, start=2):
            counts["source_records"] += 1
            meter.update(counts["source_records"])

            def issue(code, severity="HIGH"):
                db.execute("INSERT INTO extended_issue VALUES (?,?,?)", (line, code, severity))

            original = {key: source_value(value) for key, value in source.items() if key is not None}
            raw = json.dumps(original, ensure_ascii=False)
            if None in source or (path.suffix.lower() == ".csv" and any(value is None for value in source.values())):
                issue("malformed_csv_record")
                db.execute("INSERT INTO extended_rejected VALUES (?,?)", (line, raw))
                continue
            row = mapped_values(original, mapping)
            missing.update(key for key in mapping if not row[key])
            try:
                day = day_value(row["day"], config.get("date_formats"))
                if not row["sku"] or not row["store"]:
                    raise ValueError("missing business key")
            except ValueError:
                issue("invalid_date_or_business_key")
                db.execute("INSERT INTO extended_rejected VALUES (?,?)", (line, raw))
                continue
            parsed = {}
            for key in ("units", *sorted(OPTIONAL_NUMBERS)):
                value = row.get(key)
                if key == "discount_rate" and unknown_discount:
                    parsed[key] = None
                    continue
                try:
                    rate_scale = 100 if config.get("discount_rate_is_percent") else MONEY_SCALE
                    scale = rate_scale if key == "discount_rate" else MONEY_SCALE
                    parsed[key] = retail_number(value, 1 if key in {"units", "inventory"} else scale) if value else None
                except ValueError:
                    parsed[key] = None
                    issue(f"invalid_{key}")
            active = FLAGS.get(row.get("active", "").casefold())
            for key in ("active", "return_indicator", "anomaly", "discontinued"):
                if row.get(key) and (return_indicator(row[key]) is None if key == "return_indicator" else row[key].casefold() not in FLAGS):
                    issue(f"invalid_{key}_indicator")
            if parsed["inventory"] is None:
                inventory_counts["inventory_unknown"] += 1
            elif parsed["inventory"] == 0:
                inventory_counts["reported_zero_inventory"] += 1
            if parsed["inventory"] is None:
                inventory_counts["inventory_unknown"] += 1
            elif parsed["inventory"] == 0:
                inventory_counts["reported_zero_inventory"] += 1
            if parsed["inventory"] is not None and parsed["inventory"] < 0:
                issue("negative_inventory")
                inventory_counts["negative_inventory"] += 1
            if parsed["discount_rate"] is not None and not 0 <= parsed["discount_rate"] <= MONEY_SCALE:
                issue("discount_rate_out_of_range")
            if parsed["discount"] is not None and parsed["discount"] < 0:
                issue("negative_discount")
            if parsed["revenue"] is not None and parsed["cogs"] is not None:
                if parsed["revenue"] >= 0 and parsed["cogs"] > parsed["revenue"]:
                    issue("cogs_exceeds_revenue", "MEDIUM")
            units = parsed["units"]
            currency_mismatch = row.get("currency") and row["currency"] != config["currency"]
            unit_mismatch = row.get("unit") and row["unit"] != config["unit"]
            if currency_mismatch:
                issue("currency_unverified_or_mixed")
            if unit_mismatch:
                issue("unit_unverified_or_mixed")
            state = classify(units, active, parsed["inventory"], config)
            if state == "missing_units" and row.get("units"):
                state = "invalid_units"
            if return_indicator(row.get("return_indicator", "")) == 1:
                state = "return_or_negative" if config["return_policy"] == "signed_net" else "return_policy_unverified"
            if row.get("return_indicator") and return_indicator(row["return_indicator"]) is None:
                state = "invalid_return_indicator"
            if unit_mismatch:
                state = "unit_conflict"
            if state in {"negative_unverified", "assortment_conflict"}:
                issue(state)
            if FLAGS.get(row.get("anomaly", "").casefold()) == 1:
                issue("source_inventory_anomaly", "MEDIUM")
            for key in ("last_sale", "last_replenishment"):
                if row.get(key):
                    try:
                        if day_value(row[key], config.get("date_formats")) > day:
                            issue(f"future_{key}", "MEDIUM")
                    except ValueError:
                        issue(f"invalid_{key}", "MEDIUM")
            master.member("extended_product", row["sku"], {
                key: row.get(key) or None for key in ("category", "division", "description")
            }, issue)
            master.member("extended_store", row["store"], {"name": row.get("store_name") or None}, issue)
            batch.append((
                line, day, row["sku"], row["store"], units, parsed["revenue"], parsed["cogs"],
                parsed["discount"], parsed["discount_rate"], parsed["inventory"], active, state, raw,
            ))
            if len(batch) >= 4096:
                db.executemany(insert, batch)
                batch.clear()
            counts[state] += 1
            for key in ("units", "revenue", "cogs"):
                if parsed[key] is not None:
                    totals[key] += parsed[key]
    db.executemany(insert, batch)
    meter.update(counts["source_records"], final=True)
    db.execute("""INSERT INTO extended_issue
        SELECT source_record,'duplicate_business_key','HIGH' FROM extended_observation o
        JOIN (SELECT sku,store,day FROM extended_observation GROUP BY 1,2,3 HAVING COUNT(*) > 1) d
        USING (sku,store,day)""")
    loaded, first, last, skus, stores, units, revenue, cogs = db.execute("""
        SELECT COUNT(*),MIN(day),MAX(day),COUNT(DISTINCT sku),COUNT(DISTINCT store),
        COALESCE(SUM(units),0),COALESCE(SUM(revenue),0),COALESCE(SUM(cogs),0)
        FROM extended_observation""").fetchone()
    rejected, = db.execute("SELECT COUNT(*) FROM extended_rejected").fetchone()
    pairs, = db.execute("SELECT COUNT(*) FROM (SELECT DISTINCT sku,store FROM extended_observation)").fetchone()
    balanced = loaded + rejected == counts["source_records"] and [units, revenue, cogs] == [
        totals[key] for key in ("units", "revenue", "cogs")
    ]
    return {
        "source_headers": headers, "schema_profile": profile, "discount_rate_convention_unverified": unknown_discount, "mapping": mapping, "record_states": {key: value for key, value in counts.items() if key != "source_records"},
        "missing_values": dict(missing), "unavailable_fields": sorted(config["columns"].keys() - mapping.keys()),
        "source_records": counts["source_records"], "inventory_profile": dict(inventory_counts),
        "loaded": loaded, "rejected": rejected, "first": first, "last": last,
        "skus": skus, "stores": stores, "sku_store_pairs": pairs,
        "calendar_span_days": (date.fromisoformat(last) - date.fromisoformat(first)).days + 1 if last else 0,
        "observed_zero_rows": counts["observed_zero"] + counts["potential_stockout_zero"],
        "observed_zero_frequency": (counts["observed_zero"] + counts["potential_stockout_zero"]) / loaded if loaded else None,
    }, {"balanced": balanced, "scaled_source_totals": dict(totals),
        "database_totals": {"units": units, "revenue": revenue, "cogs": cogs},
        "scope": "loaded numeric values, including duplicate candidates and excluding rejected records"}
