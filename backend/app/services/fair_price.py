from __future__ import annotations

from datetime import date

from app.services.booking import today_pk
from app.services.fare_model import predict_fare

MAE_PKR = 4775
SITE_URL = "https://fareradar-pakistan.vercel.app"


def _days_until(departure_date: str, today: date) -> int:
    target = date.fromisoformat(departure_date)
    return max(0, (target - today).days)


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
    paid = int(round(float(price_paid)))
    diff = paid - fair
    if diff < -MAE_PKR:
        verdict = "good_deal"
        label = f"Good deal: PKR {abs(diff):,} below fair price"
    elif diff > MAE_PKR:
        verdict = "overpriced"
        label = f"Overpriced: PKR {diff:,} above fair price"
    else:
        verdict = "fair"
        label = "Fair"
    return {
        "route": route,
        "origin": origin.upper(),
        "destination": destination.upper(),
        "airline": airline,
        "departure_date": departure_date,
        "days_to_departure": days,
        "price_paid_pkr": paid,
        "fair_price_pkr": fair,
        "difference_pkr": diff,
        "verdict": verdict,
        "label": label,
        "mae_pkr": MAE_PKR,
        "model": prediction.get("model"),
        "notes": prediction.get("notes") or [],
        "estimate_note": "This is a model estimate, not a live quote. The model's typical error (MAE) is ±PKR 4,775.",
        "site_url": SITE_URL,
    }
