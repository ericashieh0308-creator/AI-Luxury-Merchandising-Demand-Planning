"""Quantify return and panel evidence without asserting undocumented semantics."""

from collections import Counter, defaultdict
from datetime import date, timedelta
from itertools import groupby
import json
import re

from src.data.extended_retail import NULLS, retail_number, return_indicator
from src.data.retail import MONEY_SCALE
from src.forecasting.readiness import series_readiness

FIELDS = ("units", "revenue", "cogs", "discount", "discount_rate", "inventory")
GROUP_SQL = {
    "sku_store": ("sku", "store"), "sku": ("sku", "''"), "category": ("category", "''"),
    "store": ("store", "''"), "total": ("'All retail'", "''"),
}


def token(value):
    text = str(value).strip().casefold() if value is not None else ""
    if text == "-1" or re.fullmatch(r"-1\.0+", text):
        return "-1"
    parsed = return_indicator(text)
    return str(parsed) if parsed is not None else "Missing" if text in NULLS else "Unknown"


def sign(value):
    return "Missing" if value is None else "Zero" if value == 0 else "Positive" if value > 0 else "Negative"


def sign_rate(raw):
    if raw is None or str(raw).strip().casefold() in NULLS:
        return "Missing"
    try:
        # Sign only. Neither percent nor fraction conversion is assumed.
        return sign(retail_number(str(raw).strip().removesuffix("%").strip(), MONEY_SCALE))
    except ValueError:
        return "Invalid"


def recorded_sign(value, raw):
    if value is not None:
        return sign(value)
    return "Missing" if raw is None or str(raw).strip().casefold() in NULLS else "Invalid"


def stage_return_evidence(db, mapping, synthetic):
    cross, states, raw_tokens, observations = Counter(), defaultdict(Counter), Counter(), Counter()
    db.execute("""CREATE TEMP TABLE evidence_day (
        sku TEXT,store TEXT,category TEXT,day TEXT,units INTEGER,indicator TEXT,
        quantity_sign TEXT,inventory INTEGER,legacy_state TEXT,discontinued TEXT,
        usable_contribution INTEGER, explicitly_active INTEGER
    )""")
    rows = db.execute("""
        SELECT o.sku,o.store,p.category,o.day,o.units,o.revenue,o.cogs,o.discount,o.inventory,o.active,o.state,o.raw_fields FROM extended_observation o JOIN extended_product p USING(sku)
    """)
    prepared = []
    for sku, store, category, day, units, revenue, cogs, discount, stock, active, legacy, raw in rows:
        raw = json.loads(raw)
        indicator, rate, sales_type, discontinued = [
            raw.get(mapping.get(key)) for key in ("return_indicator", "discount_rate", "sales_type", "discontinued")
        ]
        state = token(indicator)
        state_label = "" if indicator is None else str(indicator)
        raw_tokens[state_label] += 1
        groups = [recorded_sign(value, raw.get(mapping.get(field))) for value, field in zip(
            (units, revenue, cogs, discount, stock), ("units", "revenue", "cogs", "discount", "inventory"), strict=True
        )]
        groups.insert(4, sign_rate(rate))
        for name, group in zip(FIELDS, groups, strict=True):
            cross[state_label, name, group] += 1
        cross[state_label, "sales_type", str(sales_type or "Missing")] += 1
        states[state]["records"] += 1
        explicit_zero = groups[0] == "Zero" and "Zero" in groups[1:3] and all(
            group in {"Zero", "Missing"} for group in groups[1:5]
        )
        regular = units is not None and units >= 0 and revenue is not None and revenue >= 0 and (
            units == 0) == (revenue == 0) and groups[2] in {"Zero", "Positive", "Missing"} and (
            units > 0 or groups[2] != "Positive"
        )
        return_like = units not in (None, 0) and revenue is not None and (
            (units < 0 and revenue < 0 and (cogs is None or cogs <= 0))
            or str(sales_type or "").strip().casefold() in {"return", "returns", "returned"}
        )
        matches = {"-1": explicit_zero, "0": regular, "1": return_like}.get(state)
        if matches is not None:
            states[state]["supporting" if matches else "contradictory_or_incomplete"] += 1
            cross[state_label, "hypothesis", "Supporting" if matches else "Contradictory or incomplete"] += 1
        candidate = (
            units if indicator is None and synthetic and legacy in {"positive_sales", "observed_zero"}
            else 0 if state == "-1" and explicit_zero
            else units if state == "0" and regular else None
        )
        if active == 0 or legacy == "unit_conflict":
            candidate = None
        prepared.append((sku, store, category, day, units, state, groups[0], stock, legacy,
                         str(discontinued or ""), candidate, active))
        observations["records"] += 1
        observations["explicit_zero_rows"] += units == 0
        observations["potential_stockout_zero_rows"] += units == 0 and stock == 0
        observations["discontinuation_flag_rows"] += return_indicator(str(discontinued or "")) == 1
        if len(prepared) == 8192:
            db.executemany("INSERT INTO evidence_day VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", prepared)
            prepared.clear()
    db.executemany("INSERT INTO evidence_day VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", prepared)
    for state in ("-1", "0"):
        evidence = states[state]
        if not evidence["supporting"] or evidence["contradictory_or_incomplete"]:
            db.execute("UPDATE evidence_day SET usable_contribution=NULL WHERE indicator=?", (state,))
    evidence_rows = [{"raw_indicator": label, "field": field, "classification": classification, "records": count}
                     for (label, field, classification), count in sorted(cross.items())]
    return (evidence_rows, {key: dict(value) for key, value in states.items()}, dict(raw_tokens), dict(observations))


