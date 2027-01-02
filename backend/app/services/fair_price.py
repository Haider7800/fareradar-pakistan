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
    if paid < low:
        verdict = "good_deal"
        label = f"Good deal: below the fair range. {range_text}; {pct_text}."
    elif paid > high:
        verdict = "overpriced"
        label = f"Above the fair range. {range_text}; {pct_text}."
    else:
        verdict = "fair"
        label = f"Inside the fair range. {range_text}; {pct_text}."
    coverage_text, coverage = _coverage_note()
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
        "estimate_note": "This is a model estimate, not a live quote. The fair range is the model's 10th to 90th percentile prediction." + coverage_text,
        "site_url": SITE_URL,
    }
