#!/usr/bin/env python3
"""Train the FareRadar Pakistan fare-prediction model.

Data: data/pk_domestic_fares_live_2026_12_20.csv (258 real economy fare observations,
collected 20 Dec 2026 04:30 PKT).

Target: price_pkr.
Features: route, airline, days_to_departure (booking window), stops,
duration_minutes, departure hour.

Split: 80% train / 20% test, stratified by route, random_state=42.
Baselines: global median fare, and median fare per route (both learned on train only).
Models: Ridge regression, Random forest, Gradient boosting.
Selection: lowest mean MAE in 5-fold cross-validation on the training part.
Final report: held-out test metrics of the selected model and the baselines.

The trained model is exported as plain JSON (tree arrays), so the web app can
predict with pure Python and does not need scikit-learn at runtime.

Usage (needs scikit-learn and pandas):
    python scripts/train_fare_model.py
"""
from __future__ import annotations

import json
import platform
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import KFold, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "pk_domestic_fares_live_2026_12_20.csv"
MODEL_DIR = ROOT / "models"
SEED = 42

CAT = ["route", "airline", "days_to_departure"]
NUM = ["stops", "duration_minutes", "dep_hour"]


def load() -> pd.DataFrame:
    df = pd.read_csv(DATA)
    df["days_to_departure"] = df["days_to_departure"].astype(int).astype(str)
    df["dep_hour"] = df["dep_time"].str[:2].astype(int) + df["dep_time"].str[3:5].astype(int) / 60.0
    df["stops"] = df["stops"].astype(int)
    df["duration_minutes"] = df["duration_minutes"].astype(int)
    return df


def metrics(y_true, y_pred) -> dict:
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    return {
        "mae_pkr": round(float(mean_absolute_error(y_true, y_pred)), 1),
        "rmse_pkr": round(float(mean_squared_error(y_true, y_pred) ** 0.5), 1),
        "r2": round(float(r2_score(y_true, y_pred)), 4),
        "mape_pct": round(float(np.mean(np.abs(y_pred - y_true) / y_true) * 100), 2),
    }


def baseline_global(train: pd.DataFrame, rows: pd.DataFrame) -> np.ndarray:
    return np.full(len(rows), float(train["price_pkr"].median()))


def baseline_route(train: pd.DataFrame, rows: pd.DataFrame) -> np.ndarray:
    med = train.groupby("route")["price_pkr"].median()
    fallback = float(train["price_pkr"].median())
    return rows["route"].map(med).fillna(fallback).to_numpy(dtype=float)


def make_pipeline(model) -> Pipeline:
    pre = ColumnTransformer(
        [
            ("cat", OneHotEncoder(handle_unknown="ignore"), CAT),
            ("num", "passthrough", NUM),
        ]
    )
    return Pipeline([("pre", pre), ("model", model)])


def candidates() -> dict:
    return {
        "ridge_regression": Ridge(alpha=1.0),
        "random_forest": RandomForestRegressor(n_estimators=300, random_state=SEED),
        "gradient_boosting": GradientBoostingRegressor(random_state=SEED),
    }


def export_gradient_boosting(pipe: Pipeline) -> dict:
    pre: ColumnTransformer = pipe.named_steps["pre"]
    model: GradientBoostingRegressor = pipe.named_steps["model"]
    ohe: OneHotEncoder = pre.named_transformers_["cat"]
    categories = {col: [str(v) for v in cats] for col, cats in zip(CAT, ohe.categories_)}
    trees = []
    for est in model.estimators_.ravel():
        t = est.tree_
        trees.append(
            {
                "feature": t.feature.tolist(),
                "threshold": [round(float(v), 10) for v in t.threshold],
                "left": t.children_left.tolist(),
                "right": t.children_right.tolist(),
                "value": [round(float(v), 6) for v in t.value.ravel()],
            }
        )
    return {
        "model_type": "GradientBoostingRegressor",
        "init_prediction": round(float(np.ravel(model.init_.constant_)[0]), 6),
        "learning_rate": float(model.learning_rate),
        "categorical_features": CAT,
        "numeric_features": NUM,
        "categories": categories,
        "feature_order": list(pre.get_feature_names_out()),
        "trees": trees,
    }


def export_random_forest(pipe: Pipeline) -> dict:
    pre: ColumnTransformer = pipe.named_steps["pre"]
    model: RandomForestRegressor = pipe.named_steps["model"]
    ohe: OneHotEncoder = pre.named_transformers_["cat"]
    trees = []
    for est in model.estimators_:
        t = est.tree_
        trees.append(
            {
                "feature": t.feature.tolist(),
                "threshold": [round(float(v), 10) for v in t.threshold],
                "left": t.children_left.tolist(),
                "right": t.children_right.tolist(),
                "value": [round(float(v), 6) for v in t.value.ravel()],
            }
        )
    return {
        "model_type": "RandomForestRegressor",
        "categorical_features": CAT,
        "numeric_features": NUM,
        "categories": {col: [str(v) for v in cats] for col, cats in zip(CAT, ohe.categories_)},
        "feature_order": list(pre.get_feature_names_out()),
        "trees": trees,
    }


