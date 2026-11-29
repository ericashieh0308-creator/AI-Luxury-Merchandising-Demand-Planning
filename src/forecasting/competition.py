"""Rolling development, sequential interval calibration, and a sealed holdout."""

from dataclasses import asdict
from datetime import date, timedelta
from math import ceil, sqrt
from statistics import fmean

from src.forecasting.extended_readiness import characterize
from src.forecasting.models import Model, candidates, predict

MODE_ORIGINS = {"quick": 8, "standard": 16, "research": 32}


def metrics(actual, predicted, scale=None, bounds=None):
    pairs = [(a, p) for a, p in zip(actual, predicted, strict=True) if a is not None]
    errors = [p-a for a, p in pairs]
    if not errors:
        return dict.fromkeys(("mae", "rmse", "wape", "mase", "bias", "interval_coverage"))
    mae = fmean(abs(error) for error in errors)
    denominator = sum(abs(a) for a, _ in pairs)
    intervals = [(a, low, high) for a, (low, high) in zip(actual, bounds, strict=True)
                 if a is not None and low is not None and high is not None] if bounds else []
    return {
        "mae": mae, "rmse": sqrt(fmean(error**2 for error in errors)),
        "wape": sum(abs(error) for error in errors) / denominator if denominator else None,
        "mase": mae / scale if scale and scale > 0 else None, "bias": fmean(errors),
        "interval_coverage": fmean(low <= a <= high for a, low, high in intervals) if intervals else None,
    }


def naive_scale(history):
    return fmean(abs(b-a) for a, b in zip(history[:-1], history[1:], strict=True)) if len(history) >= 2 else None


def partitions(size, horizon, minimum, mode, min_origins=3):
    holdout = size - horizon
    available = list(range(minimum, holdout-horizon+1))
    if len(available) < min_origins:
        raise ValueError("Insufficient training and development origins for an independent holdout.")
    # Reserve nonoverlapping, latest-first calibration blocks strictly after selection targets.
    calibration = []
    for start in range(holdout-horizon, minimum-1, -horizon):
        if start-horizon-minimum+1 < min_origins:
            break
        calibration.append(start)
        if len(calibration) == 12:
            break
    if len(calibration) < 9:
        calibration = []
    selection_deadline = min(calibration) if calibration else holdout
    valid = [origin for origin in available if origin+horizon <= selection_deadline]
    capacity = max(MODE_ORIGINS[mode], min_origins)
    return valid[-capacity:], sorted(calibration), holdout


def interval_width(residuals, coverage=0.9):
    rank = ceil((len(residuals)+1)*coverage)
    return sorted(residuals)[rank-1] if len(residuals) >= 9 and rank <= len(residuals) else None


def window_rows(label, dates, values, origin, predictions, phase, widths=None):
    horizon = len(predictions)
    for step, prediction in enumerate(predictions, start=1):
        index = origin+step-1
        actual = values[index] if index < len(values) else None
        when = dates[index] if index < len(dates) else (date.fromisoformat(dates[-1]) +
                                                         timedelta(weeks=index-len(dates)+1)).isoformat()
        width = widths[step-1] if widths else None
        yield label | {
            "phase": phase, "origin": (date.fromisoformat(dates[origin-1])+timedelta(days=6)).isoformat(),
            "training_start_week": dates[0], "training_end_week": dates[origin-1],
            "target_week": when, "step": step, "horizon_weeks": horizon, "actual": actual,
            "prediction": prediction, "residual": actual-prediction if actual is not None else None,
            "lower": max(0, prediction-width) if width is not None else None,
            "upper": prediction+width if width is not None else None,
            "interval_status": "Calibrated on development residuals" if width is not None else "Insufficient calibration blocks",
            "provenance": "FORECAST",
        }


