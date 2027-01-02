from __future__ import annotations

import copy
import threading
import time
from datetime import datetime, timezone

import httpx

from app.core.config import get_settings


class ProviderError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _minutes_from_text(value) -> int | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    return None


def normalize_serpapi(payload: dict, origin: str, destination: str, departure_date: str) -> list[dict]:
    retrieved = datetime.now(timezone.utc).isoformat()
    offers = []
    collections = []
    for key in ("best_flights", "other_flights"):
        block = payload.get(key) or []
        if isinstance(block, list):
            collections.extend(block)
    for idx, item in enumerate(collections, start=1):
        price = item.get("price")
        if not isinstance(price, (int, float)):
            continue
        flights = item.get("flights") or []
        if not flights:
            continue
        first = flights[0]
        last = flights[-1]
        airline = first.get("airline") or "Unknown"
        dep_time = ((first.get("departure_airport") or {}).get("time") or "")[-5:]
        arr_raw = (last.get("arrival_airport") or {}).get("time") or ""
        arr_time = arr_raw[-5:] if arr_raw else ""
        stops = max(0, len(flights) - 1)
        duration = item.get("total_duration")
        if not isinstance(duration, (int, float)):
            duration = sum(int(f.get("duration") or 0) for f in flights)
        layover_bits = []
        for layover in item.get("layovers") or []:
            name = layover.get("id") or layover.get("name") or ""
            mins = layover.get("duration")
            if name and isinstance(mins, (int, float)):
                hours, minutes = divmod(int(mins), 60)
                layover_bits.append(f"{name}, {hours}h {minutes}m" if hours else f"{name}, {minutes}m")
            elif name:
                layover_bits.append(str(name))
        hours, minutes = divmod(int(duration), 60)
        booking_fields = {}
        if isinstance(item.get("booking_token"), str) and item.get("booking_token"):
            booking_fields["booking_token"] = item["booking_token"]
        metadata = payload.get("search_metadata") or {}
        if isinstance(metadata, dict) and isinstance(metadata.get("google_flights_url"), str):
            booking_fields["google_flights_url"] = metadata["google_flights_url"]
        if item.get("booking_options"):
            from app.services.booking import extract_booking_options
            booking_fields["live_booking_options"] = extract_booking_options(item)
        offers.append(
            {
                "offer_id": f"live-{origin}-{destination}-{departure_date}-{idx}-{int(price)}",
                "origin": origin,
                "destination": destination,
                "route": f"{origin}-{destination}",
                "departure_date": departure_date,
                "days_to_departure": None,
                "airline": airline,
                "airline_short": airline,
                "dep_time": dep_time,
                "arr_time": arr_time,
                "stops": stops,
                "layover_info": "; ".join(layover_bits) if layover_bits else None,
                "duration_minutes": int(duration),
                "duration_text": f"{hours}h {minutes}m" if hours else f"{minutes}m",
                "price_pkr": int(price),
                "currency": "PKR",
                "cabin": "economy",
                "source": "SerpApi Google Flights",
                "source_label": "SerpApi Google Flights live search",
                "retrieved_at": retrieved,
                "freshness_state": "NEW_FETCH",
                "provider": "serpapi",
                "journey_scope": "ONE_WAY",
                "passenger_count": 1,
                "amount_scope": "PER_TRAVELER",
                **booking_fields,
            }
        )
    return offers


# Live results are cached per route and date so repeated searches do not spend SerpApi credits.
# The cache lives in the function instance memory (best effort on serverless).
LIVE_CACHE_SECONDS = 6 * 3600
_live_cache: dict[tuple[str, str, str], tuple[float, dict]] = {}
_live_lock = threading.Lock()


def live_cache_hit(origin: str, destination: str, departure_date: str) -> bool:
    with _live_lock:
        cached = _live_cache.get((origin, destination, departure_date))
        return bool(cached and time.time() - cached[0] < LIVE_CACHE_SECONDS)