def main() -> None:
    df = load()
    X = df[CAT + NUM]
    y = df["price_pkr"].to_numpy(dtype=float)
    idx = np.arange(len(df))
    tr, te = train_test_split(idx, test_size=0.2, random_state=SEED, stratify=df["route"])
    train_df, test_df = df.iloc[tr], df.iloc[te]

    report: dict = {
        "trained_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dataset": "data/pk_domestic_fares_live_2026_12_20.csv",
        "rows_total": int(len(df)),
        "rows_train": int(len(tr)),
        "rows_test": int(len(te)),
        "split": "80/20 random split, stratified by route, random_state=42",
        "target": "price_pkr",
        "features": CAT + NUM,
        "sklearn_version": sklearn.__version__,
        "python_version": platform.python_version(),
        "cv": {},
        "test": {},
    }

    kf = KFold(n_splits=5, shuffle=True, random_state=SEED)
    cv_scores = {}
    for name, model in candidates().items():
        maes = []
        for a, b in kf.split(tr):
            pipe = make_pipeline(model)
            pipe.fit(X.iloc[tr[a]], y[tr[a]])
            maes.append(mean_absolute_error(y[tr[b]], pipe.predict(X.iloc[tr[b]])))
        cv_scores[name] = maes
        report["cv"][name] = {"mean_mae_pkr": round(float(np.mean(maes)), 1), "fold_mae_pkr": [round(float(v), 1) for v in maes]}
    base_cv = []
    for a, b in kf.split(tr):
        base_cv.append(mean_absolute_error(y[tr[b]], baseline_route(train_df.iloc[a], train_df.iloc[b])))
    report["cv"]["baseline_route_median"] = {"mean_mae_pkr": round(float(np.mean(base_cv)), 1)}

    selected = min(cv_scores, key=lambda k: float(np.mean(cv_scores[k])))
    report["selected_model"] = selected

    report["test"]["baseline_global_median"] = metrics(y[te], baseline_global(train_df, test_df))
    report["test"]["baseline_route_median"] = metrics(y[te], baseline_route(train_df, test_df))
    fitted = {}
    for name, model in candidates().items():
        pipe = make_pipeline(model)
        pipe.fit(X.iloc[tr], y[tr])
        fitted[name] = pipe
        report["test"][name] = metrics(y[te], pipe.predict(X.iloc[te]))

    pipe = fitted[selected]
    if selected == "gradient_boosting":
        artifact = export_gradient_boosting(pipe)
    elif selected == "random_forest":
        artifact = export_random_forest(pipe)
    else:
        raise SystemExit(f"Selected {selected}; JSON export is implemented for tree models only.")

    # Feature importance from the fitted model (training data only).
    importances = getattr(pipe.named_steps["model"], "feature_importances_", None)
    if importances is not None:
        names = list(pipe.named_steps["pre"].get_feature_names_out())
        grouped: dict[str, float] = {}
        for n, v in zip(names, importances):
            raw = n.split("__", 1)[1]
            key = next((c for c in CAT if raw.startswith(c + "_")), raw)
            grouped[key] = grouped.get(key, 0.0) + float(v)
        report["feature_importance"] = {k: round(v, 4) for k, v in sorted(grouped.items(), key=lambda kv: -kv[1])}

    # Held-out predictions for the chart (real fares vs model prediction).
    preds = pipe.predict(X.iloc[te])
    heldout = []
    for (_, row), p in zip(test_df.iterrows(), preds):
        heldout.append(
            {
                "route": row["route"],
                "airline": row["airline"],
                "days_to_departure": int(row["days_to_departure"]),
                "stops": int(row["stops"]),
                "actual_pkr": int(row["price_pkr"]),
                "predicted_pkr": int(round(float(p))),
            }
        )
    report["heldout_predictions"] = heldout

    # Route/airline lookup for the prediction form defaults.
    report["known_routes"] = sorted(df["route"].unique().tolist())
    report["known_airlines"] = sorted(df["airline"].unique().tolist())
    report["route_defaults"] = {
        route: {
            "duration_minutes": int(g[g["stops"] == 0]["duration_minutes"].median() if (g["stops"] == 0).any() else g["duration_minutes"].median()),
            "airlines": sorted(g["airline"].unique().tolist()),
        }
        for route, g in df.groupby("route")
    }

    MODEL_DIR.mkdir(exist_ok=True)
    artifact["trained_on"] = report["dataset"]
    artifact["selected_by"] = "lowest mean 5-fold CV MAE on the training split"
    (MODEL_DIR / "fare_model.json").write_text(json.dumps(artifact, separators=(",", ":")))
    (MODEL_DIR / "fare_model_metrics.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({k: report[k] for k in ["selected_model", "cv", "test", "feature_importance"]}, indent=2))


if __name__ == "__main__":
    main()
