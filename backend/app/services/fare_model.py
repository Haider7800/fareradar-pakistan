from __future__ import annotations

import gzip
import json
from functools import lru_cache

from app.core.config import ROOT

MODEL_PATH = ROOT / "models" / "fare_model.json"
METRICS_PATH = ROOT / "models" / "fare_model_metrics.json"


class ModelUnavailable(RuntimeError):
    pass


@lru_cache
def load_model() -> dict:
    gz_path = MODEL_PATH.with_name(MODEL_PATH.name + ".gz")
    if gz_path.exists():
        return json.loads(gzip.decompress(gz_path.read_bytes()))
    if not MODEL_PATH.exists():
        raise ModelUnavailable("models/fare_model.json.gz not found. Run scripts/train_fare_model.py.")
    return json.loads(MODEL_PATH.read_text())


@lru_cache
def load_metrics() -> dict:
    if not METRICS_PATH.exists():
        raise ModelUnavailable("models/fare_model_metrics.json not found. Run scripts/train_fare_model.py.")
    return json.loads(METRICS_PATH.read_text())


def _encode(model: dict, route: str, airline: str, days: int, stops: int, duration: float, dep_hour: float) -> list[float]:
    values = {
        "route": route,
        "airline": airline,
        "days_to_departure": str(int(days)),
    }
    vec: list[float] = []
    for col in model["categorical_features"]:
        for cat in model["categories"][col]:
            vec.append(1.0 if values[col] == cat else 0.0)
    vec.extend([float(stops), float(duration), float(dep_hour)])
    return vec


def _tree_value(tree: dict, x: list[float]) -> float:
    node = 0
    while tree["left"][node] != -1:
        f = tree["feature"][node]
        node = tree["left"][node] if x[f] <= tree["threshold"][node] else tree["right"][node]
    return tree["value"][node]


def predict_fare(
    route: str,
    airline: str,
    days_to_departure: int,
    stops: int = 0,
    duration_minutes: float | None = None,
    dep_hour: float = 12.0,
) -> dict:
    model = load_model()
    metrics = load_metrics()
    route = route.upper()
    defaults = metrics.get("route_defaults", {})
    notes: list[str] = []
    if duration_minutes is None:
        if route in defaults:
            duration_minutes = defaults[route]["duration_minutes"]
        else:
            duration_minutes = 110
        notes.append(f"Duration not given; used the typical nonstop duration for this route in the training data ({int(duration_minutes)} min).")
    if route not in model["categories"]["route"]:
        notes.append("This route is not in the training data, so the prediction is less reliable.")
    if airline not in model["categories"]["airline"]:
        notes.append("This airline is not in the training data, so the prediction is less reliable.")
    x = _encode(model, route, airline, days_to_departure, stops, duration_minutes, dep_hour)
    if model["model_type"] == "GradientBoostingRegressor":
        pred = model["init_prediction"] + model["learning_rate"] * sum(_tree_value(t, x) for t in model["trees"])
    else:
        pred = sum(_tree_value(t, x) for t in model["trees"]) / len(model["trees"])
    test = metrics["test"][metrics["selected_model"]]
    interval = predict_interval(route, airline, days_to_departure, stops, duration_minutes, dep_hour)
    return {
        "route": route,
        "airline": airline,
        "days_to_departure": int(days_to_departure),
        "stops": int(stops),
        "duration_minutes": int(duration_minutes),
        "dep_hour": round(float(dep_hour), 2),
        "predicted_fare_pkr": int(round(pred)),
        "typical_error_mae_pkr": test["mae_pkr"],
        "typical_error_note": "MAE measured on held-out fares from the time-based split (see /api/model/metrics).",
        **interval,
        "model": model["model_type"],
        "trained_on": model.get("trained_on"),
        "notes": notes,
        "disclaimer": "Model estimate from saved fare snapshots. It is not a live quote.",
    }


def model_summary() -> dict:
    metrics = load_metrics()
    model = load_model()
    selected = metrics["selected_model"]
    return {
        "selected_model": selected,
        "model_type": model["model_type"],
        "dataset": metrics["dataset"],
        "rows_total": metrics["rows_total"],
        "rows_train": metrics["rows_train"],
        "rows_test": metrics["rows_test"],
        "split": metrics["split"],
        "features": metrics["features"],
        "target": metrics["target"],
        "cv": metrics["cv"],
        "test": metrics["test"],
        "feature_importance": metrics.get("feature_importance", {}),
        "heldout_predictions": metrics.get("heldout_predictions", []),
        "split_details": metrics.get("split_details", {}),
        "evaluation_note": metrics.get("evaluation_note"),
        "test_median_fare_pkr": metrics.get("test_median_fare_pkr"),
        "train_median_fare_pkr": metrics.get("train_median_fare_pkr"),
        "per_route": metrics.get("per_route", []),
        "prediction_interval": metrics.get("prediction_interval", {}),
        "forward_chaining": metrics.get("forward_chaining", []),
        "route_grouped": metrics.get("route_grouped", {}),
        "previous_random_split": metrics.get("previous_random_split", {}),
        "snapshot_files": metrics.get("snapshot_files", []),
        "known_routes": metrics.get("known_routes", []),
        "known_airlines": metrics.get("known_airlines", []),
        "route_defaults": metrics.get("route_defaults", {}),
    }


def _gb_predict(model: dict, x: list[float]) -> float:
    return model["init_prediction"] + model["learning_rate"] * sum(_tree_value(t, x) for t in model["trees"])


def predict_interval(
    route: str,
    airline: str,
    days_to_departure: int,
    stops: int = 0,
    duration_minutes: float = 110,
    dep_hour: float = 12.0,
) -> dict:
    """10th, 50th and 90th percentile predictions from quantile gradient boosting."""
    model = load_model()
    quantiles = model.get("quantiles")
    if not quantiles:
        return {}
    x = _encode(model, route.upper(), airline, days_to_departure, stops, duration_minutes, dep_hour)
    q10 = _gb_predict(quantiles["q10"], x)
    q50 = _gb_predict(quantiles["q50"], x)
    q90 = _gb_predict(quantiles["q90"], x)
    low, high = min(q10, q90), max(q10, q90)
    return {
        "fair_low_pkr": int(round(low)),
        "fair_median_pkr": int(round(q50)),
        "fair_high_pkr": int(round(high)),
        "interval_nominal_pct": 80,
    }


def percentile_of_price(price: float, low: float, median: float, high: float) -> int:
    """Approximate percentile of a price from the predicted 10th, 50th and 90th percentiles (piecewise linear)."""
    price = float(price)
    if high <= low:
        return 50
    median = min(max(median, low), high)
    if price <= low:
        # Below the 10th percentile: scale down towards 1.
        span = max(low - (median - low), 1.0)
        pct = 10.0 * max(0.0, (price - span)) / max(low - span, 1.0) if price > span else 1.0
        return int(max(1, min(10, round(pct))))
    if price <= median:
        pct = 10.0 + 40.0 * (price - low) / max(median - low, 1.0)
    elif price <= high:
        pct = 50.0 + 40.0 * (price - median) / max(high - median, 1.0)
    else:
        span = max(high - median, 1.0)
        pct = 90.0 + 9.0 * min(1.0, (price - high) / span)
    return int(max(1, min(99, round(pct))))


def ordinal(n: int) -> str:
    if 10 <= n % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"
