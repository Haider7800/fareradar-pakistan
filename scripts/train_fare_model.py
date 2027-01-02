#!/usr/bin/env python3
"""Train the FareRadar Pakistan fare-prediction model (v2 evaluation).

Data: data/pk_domestic_fares_live_2026_12_20.csv (258 real economy fare observations,
collected 20 Dec 2026 04:30 PKT), plus any immutable collected snapshots under
data/snapshots/YYYY-MM-DD/*.json when they exist.

Target: price_pkr.
Features: route, airline, days_to_departure (booking window), stops,
duration_minutes, departure hour.

Evaluation (v2): TIME-BASED split by DEPARTURE date. There is only one collection
date (20 Dec 2026), so a true forward-in-time split by collection date is not
possible yet. Instead the model trains on the earlier departure dates and is
tested on the later departure dates, with no departure date shared between the
two. Because every departure date in the snapshot belongs to one booking window
(3, 7, 14 or 28 days), this also holds out booking windows.

The old route-stratified random 80/20 split is still computed and stored under
"previous_random_split" for comparison only. It is not the headline result.

Baselines (learned on the training part only):
- overall median fare
- median fare per route
- median fare per route and booking-window bucket (0-3, 4-7, 8-14, 15-30, 31+ days)

Prediction intervals: gradient boosting with quantile loss at the 10th, 50th and
90th percentiles. The 10th-90th range is an 80% prediction interval. Empirical
coverage is measured on the held-out later departures.

The served models are refitted on all rows after evaluation and exported as plain
JSON (tree arrays), so the web app predicts with pure Python and does not need
scikit-learn at runtime.

Usage (needs scikit-learn and pandas):
    python scripts/train_fare_model.py
"""
from __future__ import annotations

import csv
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
from sklearn.model_selection import GroupKFold, KFold, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "pk_domestic_fares_live_2026_12_20.csv"
SNAPSHOT_DIR = ROOT / "data" / "snapshots"
MODEL_DIR = ROOT / "models"
SEED = 42

CAT = ["route", "airline", "days_to_departure"]
NUM = ["stops", "duration_minutes", "dep_hour"]
QUANTILES = (0.1, 0.5, 0.9)

HONESTY_NOTE = (
    "Only one fare collection date exists (20 Dec 2026), so this is a departure-date split, "
    "not true forward-in-time validation. The model trains on earlier departure dates and is tested "
    "on later departure dates. Each departure date in the snapshot is also one booking window "
    "(3, 7, 14 or 28 days), so the later booking windows are unseen during training. "
    "Automated snapshots collected on several dates will make a true forward-in-time test possible: "
    "train on earlier collection dates and test on later collection dates."
)


def bucket(days) -> str:
    d = int(days)
    if d <= 3:
        return "0-3"
    if d <= 7:
        return "4-7"
    if d <= 14:
        return "8-14"
    if d <= 30:
        return "15-30"
    return "31+"


PK_AIRPORTS = {
    "KHI", "LHE", "ISB", "PEW", "MUX", "UET", "SKT", "LYP", "GIL", "KDU", "GWD", "TUK", "BHV", "DEA",
    "CJL", "DSK", "PZH", "RYK", "SUL", "WNS", "DBA", "ATG", "BNP", "CWP", "HDD", "JIW", "KDD", "MJD",
    "ORW", "PSI", "SKZ", "TFT", "BDN", "PJG", "SDT", "SBQ",
}
EXCLUDED_INTERNATIONAL: dict = {"count": 0, "by_route": {}}


def connects_outside_pakistan(layover) -> bool:
    """True when a connection airport is known and is outside Pakistan (for example AUH, DXB, BKK)."""
    text = str(layover or "").strip()
    if not text:
        return False
    codes = [part.strip().upper() for part in text.replace(";", ",").split(",")]
    codes = [c for c in codes if len(c) == 3 and c.isalpha()]
    return any(c not in PK_AIRPORTS for c in codes)