def compete(task):
    label, panel, horizon, minimum, annual, mode, min_origins = task
    dates, raw = zip(*panel, strict=True)
    values = tuple(raw)
    selection, calibration, holdout = partitions(len(values), horizon, minimum, mode, min_origins)
    if not any(values[:selection[0]]):
        raise ValueError("No positive sales in the first training window.")
    characteristics = characterize(values[:selection[0]])
    pattern = characteristics["pattern"]
    specs = candidates(values[:selection[0]], pattern, annual, mode)
    if mode == "research" and len(selection) >= 8:
        specs.append(Model("baseline_ensemble", (0.5, 4)))
    scores, rolling, per_origin = [], [], {}
    for order, model in enumerate(specs):
        expected, predictions, scaled, origin_errors = [], [], [], []
        model_label = label | {"model": model.name, "parameters": list(model.parameters), "demand_pattern": pattern}
        for origin in selection:
            fitted = predict(model, values[:origin], horizon)
            rolling.extend(window_rows(model_label, dates, values, origin, fitted, "Development"))
            expected.extend(values[origin:origin+horizon])
            predictions.extend(fitted)
            stats = metrics(values[origin:origin+horizon], fitted, naive_scale(values[:origin]))
            scaled.append(stats["mase"])
            origin_errors.append(stats["mae"])
        result = metrics(expected, predictions)
        available = [value for value in scaled if value is not None]
        result["mase"] = fmean(available) if available else None
        scores.append(model_label | result | {"selection_origins": len(selection), "order": order})
        per_origin[model.name] = origin_errors
    # A 0.5% tie tolerance favors simpler candidates in declared order.
    pure_best = min((row for row in scores if row["model"] != "baseline_ensemble"), key=lambda row: row["mae"])
    selectable = []
    for row in scores:
        accepted = row["model"] != "baseline_ensemble" or (
            row["mae"] < pure_best["mae"]*0.99
            and sum(a < b for a, b in zip(per_origin[row["model"]], per_origin[pure_best["model"]], strict=True))
                > len(selection)/2
        )
        row["eligible_for_selection"] = accepted
        if accepted:
            selectable.append(row)
    best = min(row["mae"] for row in selectable)
    winner = next(row for row in selectable if row["mae"] <= best*1.005 + 1e-12)
    champion = specs[winner["order"]]
    baseline = specs[0]
    for score in scores:
        score["selected"] = score["model"] == champion.name
        score["mae_fva_vs_naive"] = scores[0]["mae"]-score["mae"]
    champion_label = label | {"model": champion.name, "parameters": list(champion.parameters), "demand_pattern": pattern}
    calibration_errors = [[] for _ in range(horizon)]
    for origin in calibration:
        fitted = predict(champion, values[:origin], horizon)
        rolling.extend(window_rows(champion_label, dates, values, origin, fitted, "Calibration"))
        for index, (actual, predicted) in enumerate(zip(values[origin:origin+horizon], fitted, strict=True)):
            calibration_errors[index].append(abs(actual-predicted))
    widths = [interval_width(bucket) for bucket in calibration_errors]
    fitted = predict(champion, values[:holdout], horizon)
    baseline_values = predict(baseline, values[:holdout], horizon)
    final = list(window_rows(champion_label, dates, values, holdout, fitted, "Holdout", widths))
    for record, baseline_value in zip(final, baseline_values, strict=True):
        record["naive_prediction"] = baseline_value
    actuals = values[holdout:]
    scale = naive_scale(values[:holdout])
    result = metrics(actuals, fitted, scale, [(row["lower"], row["upper"]) for row in final])
    base_metrics = metrics(actuals, baseline_values, scale)
    result.update(mae_fva_vs_naive=base_metrics["mae"]-result["mae"])
    refitted = predict(champion, values, horizon)
    future = list(window_rows(champion_label, dates, values, len(values), refitted, "Forward", widths))
    return {
        "leaderboard": scores, "rolling": rolling, "holdout": final, "forecasts": future,
        "accuracy": champion_label | result, "champion": champion_label | {
            "selection_mae": winner["mae"], "selection_origins": len(selection),
            "holdout_first_week": dates[holdout], "calibration_blocks": len(calibration),
            "rationale": "Lowest development MAE with a 0.5% simplicity tolerance",
            "parameters": asdict(champion)["parameters"],
        },
        "pattern": label | characteristics,
    }
