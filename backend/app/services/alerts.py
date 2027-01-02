from __future__ import annotations

import math
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.config import get_settings
from app.providers.serpapi import ProviderError, search_live
from app.providers.snapshot import COLLECTION_DATE, SNAPSHOT_WINDOWS, saved_departure_dates, search_snapshot
from app.services.airports import RouteValidationError, resolve_airport_token, validate_pk_route
from app.services.booking import today_pk, with_booking
from app.services.budget import BudgetExceeded, reserve_credits
from app.services.data_store import AIRLINE_DISPLAY
from app.services.alert_suggestions import suggest_ground
from app.services.ranking import cheapest

MAX_ALERTS = 10
MAX_LIVE_DAYS = 7
MAX_LIVE_CALLS = 7
LIVE_CACHE_SECONDS = 30 * 60
REQUEST_SECONDS = 20

_cache: dict[tuple[str, str, str], tuple[float, dict]] = {}
_lock = threading.RLock()


class PriceAlert(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str | None = Field(default=None, max_length=80)
    origin: str = Field(min_length=1, max_length=40)
    destination: str = Field(min_length=1, max_length=40)
    target_price_pkr: int = Field(gt=0, le=10_000_000)
    date_from: date | None = None
    date_to: date | None = None
    departure_date: date | None = None

    @field_validator("target_price_pkr", mode="before")
    @classmethod
    def whole_price(cls, value):
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("Target price must be a whole number of PKR.")
        return value

    @field_validator("date_from", "date_to", "departure_date", mode="before")
    @classmethod
    def iso_date(cls, value):
        if value is None or value == "":
            return None
        if isinstance(value, date) and not isinstance(value, datetime):
            return value
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError("Use a date in YYYY-MM-DD format.")
        return date.fromisoformat(value)

    @model_validator(mode="after")
    def check_dates(self):
        if self.departure_date:
            if self.date_from or self.date_to:
                raise ValueError("Choose either one departure date or a date range.")
            self.date_from = self.departure_date
            self.date_to = self.departure_date
        elif self.date_from and not self.date_to:
            self.date_to = self.date_from
        if self.date_from and self.date_to and self.date_to < self.date_from:
            raise ValueError("The end date must be on or after the start date.")
        return self


class AlertCheckRequest(BaseModel):
    alerts: list[PriceAlert] = Field(max_length=MAX_ALERTS)


def money(value: int) -> str:
    return f"PKR {value:,}"


def validate_alert(alert: PriceAlert) -> tuple[str, str]:
    origin = resolve_airport_token(alert.origin) or alert.origin.strip().upper()
    destination = resolve_airport_token(alert.destination) or alert.destination.strip().upper()
    validate_pk_route(origin, destination)
    return origin, destination


def _matches(day: str, alert: PriceAlert, today: date) -> bool:
    d = date.fromisoformat(day)
    return (
        d >= today
        and (alert.date_from is None or d >= alert.date_from)
        and (alert.date_to is None or d <= alert.date_to)
    )


def _live_days(alert: PriceAlert, today: date) -> list[str]:
    if alert.date_from:
        start = max(alert.date_from, today)
        end = alert.date_to or alert.date_from
    elif alert.date_to:
        start = today
        end = alert.date_to
    else:
        start = end = today + timedelta(days=7)
    if end < start:
        return []
    count = (end - start).days + 1
    if count > MAX_LIVE_DAYS:
        raise ProviderError(
            "LIVE_RANGE_TOO_LONG",
            f"Live alerts can check up to {MAX_LIVE_DAYS} days at a time. Choose one date or a shorter date range.",
        )
    return [(start + timedelta(days=i)).isoformat() for i in range(count)]


class _Checker:
    def __init__(self, live: bool):
        self.live = live
        self.local: dict[tuple[str, str, str], dict | Exception] = {}
        self.credits = 0
        self.started = time.monotonic()

    def get(self, origin: str, destination: str, day: str) -> dict:
        key = (origin, destination, day)
        if key not in self.local:
            try:
                self.local[key] = self._fetch(origin, destination, day)
            except (ProviderError, BudgetExceeded) as exc:
                self.local[key] = exc
        result = self.local[key]
        if isinstance(result, Exception):
            raise result
        return result

    def _fetch(self, origin: str, destination: str, day: str) -> dict:
        if not self.live:
            return search_snapshot(origin, destination, None, day)
        key = (origin, destination, day)
        now = time.monotonic()
        with _lock:
            cached = _cache.get(key)
            if cached and now - cached[0] < LIVE_CACHE_SECONDS:
                return cached[1]
        if self.credits >= MAX_LIVE_CALLS or now - self.started >= REQUEST_SECONDS:
            raise ProviderError(
                "LIVE_CHECK_LIMIT",
                "Too many live checks at once. Try again, or remove some alerts or shorten their date ranges.",
            )
        reserve_credits(1, "google_flights_alert", f"{origin}-{destination}-{day}")
        self.credits += 1
        result = search_live(origin, destination, day)
        with _lock:
            if len(_cache) >= 256:
                _cache.clear()
            _cache[key] = (time.monotonic(), result)
        return result


def check_alerts(alerts: list[PriceAlert], live: bool | None = None) -> dict:
    if live is None:
        live = get_settings().live_fares_enabled
    # Reject invalid routes before any provider call spends credits.
    routes: list[tuple[str, str]] = [validate_alert(alert) for alert in alerts]
    today = today_pk()
    checker = _Checker(bool(live))
    results = []
    snapshot_checker = _Checker(False)
    live_failed = False

    for index, (alert, (origin, destination)) in enumerate(zip(alerts, routes)):
        before = checker.credits
        offers: list[dict] = []
        checked: list[str] = []
        error = None
        try:
            days = (
                _live_days(alert, today)
                if live
                else [day for day in saved_departure_dates(origin, destination) if _matches(day, alert, today)]
            )
            for day in days:
                data = checker.get(origin, destination, day)
                checked.append(day)
                for offer in data.get("offers") or []:
                    price = offer.get("price_pkr")
                    if (
                        isinstance(price, (int, float))
                        and not isinstance(price, bool)
                        and math.isfinite(price)
                        and price > 0
                        and offer.get("currency", "PKR") == "PKR"
                        and offer.get("departure_date") == day
                        and _matches(day, alert, today)
                    ):
                        offers.append({**offer, "price_pkr": int(price)} if float(price).is_integer() else offer)
        except (ProviderError, BudgetExceeded) as exc:
            error = str(exc)
            if live and getattr(exc, "code", "") != "LIVE_RANGE_TOO_LONG":
                # Live check failed (quota, key, provider). Use saved fares instead of an error.
                offers = []
                checked = []
                try:
                    for day in [d for d in saved_departure_dates(origin, destination) if _matches(d, alert, today)]:
                        data = snapshot_checker.get(origin, destination, day)
                        checked.append(day)
                        for offer in data.get("offers") or []:
                            price = offer.get("price_pkr")
                            if (
                                isinstance(price, (int, float))
                                and not isinstance(price, bool)
                                and math.isfinite(price)
                                and price > 0
                                and offer.get("currency", "PKR") == "PKR"
                                and offer.get("departure_date") == day
                            ):
                                offers.append({**offer, "price_pkr": int(price)} if float(price).is_integer() else offer)
                    error = None
                    live_failed = True
                except Exception:
                    pass

        result = {
            "id": alert.id if alert.id is not None else str(index),
            "origin": origin,
            "destination": destination,
            "target_price_pkr": alert.target_price_pkr,
            "date_from": alert.date_from.isoformat() if alert.date_from else None,
            "date_to": alert.date_to.isoformat() if alert.date_to else None,
            "mode": "live" if live else "snapshot",
            "status": "no_fares",
            "message": "",
            "cheapest": None,
            "difference_pkr": None,
            "dates_checked": checked,
            "offers_checked": len(offers),
            "credits_spent": checker.credits - before,
            "cheaper_alternatives": None,
            "notification_text": None,
            "source_label": (
                "SerpApi Google Flights live search"
                if live
                else (
                    "; ".join(sorted({o.get("source_label") or "" for o in offers} - {""}))
                    or f"Saved fares from {COLLECTION_DATE} PKT"
                )
            ),
        }
        if error:
            result.update(status="error", message=f"Could not check this alert: {error}")
        elif not offers:
            if live:
                message = "No fares found for this route and the selected upcoming dates."
            else:
                message = (
                    "No saved fares for this route and the selected upcoming dates. "
                    "Saved snapshots cover only selected routes and dates; FareRadar does not estimate other prices."
                )
            result["message"] = message
        else:
            low = with_booking(cheapest(offers))
            price = low["price_pkr"]
            airline = AIRLINE_DISPLAY.get(low.get("airline"), low.get("airline") or low.get("airline_short") or "Unknown")
            target = alert.target_price_pkr
            result["cheapest"] = low
            result["difference_pkr"] = price - target
            if price < target:
                result.update(
                    status="below_target",
                    message=f"Below target now: {money(price)} on {airline}, {low['departure_date']}",
                )
            elif price == target:
                result.update(
                    status="watching",
                    message=f"Watching: cheapest is {money(price)}, the same as your target. The alert triggers only below your target.",
                )
            else:
                result.update(
                    status="watching",
                    message=f"Watching: cheapest is {money(price)}, {money(price - target)} above your target",
                )
        if result["status"] == "watching" and result["cheapest"] and result["cheapest"]["price_pkr"] > alert.target_price_pkr:
            suggestion = suggest_ground(origin, destination, alert.target_price_pkr)
            result["cheaper_alternatives"] = suggestion
            if suggestion["status"] == "within_budget":
                first = suggestion["options"][0]
                result["notification_text"] = (
                    f"{result['message']}. {suggestion['message']} "
                    f"Bus and train fares collected {first['collected_on']}."
                )
        if offers:
            from app.services.freshness import freshness_for

            info = freshness_for(result["cheapest"] or offers[0])
            result["freshness_line"] = info["freshness_line"]
            result["fare_state"] = info["fare_state"]
            if not live:
                result["source_label"] = "; ".join(sorted({o.get("source_label") or "" for o in offers} - {""})) or result["source_label"]
        if result["notification_text"] is None and result["status"] == "below_target":
            result["notification_text"] = result["message"]
        results.append(result)

    if live_failed:
        for result in results:
            if result.get("mode") == "live":
                result["mode"] = "snapshot"
                result["live_fallback"] = True
                result["message"] = (result.get("message") or "") + " Live fares were not available, so this uses the last verified saved fares. Check the live price before paying."
    return {
        "mode": "snapshot" if live_failed else ("live" if live else "snapshot"),
        "live_fallback": live_failed,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "credits_spent": checker.credits,
        "results": results,
    }
