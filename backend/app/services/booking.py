from __future__ import annotations

import hashlib
import hmac
import ipaddress
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote, urlencode, urljoin, urlsplit

import httpx

from app.core.config import get_settings
from app.services.budget import BudgetExceeded, reserve_credits

PKT = timezone(timedelta(hours=5))

# Checked on 31 Dec 2026. Airblue's server answered with a Cloudflare challenge
# (403) to automated requests, but it is the airline's official, active site.
AIRLINE_SITES = {
    "piac": ("PIA", "https://www.piac.com.pk"),
    "pia": ("PIA", "https://www.piac.com.pk"),
    "pakistaninternationalairlines": ("PIA", "https://www.piac.com.pk"),
    "airblue": ("Airblue", "https://www.airblue.com"),
    "sereneair": ("SereneAir", "https://www.sereneair.com"),
    "airsial": ("Air Sial", "https://www.airsial.com"),
    "flyjinnah": ("Fly Jinnah", "https://www.flyjinnah.com"),
}


def today_pk() -> date:
    return datetime.now(PKT).date()


def safe_url(value) -> str | None:
    """Accept only public HTTPS links."""
    if not isinstance(value, str) or not value or len(value) > 12000:
        return None
    if any(c.isspace() or ord(c) < 32 for c in value) or "\\" in value:
        return None
    try:
        parts = urlsplit(value)
        host = (parts.hostname or "").lower()
        if parts.scheme != "https" or not host or parts.username or parts.password:
            return None
        if host == "localhost" or "." not in host or host.endswith((".local", ".internal")):
            return None
        try:
            if not ipaddress.ip_address(host).is_global:
                return None
        except ValueError:
            pass
        if "api_key=" in parts.query.lower():
            return None
    except ValueError:
        return None
    return value


def google_flights_link(origin: str, destination: str, departure_date: str) -> str:
    origin = origin.strip().upper()
    destination = destination.strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", origin) or not re.fullmatch(r"[A-Z]{3}", destination):
        raise ValueError("Origin and destination must be three-letter airport codes.")
    day = date.fromisoformat(departure_date).isoformat()
    q = f"Flights from {origin} to {destination} on {day}"
    return "https://www.google.com/travel/flights?" + urlencode({"q": q}, quote_via=quote)


def airline_site(airline: str | None) -> dict | None:
    key = re.sub(r"[^a-z]", "", (airline or "").lower())
    found = AIRLINE_SITES.get(key)
    return {"name": found[0], "url": found[1]} if found else None


def _google_url(value) -> str | None:
    url = safe_url(value)
    if not url:
        return None
    parts = urlsplit(url)
    if parts.hostname in {"www.google.com", "google.com"} and (
        parts.path == "/travel/flights" or parts.path.startswith("/travel/flights/")
    ):
        return url
    return None


def extract_booking_options(payload: dict) -> list[dict]:
    options = []
    for entry in payload.get("booking_options") or []:
        if not isinstance(entry, dict):
            continue
        # Separate tickets would need more than one purchase; ignore those here.
        if entry.get("separate_tickets"):
            continue
        seller = entry.get("together")
        if not isinstance(seller, dict):
            continue
        request = seller.get("booking_request") or {}
        if not isinstance(request, dict):
            continue
        url = safe_url(request.get("url"))
        if not url:
            continue
        post_data = request.get("post_data") or None
        if post_data is not None and not isinstance(post_data, str):
            continue
        price = seller.get("price")
        options.append(
            {
                "url": url,
                "post_data": post_data,
                "seller": seller.get("book_with") or "Google Flights",
                "price_pkr": price if isinstance(price, (int, float)) and not isinstance(price, bool) else None,
            }
        )
    options.sort(key=lambda o: (o["price_pkr"] is None, o["price_pkr"] or 0))
    return options