def clear_live_cache() -> None:
    with _live_lock:
        _live_cache.clear()


def search_live(origin: str, destination: str, departure_date: str) -> dict:
    key = (origin, destination, departure_date)
    with _live_lock:
        cached = _live_cache.get(key)
        if cached and time.time() - cached[0] < LIVE_CACHE_SECONDS:
            result = copy.deepcopy(cached[1])
            result["credits_spent"] = 0
            result["cached"] = True
            return result
    result = _search_live_uncached(origin, destination, departure_date)
    if result.get("offers"):
        with _live_lock:
            if len(_live_cache) >= 256:
                _live_cache.clear()
            _live_cache[key] = (time.time(), copy.deepcopy(result))
    return result


def _search_live_uncached(origin: str, destination: str, departure_date: str) -> dict:
    settings = get_settings()
    if not settings.live_fares_enabled:
        raise ProviderError("LIVE_DISABLED", "SERPAPI_API_KEY is not configured.")
    params = {
        "engine": "google_flights",
        "departure_id": origin,
        "arrival_id": destination,
        "outbound_date": departure_date,
        "type": 2,
        "adults": 1,
        "travel_class": 1,
        "currency": "PKR",
        "hl": "en",
        "gl": "pk",
        "api_key": settings.serpapi_api_key,
    }
    try:
        with httpx.Client(timeout=settings.serpapi_timeout_seconds) as client:
            response = client.get("https://serpapi.com/search.json", params=params)
            response.raise_for_status()
            payload = response.json()
    except httpx.TimeoutException as exc:
        raise ProviderError("PROVIDER_TIMEOUT", "SerpApi request timed out.") from exc
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status == 429:
            raise ProviderError("PROVIDER_QUOTA", "SerpApi rate limit or monthly quota reached.") from exc
        if status in (401, 403):
            raise ProviderError("PROVIDER_AUTH", "SerpApi did not accept the API key.") from exc
        raise ProviderError("PROVIDER_ERROR", "SerpApi request failed.") from exc
    except httpx.HTTPError as exc:
        raise ProviderError("PROVIDER_ERROR", "SerpApi request failed.") from exc
    except ValueError as exc:
        raise ProviderError("PROVIDER_ERROR", "SerpApi returned an unreadable response.") from exc

    if not isinstance(payload, dict):
        raise ProviderError("PROVIDER_ERROR", "SerpApi returned an unreadable response.")

    provider_error = str(payload.get("error") or "")
    if provider_error and "hasn't returned any results" not in provider_error:
        lowered = provider_error.lower()
        if "run out of searches" in lowered or "quota" in lowered or "limit" in lowered:
            raise ProviderError("PROVIDER_QUOTA", "The monthly SerpApi search quota is used up.")
        if "api key" in lowered or "unauthorized" in lowered:
            raise ProviderError("PROVIDER_AUTH", "SerpApi did not accept the API key.")
        raise ProviderError("PROVIDER_ERROR", "Flight provider returned an error.")

    offers = normalize_serpapi(payload, origin, destination, departure_date)
    from app.services.freshness import annotate_freshness, search_freshness

    offers = annotate_freshness(offers)
    result = {
        "mode": "live",
        "freshness_state": "NEW_FETCH",
        "provider": "serpapi",
        "origin": origin,
        "destination": destination,
        "route": f"{origin}-{destination}",
        "days_to_departure": None,
        "departure_date": departure_date,
        "requested_departure_date": departure_date,
        "currency": "PKR",
        "cabin": "economy",
        "passenger_count": 1,
        "journey_scope": "ONE_WAY",
        "source_label": "SerpApi Google Flights live search",
        "retrieved_at": offers[0]["retrieved_at"] if offers else datetime.now(timezone.utc).isoformat(),
        "credits_spent": 1,
        "offers": offers,
        "coverage": True,
        "warning": None if offers else "No results returned for these criteria.",
    }
    result["freshness"] = search_freshness(result)
    return result
