"""Deterministic, dependency-free univariate forecasts for nonnegative weekly targets."""

from dataclasses import dataclass
from statistics import fmean


@dataclass(frozen=True)
class Model:
    name: str
    parameters: tuple = ()


def intermittent(values, horizon, alpha, mode):
    first = next((index for index, value in enumerate(values) if value > 0), None)
    if first is None:
        return [0.0] * horizon
    size, interval, probability, gap = values[first], first + 1, 1 / (first + 1), 1
    for value in values[first + 1:]:
        if mode == "tsb":
            probability += alpha * ((value > 0) - probability)
        if value > 0:
            size += alpha * (value - size)
            interval += alpha * (gap - interval)
            gap = 1
        else:
            gap += 1
    estimate = size * probability if mode == "tsb" else size / interval
    if mode == "sba":
        estimate *= 1 - alpha / 2
    return [estimate] * horizon


def exponential(values, horizon, alpha, beta=0, damping=1):
    level, trend = values[0], values[1] - values[0] if beta else 0
    for value in values[1:]:
        previous = level
        level = alpha * value + (1 - alpha) * (level + damping * trend)
        trend = beta * (level - previous) + (1 - beta) * damping * trend if beta else 0
    return [level + trend * sum(damping**step for step in range(1, i + 1)) for i in range(1, horizon + 1)]


def seasonal_ar(values, horizon, period):
    """Conditional seasonal AR on seasonally differenced values, SARIMA(1,0,0)(0,1,0)."""
    differences = [values[index] - values[index-period] for index in range(period, len(values))]
    center = fmean(differences)
    lagged = [value-center for value in differences[:-1]]
    denominator = sum(value**2 for value in lagged)
    phi = sum(a * (b-center) for a, b in zip(lagged, differences[1:], strict=True)) / denominator if denominator else 0
    phi = max(-0.95, min(0.95, phi))
    history = list(values)
    last = differences[-1]
    predictions = []
    for _ in range(horizon):
        last = center + phi*(last-center)
        prediction = max(0, history[-period] + last)
        history.append(prediction)
        predictions.append(prediction)
    return predictions


def lag_features(values):
    return values[-1], values[-2], fmean(values[-4:]), fmean(values[-8:])


def boosted_stumps(values, horizon, rounds, learning_rate):
    """Fit shallow squared-loss gradient boosting on past-only lag features."""
    features = [lag_features(values[:index]) for index in range(8, len(values))]
    targets = values[8:]
    initial = fmean(targets)
    residuals = [target-initial for target in targets]
    splits = [(column, sorted(set(row[column] for row in features))[::max(1, len(features)//8)])
              for column in range(len(features[0]))]
    trees = []
    for _ in range(rounds):
        best = None
        for column, thresholds in splits:
            for threshold in thresholds:
                flags = [row[column] <= threshold for row in features]
                left_count = sum(flags)
                if min(left_count, len(flags)-left_count) < 3:
                    continue
                left_total = sum(value for value, flag in zip(residuals, flags, strict=True) if flag)
                right_total = sum(residuals) - left_total
                left = left_total / left_count
                right = right_total / (len(flags)-left_count)
                gain = left_total*left + right_total*right
                if best is None or gain > best[0]:
                    best = gain, column, threshold, left, right, flags
        if best is None or best[0] <= 1e-12:
            break
        _, column, threshold, left, right, flags = best
        trees.append((column, threshold, left, right))
        residuals = [value-learning_rate*(left if flag else right)
                     for value, flag in zip(residuals, flags, strict=True)]
    history = list(values)
    for _ in range(horizon):
        row = lag_features(history)
        value = initial + learning_rate * sum(left if row[col] <= threshold else right
                                               for col, threshold, left, right in trees)
        history.append(max(0.0, value))
    return history[-horizon:]


def predict(model, values, horizon):
    if not values or horizon <= 0 or any(value < 0 for value in values):
        raise ValueError("Forecast models require nonnegative observed history and a positive horizon.")
    name, args = model.name, model.parameters
    if name == "seasonal_naive":
        season = values[-args[0]:]
        result = [season[index % len(season)] for index in range(horizon)]
    elif name == "sarima":
        result = seasonal_ar(values, horizon, *args)
    elif name == "gradient_boosted_stumps":
        result = boosted_stumps(values, horizon, *args)
    elif name in {"croston", "sba", "tsb"}:
        result = intermittent(values, horizon, args[0], name)
    elif name in {"ses", "holt", "ets_damped"}:
        result = exponential(values, horizon, *args)
    else:
        level = {
            "naive": lambda: values[-1],
            "baseline_ensemble": lambda: args[0]*values[-1] + (1-args[0])*fmean(values[-args[1]:]),
            "historical_mean": lambda: fmean(values),
            "moving_average": lambda: fmean(values[-args[0]:]),
        }[name]()
        result = [level] * horizon
    return [max(0.0, float(value)) for value in result]


def candidates(training, pattern, annual, mode):
    specs = [Model("naive"), Model("moving_average", (4,)), Model("historical_mean"), Model("ses", (0.3,))]
    if mode != "quick":
        if pattern in {"Intermittent", "Lumpy"}:
            specs.extend(Model(name, (0.2,)) for name in ("croston", "sba", "tsb"))
        elif sum(value > 0 for value in training) >= 8:
            specs.extend((Model("holt", (0.3, 0.15)), Model("ets_damped", (0.3, 0.15, 0.9))))
        if len(training) >= 52 and sum(value > 0 for value in training) >= 24:
            specs.append(Model("gradient_boosted_stumps", (8 if mode == "standard" else 16, 0.2)))
    if annual and len(training) >= 104:
        specs.append(Model("seasonal_naive", (52,)))
        if mode != "quick" and pattern in {"Smooth", "Erratic"}:
            specs.append(Model("sarima", (52,)))
    return specs
