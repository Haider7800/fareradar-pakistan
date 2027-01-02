from __future__ import annotations

from datetime import date

from app.services.booking import today_pk
from app.services.fare_model import load_metrics, ordinal, percentile_of_price, predict_fare

SITE_URL = "https://fareradar-pakistan.vercel.app"


def _days_until(departure_date: str, today: date) -> int:
    target = date.fromisoformat(departure_date)
    return max(0, (target - today).days)


def _coverage_note() -> tuple[str, float | None]:
    try:
        interval = load_metrics().get("prediction_interval") or {}
    except Exception:
        interval = {}
    coverage = interval.get("empirical_coverage_pct")
    if coverage is None:
        return "", None
    return (
        f" On later departure dates held out for testing, only {coverage}% of real fares fell inside this 80% range, "
        "because fares 28 days out were lower than the earlier dates the model learned from. Treat the range as a rough guide.",
        coverage,
    )


def _route_window_median(route: str, days: int) -> tuple[int | None, int | None]:
    """Median saved fare for the route in the booking window nearest to the requested days."""
    try:
        from statistics import median as _median

        from app.providers.snapshot import latest_fares, nearest_window, route_windows

        origin, destination = route.split("-")
        windows = route_windows(origin, destination)
        window, _ = nearest_window(days, None, windows)
        prices = [
            float(r["price_pkr"]) for r in latest_fares()
            if r["route"] == route and int(r["days_to_departure"]) == int(window)
        ]
        if not prices:
            return None, None
        return int(round(_median(prices))), int(window)
    except Exception:
        return None, None


def fair_price_verdict(
    origin: str,
    destination: str,
    airline: str,
    departure_date: str,
    price_paid: float,
    stops: int = 0,
    duration_minutes: float | None = None,
    dep_hour: float = 12.0,
) -> dict:
    route = f"{origin.upper()}-{destination.upper()}"
    days = _days_until(departure_date, today_pk())
    prediction = predict_fare(
        route,
        airline,
        days,
        stops=stops,
        duration_minutes=duration_minutes,
        dep_hour=dep_hour,
    )
    fair = int(prediction["predicted_fare_pkr"])
    low = int(prediction.get("fair_low_pkr", fair))
    median = int(prediction.get("fair_median_pkr", fair))
    high = int(prediction.get("fair_high_pkr", fair))
    paid = int(round(float(price_paid)))
    diff = paid - median
    percentile = percentile_of_price(paid, low, median, high)
    range_text = f"Fair range PKR {low:,}-{high:,} (80% interval)"
    pct_text = f"your price is at about the {ordinal(percentile)} percentile"
    verdict = "experimental"
    label = f"Experimental estimate: PKR {low:,}-{high:,}."
    coverage_text, coverage = _coverage_note()
    evidence = "not_enough_evidence"
    typical_error = None
    baseline_error = None
    try:
        metrics = load_metrics()
        typical_error = (metrics.get("test") or {}).get(metrics.get("selected_model"), {}).get("mae_pkr")
        for row in metrics.get("per_route") or []:
            if row.get("route") == route:
                model_mae = row.get("mae_" + str(metrics.get("selected_model")) + "_pkr")
                baseline_error = row.get("mae_baseline_route_window_median_pkr")
                if model_mae is not None and baseline_error is not None and model_mae < baseline_error:
                    evidence = "model_beats_baseline"
                typical_error = model_mae if model_mae is not None else typical_error
    except Exception:
        pass
    estimate_source = "model"
    baseline_median = None
    baseline_window = None
    if evidence != "model_beats_baseline":
        baseline_median, baseline_window = _route_window_median(route, days)
        if baseline_median is not None:
            estimate_source = "route_window_baseline"
            median = baseline_median
            low = high = baseline_median
            label = (
                f"Experimental estimate: PKR {median:,}, the median saved fare for this route "
                f"about {baseline_window} days before departure. The model did not beat this simple estimate in testing, so it is used instead."
            )
            typical_error = baseline_error if baseline_error is not None else typical_error
        else:
            estimate_source = "none"
            label = "Not enough evidence: on this route the model did not beat the simple route and booking-window median in testing, and there are no saved fares to use instead."
    quality = ""
    if coverage is not None:
        quality += f" Measured coverage of this range on later fares: {coverage}%."
    if typical_error is not None:
        quality += f" Typical error on this route in testing: about PKR {round(typical_error):,}."
    return {
        "route": route,
        "origin": origin.upper(),
        "destination": destination.upper(),
        "airline": airline,
        "departure_date": departure_date,
        "days_to_departure": days,
        "price_paid_pkr": paid,
        "fair_price_pkr": median,
        "fair_low_pkr": low,
        "fair_high_pkr": high,
        "percentile": percentile,
        "range_text": range_text,
        "difference_pkr": diff,
        "verdict": verdict,
        "label": label,
        "interval_coverage_pct": coverage,
        "model": prediction.get("model"),
        "notes": prediction.get("notes") or [],
        "evidence": evidence,
        "typical_error_pkr": typical_error,
        "baseline_error_pkr": baseline_error,
        "estimate_source": estimate_source,
        "baseline_median_pkr": baseline_median,
        "estimate_note": "Experimental estimate, not a live quote." + quality,
        "site_url": SITE_URL,
    }
