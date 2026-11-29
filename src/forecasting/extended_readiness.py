"""Conservative coverage and intermittent-demand diagnostics for daily panels."""

from collections import Counter
from datetime import date, timedelta
from itertools import groupby
from statistics import fmean, pvariance

from src.forecasting.readiness import series_readiness

SERIES = {
    "sku_store": ("o.sku", "o.store"), "sku": ("o.sku",), "category": ("p.category",),
    "store": ("o.store",), "total": ("'All retail'",),
}
FEATURES = {
    "day": ("Calendar date", "Deterministic calendar", "Calendar only", "Derive calendar features at origin"),
    "units": ("Realized sales quantity", "Unverified source release time", "Target only", "Historical descriptive target"),
    "revenue": ("Realized sales revenue", "Unverified source release time", "Excluded", "Reconciliation"),
    "cogs": ("Realized cost of goods sold", "Unverified source release time", "Excluded", "Reconciliation"),
    "discount": ("Realized discount amount", "Unverified source release time", "Excluded", "Historical markdown analysis"),
    "discount_rate": ("Realized discount rate", "Unverified source release time", "Excluded", "Historical markdown analysis"),
    "inventory": ("Reported historical stock", "Unverified as-of and release times", "Excluded", "Descriptive only under verified stock semantics"),
    "latest_inventory": ("Latest reported stock", "Unverified snapshot time", "Excluded", "Descriptive source value"),
    "last_replenishment": ("Last reported replenishment date", "Unverified calculation time", "Excluded", "Descriptive source value"),
    "last_sale": ("Last reported sale date", "Unverified calculation time", "Excluded", "Descriptive source value"),
    "aging": ("Reported inventory aging", "Unverified snapshot time", "Excluded", "Descriptive source value"),
    "discontinued": ("Reported discontinuation status", "Unverified effective and release times", "Excluded", "Descriptive source value"),
    "anomaly": ("Reported stock exception flag", "Unverified calculation time", "Excluded", "Quality audit"),
    "active": ("Reported assortment coverage", "Unverified effective and release times", "Excluded", "Descriptive coverage audit"),
    "category": ("Reported product hierarchy", "Unverified hierarchy version dates", "Excluded", "Descriptive aggregation"),
}


def feature_registry(mapping):
    for field, (definition, available, eligible, use) in FEATURES.items():
        yield {
            "feature": field, "source_field": mapping.get(field), "business_definition": definition,
            "observation_timestamp": "Calendar day" if field == "day" else "Reported observation day; field effective time unverified",
            "availability_timestamp": available, "forecast_origin_eligibility": eligible if field in mapping else "Unavailable",
            "leakage_risk": "Low for deterministic calendar" if field == "day" else "High until source availability is established",
            "permitted_use": use if field in mapping else "None",
        }


def characterize(values):
    observed = len(values)
    positive = [value for value in values if value > 0]
    mean = fmean(positive) if positive else None
    variance = pvariance(positive) if len(positive) >= 2 else None
    adi = observed / len(positive) if positive else None
    cv2 = variance / mean**2 if variance is not None else None
    pattern = "Insufficient positive observations"
    if cv2 is not None:
        patterns = { (False, False): "Smooth", (True, False): "Intermittent",
                     (False, True): "Erratic", (True, True): "Lumpy" }
        pattern = patterns[adi >= 1.32, cv2 >= 0.49]
    return {
        "characterized_days": observed, "positive_days": len(positive),
        "zero_sales_frequency": (observed - len(positive)) / observed if observed else None,
        "positive_sales_frequency": len(positive) / observed if observed else None,
        "average_positive_sales": mean, "positive_sales_variance": variance, "adi": adi, "cv2": cv2, "pattern": pattern,
    }


def weekly_coverage(days):
    counts = Counter()
    for day in days:
        date_value = date.fromisoformat(day)
        monday = date_value - timedelta(days=date_value.weekday())
        counts[monday.isoformat()] += 1
    return [week for week, count in counts.items() if count == 7]


def models(pattern, eligible, annual, history):
    if not eligible:
        return "None pending coverage and validation"
    recommendations = ["Naive", "Moving average"]
    if pattern in {"Intermittent", "Lumpy"}:
        recommendations.extend(["Croston", "SBA", "TSB"])
    elif pattern in {"Smooth", "Erratic"}:
        recommendations.append("Exponential smoothing")
    if annual:
        recommendations.extend(["Seasonal naive", "SARIMA candidate"])
    if history >= 52:
        recommendations.append("Gradient boosting after feature certification")
    return "; ".join([*recommendations, "Ensemble only after independent validation"])


def _panel_sql(level):
    expressions = SERIES[level]
    key2 = expressions[1] if len(expressions) == 2 else "''"
    return f"""
        WITH pair_days AS (
          SELECT {expressions[0]} AS key1, {key2} AS key2,
                 o.day,o.records,o.state,o.units,o.active
          FROM readiness_pair_day o JOIN extended_product p USING(sku)
        ), roster AS (
          SELECT {expressions[0]} AS key1,{key2} AS key2,COUNT(*) AS expected
          FROM readiness_roster o JOIN extended_product p USING(sku)
          GROUP BY 1,2
        )
        SELECT d.key1,d.key2,d.day,COUNT(*),r.expected,
          SUM(CASE WHEN records=1 AND state IN ('positive_sales','observed_zero') THEN 1 ELSE 0 END),
          SUM(CASE WHEN records=1 AND state='potential_stockout_zero' THEN 1 ELSE 0 END),
          SUM(CASE WHEN records=1 AND state='out_of_assortment' THEN 1 ELSE 0 END),
          SUM(CASE WHEN records=1 AND state='return_or_negative' THEN 1 ELSE 0 END),
          SUM(CASE WHEN records>1 OR state IN ('missing_units','invalid_units','negative_unverified','return_policy_unverified','invalid_return_indicator','assortment_conflict','unit_conflict') THEN 1 ELSE 0 END),
          SUM(CASE WHEN records=1 AND active=1 THEN 1 ELSE 0 END), SUM(units)
        FROM pair_days d JOIN roster r ON d.key1 IS r.key1 AND d.key2=r.key2
        GROUP BY d.key1,d.key2,d.day ORDER BY d.key1,d.key2,d.day
    """


