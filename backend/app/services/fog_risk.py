from __future__ import annotations

import threading
import time
from datetime import date, datetime, timedelta

import httpx

from app.services.booking import today_pk
from app.services.data_store import airport_index
from app.services.ground import GroundRouteError, search_ground

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
AIR_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
FORECAST_DAYS = 16
AIR_DAYS = 7
CACHE_SECONDS = 30 * 60
TIMEOUT = 8.0

THRESHOLDS = {
    "visibility_high_below_m": 1000,
    "visibility_medium_below_m": 3000,
    "fog_codes": [45, 48],
    "pm25_high_at_least": 150,
    "pm25_medium_at_least": 75,
}

_cache: dict[tuple, tuple[float, dict]] = {}
_lock = threading.Lock()

DISCLAIMER = (
    "Weather risk indicator from the Open-Meteo forecast. It is not a cancellation or delay prediction. "
    "Airlines and the Pakistan Meteorological Department decide actual operations."
)


def clear_cache() -> None:
    with _lock:
        _cache.clear()


def _fetch(url: str, params: dict) -> dict:
    key = (url, tuple(sorted(params.items())))
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < CACHE_SECONDS:
            return hit[1]
    response = httpx.get(url, params=params, timeout=TIMEOUT)
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict) or "hourly" not in data:
        raise ValueError("Unexpected weather response")
    with _lock:
        if len(_cache) > 200:
            _cache.clear()
        _cache[key] = (time.monotonic(), data)
    return data


def _airport(code: str) -> dict | None:
    return airport_index().get(code.upper())


def _hour_index(times: list[str], day: str, hour: int) -> int | None:
    target = f"{day}T{hour:02d}:00"
    try:
        return times.index(target)
    except ValueError:
        return None


def _level_for_point(visibility, code, humidity, pm25) -> tuple[str, list[str]]:
    reasons = []
    level = "low"
    if visibility is not None and visibility < THRESHOLDS["visibility_high_below_m"]:
        level = "high"
        reasons.append(f"visibility {int(visibility):,} m (below 1,000 m)")
    if code in THRESHOLDS["fog_codes"]:
        level = "high"
        reasons.append("forecast weather code shows fog")
    if pm25 is not None and pm25 >= THRESHOLDS["pm25_high_at_least"]:
        level = "high"
        reasons.append(f"PM2.5 {pm25:.0f} µg/m³ (150 or more)")
    if level != "high":
        if visibility is not None and visibility < THRESHOLDS["visibility_medium_below_m"]:
            level = "medium"
            reasons.append(f"visibility {int(visibility):,} m (below 3,000 m)")
        if pm25 is not None and pm25 >= THRESHOLDS["pm25_medium_at_least"]:
            level = "medium"
            reasons.append(f"PM2.5 {pm25:.0f} µg/m³ (75 or more)")
    if not reasons:
        bits = []
        if visibility is not None:
            bits.append(f"visibility {int(visibility):,} m")
        if pm25 is not None:
            bits.append(f"PM2.5 {pm25:.0f} µg/m³")
        reasons.append(", ".join(bits) if bits else "no fog signal in the forecast")
    return level, reasons


RANK = {"low": 0, "medium": 1, "high": 2}


def airport_hour(code: str, day: str, hour: int) -> dict:
    airport = _airport(code)
    base = {"airport": code.upper(), "date": day, "hour": hour}
    if not airport:
        return {**base, "status": "unknown_airport", "message": "Airport coordinates are not available."}
    today = today_pk()
    target = date.fromisoformat(day)
    if target < today:
        return {**base, "status": "past", "message": "This date has passed, so there is no forecast."}
    if target > today + timedelta(days=FORECAST_DAYS - 1):
        return {**base, "status": "not_available_yet", "message": "Forecast not available yet"}
    params = {
        "latitude": airport["latitude"],
        "longitude": airport["longitude"],
        "hourly": "visibility,weather_code,relative_humidity_2m",
        "timezone": "Asia/Karachi",
        "forecast_days": FORECAST_DAYS,
    }
    try:
        weather = _fetch(FORECAST_URL, params)
    except Exception:
        return {**base, "status": "unavailable", "message": "Weather data is unavailable right now. Try again later."}
    hourly = weather["hourly"]
    idx = _hour_index(hourly.get("time") or [], day, hour)
    if idx is None:
        return {**base, "status": "not_available_yet", "message": "Forecast not available yet"}
    visibility = (hourly.get("visibility") or [None])[idx] if idx < len(hourly.get("visibility") or []) else None
    code = (hourly.get("weather_code") or [None])[idx] if idx < len(hourly.get("weather_code") or []) else None
    humidity = (hourly.get("relative_humidity_2m") or [None])[idx] if idx < len(hourly.get("relative_humidity_2m") or []) else None

    pm25 = None
    pm_note = None
    if target <= today + timedelta(days=AIR_DAYS - 1):
        try:
            air = _fetch(AIR_URL, {
                "latitude": airport["latitude"],
                "longitude": airport["longitude"],
                "hourly": "pm2_5",
                "timezone": "Asia/Karachi",
                "forecast_days": AIR_DAYS,
            })
            ah = air["hourly"]
            ai = _hour_index(ah.get("time") or [], day, hour)
            if ai is not None and ai < len(ah.get("pm2_5") or []):
                pm25 = ah["pm2_5"][ai]
        except Exception:
            pm_note = "PM2.5 forecast unavailable; risk uses visibility and fog codes only."
    else:
        pm_note = "PM2.5 forecast covers about 7 days, so smog is not included for this date."

    level, reasons = _level_for_point(visibility, code, humidity, pm25)
    return {
        **base,
        "status": "ok",
        "airport_name": airport.get("name"),
        "city": airport.get("municipality"),
        "level": level,
        "visibility_m": visibility,
        "weather_code": code,
        "humidity_pct": humidity,
        "pm2_5": pm25,
        "pm25_note": pm_note,
        "reasons": reasons,
    }