def complete_week(days):
    return len(days) == 7 and all(value is not None for _, value in days)


def coverage(db, source, settings, production_verified):
    """Build independently checked weekly panels on a fixed observed-member roster."""
    db.execute("""CREATE TEMP TABLE evidence_pair AS
        SELECT sku,store,category,day,COUNT(*) n,MIN(usable_contribution) units,
               SUM(quantity_sign='Zero') zeros, SUM(quantity_sign='Zero' AND inventory=0) AS stockout_zero,
               SUM(legacy_state='out_of_assortment') inactive,
               SUM(CASE WHEN lower(trim(discontinued)) IN ('1','1.0','true','yes','y','t') THEN 1 ELSE 0 END) discontinued,
               SUM(explicitly_active=1) explicit_active
        FROM evidence_day GROUP BY sku,store,day""")
    db.execute("CREATE TEMP TABLE evidence_roster AS SELECT DISTINCT sku,store,category FROM evidence_pair")
    duplicates = db.execute("SELECT COUNT(*),COALESCE(SUM(n-1),0) FROM evidence_pair WHERE n>1").fetchone()
    hierarchy_conflict = db.execute("""SELECT 1 FROM extended_issue
        WHERE code='master_conflict_extended_product_category' LIMIT 1""").fetchone() is not None
    cutoff = date.fromisoformat(source["last"])
    temporal, assortment, readiness, panels = [], [], [], {}
    for level, (first, second) in GROUP_SQL.items():
        cursor = db.execute(f"""
            WITH roster AS (
                SELECT {first} k1,{second} k2,COUNT(*) expected FROM evidence_roster GROUP BY 1,2
            ), days AS (
                SELECT {first} k1,{second} k2,day,COUNT(*) pairs,
                       SUM(n=1 AND units IS NOT NULL) usable,SUM(units) units,
                       SUM(n-1) duplicate_rows,SUM(zeros) zeros,SUM(stockout_zero) stockout_zero,SUM(inactive) inactive,
                       SUM(discontinued) discontinued, SUM(explicit_active) explicit_active
                FROM evidence_pair GROUP BY 1,2,day
            )
            SELECT d.k1,d.k2,d.day,r.expected,d.pairs,d.usable,d.units,d.duplicate_rows,d.zeros,d.stockout_zero,d.inactive,
                   d.discontinued,d.explicit_active
            FROM days d JOIN roster r ON d.k1 IS r.k1 AND d.k2=r.k2 ORDER BY d.k1,d.k2,d.day
        """)
        for (key1, key2), stream in groupby(cursor, key=lambda row: row[:2]):
            identity = (level, key1 or "", key2)
            label = dict(zip(("level", "series_key", "store_key"), identity, strict=True))
            days, sums = [], Counter()
            for _, _, day, expected, pairs, usable, units, dup, zeros, stockout, inactive, discontinued, active in stream:
                days.append((date.fromisoformat(day), units if usable == expected and pairs == expected and not dup else None))
                sums.update(observed_members=pairs, expected_members=expected, missing_member_days=expected-pairs,
                            duplicate_rows=dup, explicit_zero_records=zeros, stockout_candidate_records=stockout or 0,
                            explicit_inactive_records=inactive, discontinued_flag_records=discontinued or 0,
                            explicit_active_records=active or 0)
            weeks = []
            for start, rows in groupby(days, key=lambda item: item[0] - timedelta(days=item[0].weekday())):
                week = list(rows)
                if complete_week(week):
                    weeks.append((start.isoformat(), sum(value for _, value in week)))
            chronological = series_readiness([day for day, _ in weeks], settings, cutoff)
            span = (days[-1][0]-days[0][0]).days + 1
            valid_days = sum(value is not None for _, value in days)
            temporal.append(label | {
                "first": days[0][0].isoformat(), "last": days[-1][0].isoformat(), "observed_days": len(days),
                "absent_days": span-len(days), "usable_target_days": valid_days,
                "duplicate_records": sums["duplicate_rows"], "internal_gap_weeks": chronological["internal_gap_weeks"],
                "terminal_run_weeks": chronological["terminal_run_weeks"],
            })
            assortment.append(label | dict(sums) | {
                "fixed_observed_members": expected, "assortment_certified": production_verified,
                "recent_positive_sales": any(value is not None and value > 0 and (cutoff-day).days < 28 for day, value in days),
                "activity_definition": "Recorded activity only; absence is unknown",
            })
            terminal_count = chronological["terminal_run_weeks"]
            panel = weeks[-terminal_count:] if terminal_count else []
            values = [value for _, value in panel]
            panels[identity] = panel
            first_order_ok = bool(values and any(value > 0 for value in values)) and not (
                level == "category" and (not key1 or hierarchy_conflict)
            ) and not sums["duplicate_rows"] and not source["rejected"]
            for horizon, result in chronological["horizons"].items():
                # The earliest development block needs positive training evidence.
                first_train = values[:settings["min_training_weeks"]]
                exploratory = (first_order_ok and result["eligible"] and any(value > 0 for value in first_train)
                               and any(value > 0 for value in values[:-int(horizon)]))
                production = exploratory and production_verified
                reasons = []
                if not production_verified:
                    reasons.append("Production source semantics unverified")
                if not result["eligible"]:
                    reasons.append("Insufficient contiguous rolling windows")
                if source["rejected"]:
                    reasons.append("Snapshot contains rejected source records")
                if sums["duplicate_rows"]:
                    reasons.append("Duplicate SKU-store observation keys affect this series")
                if level == "category" and (not key1 or hierarchy_conflict):
                    reasons.append("Category key missing or hierarchy conflicts detected")
                if not any(value > 0 for value in first_train):
                    reasons.append("No usable positive observations in minimum training window")
                elif not any(value > 0 for value in values[:-int(horizon)]):
                    reasons.append("No usable positive observations before holdout")
                readiness.append(label | {
                    "horizon_weeks": int(horizon), "development_origins": result["development_origins"],
                    "terminal_run_weeks": terminal_count, "exploratory_eligible": exploratory,
                    "production_eligible": production,
                    "annual_seasonality_eligible": exploratory and terminal_count >= settings["annual_training_weeks"] + 2*int(horizon),
                    "reasons": "; ".join(reasons),
                })
    products, stores, pairs = db.execute(
        "SELECT COUNT(DISTINCT sku),COUNT(DISTINCT store),COUNT(*) FROM evidence_roster"
    ).fetchone()
    return temporal, assortment, readiness, panels, {
        "duplicate_keys": duplicates[0], "excess_duplicate_records": duplicates[1],
        "products": products, "stores": stores, "sku_store_pairs": pairs,
    }


def audit(db, manifest, source):
    retail = manifest["config"]["retail"]
    settings = manifest["config"]["forecast"]
    synthetic = manifest["input_provenance"] == "SIMULATED"
    # Current external rights and business definitions are unverified. Fixture
    # assumptions may exercise the gate but cannot certify an observed source.
    production_verified = (synthetic and retail["grain_verified"] and retail["panel_coverage_verified"]
                           and retail["unit"] != "UNKNOWN" and retail["return_policy"] != "unverified")
    evidence, states, tokens, observations = stage_return_evidence(db, source["mapping"], synthetic)
    temporal, assortment, readiness, panels, duplicates = coverage(db, source, settings, production_verified)
    return {
        "evidence": evidence, "states": states, "raw_tokens": tokens, "observations": observations,
        "temporal": temporal, "assortment": assortment, "readiness": readiness, "panels": panels,
        "duplicates": duplicates, "production_semantics_configured": production_verified,
    }