def evaluate(db, config, retail, profile, write_day, write_week):
    if not profile["last"]:
        return [], []
    cutoff = date.fromisoformat(profile["last"])
    demand, readiness = [], []
    gate = []
    if not retail["grain_verified"]:
        gate.append("Daily SKU-store grain unverified")
    if not retail["panel_coverage_verified"]:
        gate.append("Assortment coverage unverified")
    if retail["unit"] == "UNKNOWN" or retail["return_policy"] == "unverified":
        gate.append("Unit or return policy unverified")
    if profile["rejected"]:
        gate.append("Rejected source records require review")
    hierarchy_conflicted = db.execute("""SELECT 1 FROM extended_issue
        WHERE code='master_conflict_extended_product_category' LIMIT 1""").fetchone() is not None
    db.execute("""CREATE TEMP TABLE readiness_pair_day AS
        SELECT sku,store,day,COUNT(*) AS records,MIN(state) AS state,
               SUM(units) AS units,MIN(active) AS active
        FROM extended_observation GROUP BY sku,store,day""")
    db.execute("""CREATE TEMP TABLE readiness_roster AS
        SELECT DISTINCT sku,store FROM readiness_pair_day""")
    for level in SERIES:
        for key, records in groupby(db.execute(_panel_sql(level)), key=lambda row: row[:2]):
            dates, values, states, active_dates = [], [], Counter(), []
            first = last = None
            for _, _, day, pairs, expected, valid, stockout, inactive, returns, invalid, active, units in records:
                first = first or day
                last = day
                if active:
                    active_dates.append(day)
                if valid == expected:
                    state = "observed_zero" if units == 0 else "positive_sales"
                    dates.append(day)
                    values.append(units)
                elif pairs < expected:
                    state = "incomplete_member_coverage"
                elif invalid:
                    state = "invalid_or_duplicate"
                elif stockout:
                    state = "potential_stockout_zero"
                elif returns:
                    state = "includes_returns"
                elif inactive:
                    state = "out_of_assortment_or_mixed"
                else:
                    state = "unavailable"
                states[state] += 1
                write_day({"level": level, "key": key, "day": day, "state": state,
                           "confirmed_active_members": active, "expected_members": expected,
                           "sales_units": units if valid == expected and retail["unit"] != "UNKNOWN" else None,
                           "provenance": "DERIVED"})
            span = (date.fromisoformat(last) - date.fromisoformat(first)).days + 1
            profile_stats = characterize(values)
            identity = {"level": level, "key": key[0], "store_key": key[1]}
            demand.append({
                **identity, "first": first, "last": last, "lifecycle_span_days": span,
                "observation_coverage": sum(states.values()) / span, "missing_days": span - sum(states.values()),
                "first_confirmed_active": active_dates[0] if active_dates else None,
                "last_confirmed_active": active_dates[-1] if active_dates else None,
                "days_with_confirmed_active_member": len(active_dates), **states, **profile_stats,
            })
            weeks = weekly_coverage(dates)
            if retail["unit"] != "UNKNOWN":
                totals = Counter()
                for day, units in zip(dates, values, strict=True):
                    value = date.fromisoformat(day)
                    totals[(value - timedelta(days=value.weekday())).isoformat()] += units
                for week in weeks:
                    write_week({**identity, "week_start": week, "sales_units": totals[week],
                                "provenance": "DERIVED", "as_of_features_certified": False})
            result = series_readiness(weeks, config, cutoff)
            reasons = gate.copy()
            if level == "category" and (not key[0] or hierarchy_conflicted):
                reasons.append("Category master incomplete or conflicting")
            if not profile_stats["positive_days"]:
                reasons.append("No usable positive sales")
            for horizon, test in result["horizons"].items():
                permitted = test["eligible"] and not reasons
                reserve = result["terminal_run_weeks"] >= config["min_training_weeks"] + int(horizon)
                annual = (
                    permitted and result["terminal_run_weeks"] >= config["annual_training_weeks"] + 2 * int(horizon)
                )
                readiness.append({
                    **identity, "horizon_weeks": horizon, "eligible": permitted,
                    "development_origins": test["development_origins"], "independent_holdout_feasible": reserve,
                    "terminal_contiguous_weeks": result["terminal_run_weeks"],
                    "annual_seasonality_eligible": annual,
                    "reason": "; ".join(reasons + ([] if test["eligible"] else ["Insufficient contiguous rolling windows"])),
                    "candidate_models": models(profile_stats["pattern"], permitted, annual, result["terminal_run_weeks"]),
                    "feature_availability_certified": False,
                })
    db.execute("DROP TABLE readiness_roster")
    db.execute("DROP TABLE readiness_pair_day")
    return demand, readiness
