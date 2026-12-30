from __future__ import annotations

import json
from functools import lru_cache

from app.core.config import ROOT

MODEL_PATH = ROOT / "models" / "fare_model.json"
METRICS_PATH = ROOT / "models" / "fare_model_metrics.json"


class ModelUnavailable(RuntimeError):
    pass


@lru_cache
def load_model() -> dict:
    if not MODEL_PATH.exists():
        raise ModelUnavailable("models/fare_model.json not found. Run scripts/train_fare_model.py.")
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
    return {
        "route": route,
        "airline": airline,
        "days_to_departure": int(days_to_departure),
        "stops": int(stops),
        "duration_minutes": int(duration_minutes),
        "dep_hour": round(float(dep_hour), 2),
        "predicted_fare_pkr": int(round(pred)),
        "typical_error_mae_pkr": test["mae_pkr"],
        "model": model["model_type"],
        "trained_on": model.get("trained_on"),
        "notes": notes,
        "disclaimer": "Model estimate from the 20 Dec 2026 snapshot. It is not a live quote.",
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
        "known_routes": metrics.get("known_routes", []),
        "known_airlines": metrics.get("known_airlines", []),
        "route_defaults": metrics.get("route_defaults", {}),
    }