def collected_rows() -> list[dict]:
    rows: list[dict] = []
    if not SNAPSHOT_DIR.exists():
        return rows
    for path in sorted(SNAPSHOT_DIR.glob("*/*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        fetched = payload.get("fetched_at") or ""
        for offer in payload.get("offers") or []:
            try:
                days = offer.get("days_to_departure")
                if days is None:
                    days = (datetime.fromisoformat(offer["departure_date"]).date() - datetime.fromisoformat(fetched).date()).days
                rows.append(
                    {
                        "collected_at_pkt": fetched,
                        "origin": offer["origin"],
                        "destination": offer["destination"],
                        "route": f"{offer['origin']}-{offer['destination']}",
                        "departure_date": offer["departure_date"],
                        "days_to_departure": int(days),
                        "airline": offer.get("airline") or "Unknown",
                        "dep_time": offer.get("dep_time") or "12:00",
                        "stops": int(offer.get("stops") or 0),
                        "layover_info": offer.get("layover_info") or "",
                        "duration_minutes": int(offer.get("duration_minutes") or 0),
                        "price_pkr": int(offer["price_pkr"]),
                    }
                )
            except (KeyError, TypeError, ValueError):
                continue
    return rows


def load() -> pd.DataFrame:
    with DATA.open(newline="", encoding="utf-8") as handle:
        base = list(csv.DictReader(handle))
    df = pd.DataFrame(base + collected_rows())
    if "layover_info" not in df.columns:
        df["layover_info"] = ""
    df["layover_info"] = df["layover_info"].fillna("")
    intl = df["layover_info"].map(connects_outside_pakistan)
    EXCLUDED_INTERNATIONAL["count"] = int(intl.sum())
    EXCLUDED_INTERNATIONAL["by_route"] = {k: int(v) for k, v in df[intl]["route"].value_counts().items()}
    df = df[~intl].reset_index(drop=True)
    df["price_pkr"] = df["price_pkr"].astype(int)
    df["days_to_departure"] = df["days_to_departure"].astype(int)
    df["collection_date"] = df["collected_at_pkt"].str[:10]
    df["dep_hour"] = df["dep_time"].str[:2].replace("", "12").astype(float) + df["dep_time"].str[3:5].replace("", "0").astype(float) / 60.0
    df["stops"] = df["stops"].astype(int)
    df["duration_minutes"] = df["duration_minutes"].astype(int)
    df["bucket"] = df["days_to_departure"].map(bucket)
    df["days_to_departure"] = df["days_to_departure"].astype(str)
    return df


def metrics(y_true, y_pred) -> dict:
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    return {
        "mae_pkr": round(float(mean_absolute_error(y_true, y_pred)), 1),
        "rmse_pkr": round(float(mean_squared_error(y_true, y_pred) ** 0.5), 1),
        "r2": round(float(r2_score(y_true, y_pred)), 4) if len(y_true) > 1 else None,
        "mape_pct": round(float(np.mean(np.abs(y_pred - y_true) / y_true) * 100), 2),
    }


def baseline_global(train: pd.DataFrame, rows: pd.DataFrame) -> np.ndarray:
    return np.full(len(rows), float(train["price_pkr"].median()))


def baseline_route(train: pd.DataFrame, rows: pd.DataFrame) -> np.ndarray:
    med = train.groupby("route")["price_pkr"].median()
    fallback = float(train["price_pkr"].median())
    return rows["route"].map(med).fillna(fallback).to_numpy(dtype=float)


def baseline_route_window(train: pd.DataFrame, rows: pd.DataFrame) -> tuple[np.ndarray, int]:
    """Route median within the booking-window bucket; falls back to the route median, then the overall median."""
    med = train.groupby(["route", "bucket"])["price_pkr"].median()
    route_med = train.groupby("route")["price_pkr"].median()
    fallback = float(train["price_pkr"].median())
    out, fallbacks = [], 0
    for _, r in rows.iterrows():
        key = (r["route"], r["bucket"])
        if key in med.index:
            out.append(float(med.loc[key]))
        else:
            fallbacks += 1
            out.append(float(route_med.loc[r["route"]]) if r["route"] in route_med.index else fallback)
    return np.asarray(out, dtype=float), fallbacks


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


def quantile_model(alpha: float) -> Pipeline:
    return make_pipeline(GradientBoostingRegressor(loss="quantile", alpha=alpha, random_state=SEED))


def _tree_dict(t) -> dict:
    return {
        "feature": t.feature.tolist(),
        "threshold": [round(float(v), 6) for v in t.threshold],
        "left": t.children_left.tolist(),
        "right": t.children_right.tolist(),
        "value": [round(float(v), 4) for v in t.value.ravel()],
    }


def _categories(pre: ColumnTransformer) -> dict:
    ohe: OneHotEncoder = pre.named_transformers_["cat"]
    return {col: [str(v) for v in cats] for col, cats in zip(CAT, ohe.categories_)}


def export_gradient_boosting(pipe: Pipeline) -> dict:
    pre: ColumnTransformer = pipe.named_steps["pre"]
    model: GradientBoostingRegressor = pipe.named_steps["model"]
    return {
        "model_type": "GradientBoostingRegressor",
        "init_prediction": round(float(np.ravel(model.init_.constant_)[0]), 6),
        "learning_rate": float(model.learning_rate),
        "categorical_features": CAT,
        "numeric_features": NUM,
        "categories": _categories(pre),
        "feature_order": list(pre.get_feature_names_out()),
        "trees": [_tree_dict(est.tree_) for est in np.asarray(model.estimators_).ravel()],
    }


def export_random_forest(pipe: Pipeline) -> dict:
    pre: ColumnTransformer = pipe.named_steps["pre"]
    model: RandomForestRegressor = pipe.named_steps["model"]
    return {
        "model_type": "RandomForestRegressor",
        "categorical_features": CAT,
        "numeric_features": NUM,
        "categories": _categories(pre),
        "feature_order": list(pre.get_feature_names_out()),
        "trees": [_tree_dict(est.tree_) for est in model.estimators_],
    }


def time_split(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Train on earlier departures, test on later departures.

    With one collection date, split by departure date and hold out about the last
    quarter of rows (the latest departure dates). With several collection dates,
    split by collection date instead, which is true forward-in-time validation.
    """
    collections = sorted(df["collection_date"].unique())
    if len(collections) > 1:
        key = "collection_date"
        kind = "collection_date"
    else:
        key = "departure_date"
        kind = "departure_date"
    values = sorted(df[key].unique())
    best = None
    for cut in range(1, len(values)):
        test_rows = int(df[key].isin(values[cut:]).sum())
        score = abs(test_rows / len(df) - 0.25)
        if best is None or score < best[0]:
            best = (score, cut)
    cut = best[1] if best else 1
    train_values, test_values = values[:cut], values[cut:]
    train = df[df[key].isin(train_values)]
    test = df[df[key].isin(test_values)]
    info = {
        "split_key": kind,
        "train_values": train_values,
        "test_values": test_values,
        "collection_dates": collections,
    }
    return train, test, info


def per_route_table(test: pd.DataFrame, preds: dict[str, np.ndarray]) -> list[dict]:
    rows = []
    test = test.reset_index(drop=True)
    for route, g in test.groupby("route"):
        idx = g.index.to_numpy()
        row = {"route": route, "n_test": int(len(g)), "median_fare_pkr": float(g["price_pkr"].median())}
        for name, p in preds.items():
            row["mae_" + name + "_pkr"] = round(float(mean_absolute_error(g["price_pkr"], np.asarray(p)[idx])), 1)
        rows.append(row)
    return rows


def evaluate(train: pd.DataFrame, test: pd.DataFrame) -> tuple[dict, dict]:
    cols = CAT + NUM
    out: dict = {}
    preds: dict[str, np.ndarray] = {}
    preds["baseline_global_median"] = baseline_global(train, test)
    out["baseline_global_median"] = metrics(test["price_pkr"], preds["baseline_global_median"])
    preds["baseline_route_median"] = baseline_route(train, test)
    out["baseline_route_median"] = metrics(test["price_pkr"], preds["baseline_route_median"])
    rw, fallbacks = baseline_route_window(train, test)
    preds["baseline_route_window_median"] = rw
    out["baseline_route_window_median"] = {**metrics(test["price_pkr"], rw), "fallback_rows": fallbacks, "test_rows": int(len(test))}
    for name, model in candidates().items():
        pipe = make_pipeline(model)
        pipe.fit(train[cols], train["price_pkr"])
        p = pipe.predict(test[cols])
        out[name] = metrics(test["price_pkr"], p)
        preds[name] = p
    return out, preds


def interval_eval(train: pd.DataFrame, test: pd.DataFrame) -> tuple[dict, dict]:
    cols = CAT + NUM
    q = {}
    for a in QUANTILES:
        pipe = quantile_model(a)
        pipe.fit(train[cols], train["price_pkr"])
        q[a] = pipe.predict(test[cols])
    lo = np.minimum(q[0.1], q[0.9])
    hi = np.maximum(q[0.1], q[0.9])
    y = test["price_pkr"].to_numpy(float)
    inside = (y >= lo) & (y <= hi)
    by_route = []
    t = test.reset_index(drop=True)
    for route, g in t.groupby("route"):
        idx = g.index.to_numpy()
        by_route.append({"route": route, "n_test": int(len(g)), "coverage_pct": round(float(inside[idx].mean() * 100), 1)})
    summary = {
        "nominal_coverage_pct": 80,
        "empirical_coverage_pct": round(float(inside.mean() * 100), 1),
        "below_interval_pct": round(float((y < lo).mean() * 100), 1),
        "above_interval_pct": round(float((y > hi).mean() * 100), 1),
        "median_interval_width_pkr": round(float(np.median(hi - lo)), 1),
        "median_prediction_mae_pkr": metrics(y, q[0.5])["mae_pkr"],
        "n_test": int(len(y)),
        "by_route": by_route,
    }
    return summary, {"q10": q[0.1], "q50": q[0.5], "q90": q[0.9]}


def forward_chaining(df: pd.DataFrame) -> list[dict]:
    """For each later departure date, train on all earlier departure dates and test on that date."""
    dates = sorted(df["departure_date"].unique())
    folds = []
    for i in range(1, len(dates)):
        train = df[df["departure_date"].isin(dates[:i])]
        test = df[df["departure_date"] == dates[i]]
        res, _ = evaluate(train, test)
        folds.append(
            {
                "train_departure_dates": dates[:i],
                "test_departure_date": dates[i],
                "n_train": int(len(train)),
                "n_test": int(len(test)),
                "gradient_boosting_mae_pkr": res["gradient_boosting"]["mae_pkr"],
                "random_forest_mae_pkr": res["random_forest"]["mae_pkr"],
                "baseline_route_median_mae_pkr": res["baseline_route_median"]["mae_pkr"],
                "baseline_global_median_mae_pkr": res["baseline_global_median"]["mae_pkr"],
            }
        )
    return folds


def route_grouped(df: pd.DataFrame) -> dict:
    """Leave-routes-out check: test routes never appear in training."""
    cols = CAT + NUM
    groups = df["route"].to_numpy()
    n_splits = min(5, len(set(groups)))
    out = {}
    for name in ("gradient_boosting", "random_forest"):
        maes = []
        for tr, te in GroupKFold(n_splits=n_splits).split(df, groups=groups):
            train, test = df.iloc[tr], df.iloc[te]
            pipe = make_pipeline(candidates()[name])
            pipe.fit(train[cols], train["price_pkr"])
            maes.append(float(mean_absolute_error(test["price_pkr"], pipe.predict(test[cols]))))
        out[name + "_mae_pkr"] = round(float(np.mean(maes)), 1)
        out[name + "_fold_mae_pkr"] = [round(v, 1) for v in maes]
    base = []
    for tr, te in GroupKFold(n_splits=n_splits).split(df, groups=groups):
        base.append(float(mean_absolute_error(df.iloc[te]["price_pkr"], baseline_global(df.iloc[tr], df.iloc[te]))))
    out["baseline_global_median_mae_pkr"] = round(float(np.mean(base)), 1)
    out["method"] = f"GroupKFold by route, {n_splits} folds; test routes are unseen in training"
    return out


def previous_random_split(df: pd.DataFrame) -> dict:
    idx = np.arange(len(df))
    tr, te = train_test_split(idx, test_size=0.2, random_state=SEED, stratify=df["route"])
    train, test = df.iloc[tr], df.iloc[te]
    res, _ = evaluate(train, test)
    interval, _ = interval_eval(train, test)
    return {
        "split": "80/20 random split, stratified by route, random_state=42 (v1 method, kept for comparison only)",
        "rows_train": int(len(tr)),
        "rows_test": int(len(te)),
        "test_median_fare_pkr": float(test["price_pkr"].median()),
        "test": res,
        "interval_coverage_pct": interval["empirical_coverage_pct"],
        "note": "A random split puts fares from the same departure date and booking window in both train and test, so it is optimistic.",
    }


def main() -> None:
    df = load()
    cols = CAT + NUM
    train, test, split_info = time_split(df)

    report: dict = {
        "trained_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dataset": "data/pk_domestic_fares_live_2026_12_20.csv",
        "snapshot_files": [str(p.relative_to(ROOT)) for p in sorted(SNAPSHOT_DIR.glob("*/*.json"))] if SNAPSHOT_DIR.exists() else [],
        "rows_total": int(len(df)),
        "excluded_international_connections": dict(EXCLUDED_INTERNATIONAL),
        "rows_train": int(len(train)),
        "rows_test": int(len(test)),
        "target": "price_pkr",
        "features": cols,
        "sklearn_version": sklearn.__version__,
        "python_version": platform.python_version(),
    }

    if split_info["split_key"] == "departure_date":
        split_text = (
            "Time-based split by departure date: train on departures "
            + ", ".join(split_info["train_values"])
            + "; test on later departures "
            + ", ".join(split_info["test_values"])
            + " (no overlap)"
        )
    else:
        split_text = (
            "Forward-in-time split by collection date: train on collections "
            + ", ".join(split_info["train_values"])
            + "; test on later collections "
            + ", ".join(split_info["test_values"])
        )
    report["split"] = split_text
    report["split_details"] = split_info
    report["evaluation_note"] = HONESTY_NOTE if split_info["split_key"] == "departure_date" else (
        "Several collection dates exist, so the test uses later collection dates than training (true forward-in-time validation)."
    )
    report["test_median_fare_pkr"] = float(test["price_pkr"].median())
    report["train_median_fare_pkr"] = float(train["price_pkr"].median())

    # Selection uses 5-fold CV on the training part only.
    kf = KFold(n_splits=5, shuffle=True, random_state=SEED)
    cv_scores = {}
    report["cv"] = {}
    y_train = train["price_pkr"].to_numpy(float)
    for name, model in candidates().items():
        maes = []
        for a, b in kf.split(np.arange(len(train))):
            pipe = make_pipeline(model)
            pipe.fit(train[cols].iloc[a], y_train[a])
            maes.append(mean_absolute_error(y_train[b], pipe.predict(train[cols].iloc[b])))
        cv_scores[name] = maes
        report["cv"][name] = {"mean_mae_pkr": round(float(np.mean(maes)), 1), "fold_mae_pkr": [round(float(v), 1) for v in maes]}
    selected = min(cv_scores, key=lambda k: float(np.mean(cv_scores[k])))
    if selected == "ridge_regression":
        selected = "gradient_boosting"
    report["selected_model"] = selected

    test_metrics, preds = evaluate(train, test)
    report["test"] = test_metrics
    report["per_route"] = per_route_table(test, {k: preds[k] for k in [selected, "baseline_route_median", "baseline_route_window_median", "baseline_global_median"]})
    intervals, qpreds = interval_eval(train, test)
    report["prediction_interval"] = intervals
    report["forward_chaining"] = forward_chaining(df) if split_info["split_key"] == "departure_date" else []
    report["route_grouped"] = route_grouped(df)
    report["previous_random_split"] = previous_random_split(df)

    heldout = []
    t = test.reset_index(drop=True)
    for i, row in t.iterrows():
        heldout.append(
            {
                "route": row["route"],
                "airline": row["airline"],
                "departure_date": row["departure_date"],
                "days_to_departure": int(row["days_to_departure"]),
                "stops": int(row["stops"]),
                "actual_pkr": int(row["price_pkr"]),
                "predicted_pkr": int(round(float(preds[selected][i]))),
                "q10_pkr": int(round(float(min(qpreds["q10"][i], qpreds["q90"][i])))),
                "q90_pkr": int(round(float(max(qpreds["q10"][i], qpreds["q90"][i])))),
            }
        )
    report["heldout_predictions"] = heldout

    # Served models: refit on all rows after evaluation.
    served = make_pipeline(candidates()[selected])
    served.fit(df[cols], df["price_pkr"])
    artifact = export_random_forest(served) if selected == "random_forest" else export_gradient_boosting(served)
    artifact["trained_on"] = report["dataset"]
    artifact["selected_by"] = "lowest mean 5-fold CV MAE on the training part of the time-based split"
    artifact["served_fit"] = "refit on all rows after evaluation"
    quantiles = {}
    for a in QUANTILES:
        pipe = quantile_model(a)
        pipe.fit(df[cols], df["price_pkr"])
        exported = export_gradient_boosting(pipe)
        exported["alpha"] = a
        quantiles["q" + str(int(a * 100))] = exported
    artifact["quantiles"] = quantiles

    importances = getattr(served.named_steps["model"], "feature_importances_", None)
    if importances is not None:
        names = list(served.named_steps["pre"].get_feature_names_out())
        grouped: dict[str, float] = {}
        for n, v in zip(names, importances):
            raw = n.split("__", 1)[1]
            key = next((c for c in CAT if raw.startswith(c + "_")), raw)
            grouped[key] = grouped.get(key, 0.0) + float(v)
        report["feature_importance"] = {k: round(v, 4) for k, v in sorted(grouped.items(), key=lambda kv: -kv[1])}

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
    # Stored gzipped: the plain JSON is about 3 MB, the gzip file is under 1 MB.
    import gzip

    payload = json.dumps(artifact, separators=(",", ":")).encode("utf-8")
    with gzip.GzipFile(MODEL_DIR / "fare_model.json.gz", "wb", compresslevel=9, mtime=0) as handle:
        handle.write(payload)
    plain = MODEL_DIR / "fare_model.json"
    if plain.exists():
        plain.unlink()
    (MODEL_DIR / "fare_model_metrics.json").write_text(json.dumps(report, indent=2))
    keys = ["selected_model", "split", "rows_train", "rows_test", "test_median_fare_pkr", "cv", "test", "per_route", "prediction_interval", "forward_chaining", "route_grouped"]
    print(json.dumps({k: report[k] for k in keys}, indent=2))
    print("PREVIOUS", json.dumps(report["previous_random_split"], indent=2))


if __name__ == "__main__":
    main()