def _signature(token: str, origin: str, destination: str, departure_date: str) -> str:
    key = get_settings().serpapi_api_key.encode()
    message = "\n".join([token, origin, destination, departure_date]).encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def booking_for_offer(offer: dict) -> dict:
    origin = offer["origin"]
    destination = offer["destination"]
    day = offer["departure_date"]
    google = google_flights_link(origin, destination, day)
    airline = airline_site(offer.get("airline")) or airline_site(offer.get("airline_short"))
    live = offer.get("provider") == "serpapi"
    collected = str(offer.get("retrieved_at") or "")[:10]
    info = {
        "url": google,
        "kind": "google_flights",
        "google_flights_url": google,
        "airline": airline,
        "lookup_url": None,
        "direct_options": [],
        "price_label": (
            "Live price from Google Flights; the booking site may show a different final price."
            if live
            else f"Snapshot price from {collected}, the live price may differ."
        ),
        "past_departure": False,
        "upcoming_date": None,
        "upcoming_url": None,
    }
    today = today_pk()
    if date.fromisoformat(day) < today:
        upcoming = (today + timedelta(days=int(offer.get("days_to_departure") or 7))).isoformat()
        info.update(
            past_departure=True,
            upcoming_date=upcoming,
            upcoming_url=google_flights_link(origin, destination, upcoming),
        )

    if live:
        serp_google = _google_url(offer.get("google_flights_url"))
        if serp_google:
            info["google_flights_url"] = serp_google
            info["url"] = serp_google
            info["kind"] = "serpapi_google_flights"
        options = offer.get("live_booking_options") or []
        if options:
            # Direct links can be opened immediately. POST-based options are
            # resolved by the frontend through the saved option data.
            info["direct_options"] = options
            first = options[0]
            if not first.get("post_data"):
                info["url"] = first["url"]
                info["kind"] = "serpapi_booking"
        token = offer.get("booking_token")
        if token and get_settings().live_fares_enabled and info["kind"] != "serpapi_booking":
            params = {
                "token": token,
                "origin": origin,
                "destination": destination,
                "departure_date": day,
                "sig": _signature(token, origin, destination, day),
            }
            info["lookup_url"] = "/api/fares/booking?" + urlencode(params, quote_via=quote)
    return info


def with_booking(offer: dict) -> dict:
    return {**offer, "booking": booking_for_offer(offer)}


class BookingError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


_cache: dict[str, tuple[float, dict]] = {}
_lock = threading.RLock()


def resolve_post(option: dict) -> dict:
    """Send Google's booking POST unchanged and return the seller redirect if available."""
    if not option.get("post_data"):
        return {**option, "resolved": True}
    parts = urlsplit(option["url"])
    if parts.hostname not in {"www.google.com", "google.com"} or parts.path != "/travel/clk/f":
        return {**option, "resolved": False}
    try:
        with httpx.Client(timeout=5.0, follow_redirects=False) as client:
            response = client.post(
                option["url"],
                content=option["post_data"].encode(),
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
        location = response.headers.get("location")
        if response.status_code in (301, 302, 303, 307, 308) and location:
            target = safe_url(urljoin(option["url"], location))
            if target:
                return {**option, "url": target, "post_data": None, "resolved": True}
    except httpx.HTTPError:
        pass
    return {**option, "resolved": False}


def lookup_booking(token: str, origin: str, destination: str, departure_date: str, sig: str) -> dict:
    settings = get_settings()
    fallback = google_flights_link(origin, destination, departure_date)
    if not settings.live_fares_enabled:
        return {
            "url": fallback,
            "kind": "google_flights",
            "credits_spent": 0,
            "warning": "Live booking lookup is not configured.",
        }
    expected = _signature(token, origin, destination, departure_date)
    if not hmac.compare_digest(expected, sig or ""):
        raise BookingError(400, "Invalid booking token. Search again to get a new booking link.")

    # Serialize lookups so two clicks on the same ticket reuse the first result.
    with _lock:
        cached = _cache.get(expected)
        if cached and time.time() - cached[0] < 3600:
            return {**cached[1], "credits_spent": 0, "cached": True}
        try:
            reserve_credits(1, "google_flights_booking", f"{origin}-{destination}-{departure_date}")
        except BudgetExceeded as exc:
            return {"url": fallback, "kind": "google_flights", "credits_spent": 0, "warning": str(exc)}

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
            "booking_token": token,
            "api_key": settings.serpapi_api_key,
        }
        try:
            with httpx.Client(timeout=min(settings.serpapi_timeout_seconds, 20.0)) as client:
                response = client.get("https://serpapi.com/search.json", params=params)
                response.raise_for_status()
                payload = response.json()
            if not isinstance(payload, dict) or payload.get("error"):
                raise ValueError("provider error")
        except (httpx.HTTPError, ValueError):
            return {
                "url": fallback,
                "kind": "google_flights",
                "credits_spent": 1,
                "warning": "Booking lookup failed; opened Google Flights instead.",
            }

        google = _google_url((payload.get("search_metadata") or {}).get("google_flights_url")) or fallback
        options = extract_booking_options(payload)
        result = {"url": google, "kind": "serpapi_google_flights", "credits_spent": 1}
        if options:
            chosen = resolve_post(options[0])
            if chosen.get("resolved"):
                result = {
                    "url": chosen["url"],
                    "kind": "serpapi_booking",
                    "seller": chosen["seller"],
                    "price_pkr": chosen["price_pkr"],
                    "credits_spent": 1,
                }
        _cache[expected] = (time.time(), result)
        return result