def _parse_hour(value: str | None) -> int | None:
    if not value:
        return None
    text = str(value).strip()
    try:
        return int(text.split(":")[0])
    except (TypeError, ValueError):
        return None


def flight_risk(origin: str, destination: str, day: str, dep_time: str | None, arr_time: str | None = None) -> dict:
    hour = _parse_hour(dep_time)
    if hour is None:
        hour = 8
        hour_note = "Departure time was not given, so 08:00 PKT was used."
    else:
        hour_note = None
    dep = airport_hour(origin, day, hour)
    points = [dep]
    arr_hour = _parse_hour(arr_time)
    if arr_hour is not None:
        arr_day = day
        if hour is not None and arr_hour < hour:
            arr_day = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
        points.append(airport_hour(destination, arr_day, arr_hour))

    statuses = [p["status"] for p in points]
    if "unavailable" in statuses and not any(s == "ok" for s in statuses):
        status, level, label = "unavailable", None, "Weather data unavailable"
    elif all(s in ("not_available_yet", "past") for s in statuses):
        status, level, label = "not_available_yet", None, "Forecast not available yet"
    elif not any(s == "ok" for s in statuses):
        status, level, label = statuses[0], None, points[0].get("message") or "Forecast not available yet"
    else:
        ok = [p for p in points if p["status"] == "ok"]
        level = max((p["level"] for p in ok), key=lambda x: RANK[x])
        status, label = "ok", level.capitalize()
    return {
        "origin": origin.upper(),
        "destination": destination.upper(),
        "departure_date": day,
        "departure_time": dep_time,
        "status": status,
        "level": level,
        "label": label,
        "hour_note": hour_note,
        "points": points,
        "disclaimer": DISCLAIMER,
        "source": "Open-Meteo forecast and air-quality APIs (CC BY 4.0)",
        "source_url": "https://open-meteo.com/",
    }


def _train_alternative(origin: str, destination: str) -> dict | None:
    try:
        found = search_ground("train", origin, destination, "cheapest")
    except GroundRouteError:
        return None
    priced = [s for s in found["services"] if s.get("lowest_fare_pkr") is not None]
    if not priced:
        return None
    s = priced[0]
    name = s["service_name"] + (f" {s['service_number']}" if s.get("service_number") else "")
    return {
        "mode": "train",
        "name": name,
        "operator": s["operator"],
        "fare_pkr": s["lowest_fare_pkr"],
        "class": s.get("lowest_fare_class"),
        "duration_text": s.get("duration_text"),
        "departure_time": s.get("departure_time"),
        "booking_url": s["booking_url"],
        "source_url": s["source_url"],
        "collected_on": s["collected_on"],
    }


def safer_alternatives(offer: dict, same_day: list[dict]) -> dict | None:
    later = []
    dep = offer.get("dep_time") or ""
    for other in same_day:
        if other is offer:
            continue
        if (other.get("dep_time") or "") <= dep:
            continue
        if other.get("departure_date") != offer.get("departure_date"):
            continue
        if other.get("destination") != offer.get("destination") or other.get("origin") != offer.get("origin"):
            continue
        risk = other.get("fog_risk") or {}
        if risk.get("status") == "ok" and RANK.get(risk.get("level"), 9) < RANK["high"]:
            later.append({
                "mode": "flight",
                "airline": other.get("airline"),
                "departure_time": other.get("dep_time"),
                "price_pkr": other.get("price_pkr"),
                "level": risk.get("level"),
                "label": risk.get("label"),
            })
    later.sort(key=lambda x: (RANK.get(x["level"], 9), x["departure_time"] or ""))
    train = _train_alternative(offer["origin"], offer["destination"])
    if not later and not train:
        return None
    return {"later_flights": later[:3], "train": train}


def annotate_offers(offers: list[dict]) -> list[dict]:
    out = []
    for offer in offers:
        risk = flight_risk(
            offer.get("origin") or "",
            offer.get("destination") or "",
            offer.get("departure_date") or "",
            offer.get("dep_time"),
            offer.get("arr_time"),
        )
        out.append({**offer, "fog_risk": risk})
    for offer in out:
        if offer["fog_risk"].get("level") == "high":
            offer["fog_risk"]["alternatives"] = safer_alternatives(offer, out)
    return out
