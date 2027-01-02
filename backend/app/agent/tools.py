from __future__ import annotations

import json

from langchain.tools import tool

from app.agent.context import get_runtime, record_step
from app.agent.explainer import build_explanation
from app.core.config import get_settings
from app.providers.serpapi import ProviderError, search_live
from app.providers.snapshot import search_snapshot
from app.services.airports import RouteValidationError, validate_pk_route
from app.services.analytics import airline_spread, nonstop_premium
from app.services.budget import BudgetExceeded, check_budget, reserve_credits
from app.services.ranking import (
    apply_filters,
    cheapest,
    fastest,
    mark_pareto,
    pareto_frontier,
    score_best_value,
    value_of_time,
)
from app.services.surge import route_surge_curve
from app.services.fare_history import fare_history
from app.services.booking import with_booking, today_pk
from app.services.fare_model import load_metrics,  ModelUnavailable, model_summary, predict_fare


def _dump(payload: dict) -> str:
    return json.dumps(payload, default=str)


@tool
def validate_pk_route_tool(origin: str, destination: str) -> str:
    """Validate that both endpoints are scheduled Pakistani airports. Spends zero API credits."""
    runtime = get_runtime()
    try:
        result = validate_pk_route(origin, destination)
        runtime.validation = result
        record_step("validate_pk_route", {"origin": origin, "destination": destination}, result)
        return _dump(result)
    except RouteValidationError as exc:
        runtime.error = {"code": exc.code, "message": exc.message, "details": exc.details, "credits_spent": 0}
        record_step(
            "validate_pk_route",
            {"origin": origin, "destination": destination},
            runtime.error,
            status="rejected",
        )
        return _dump(runtime.error)


@tool
def check_api_budget_tool(credits_needed: int = 0) -> str:
    """Check the atomic SerpApi credit budget before any live provider call."""
    runtime = get_runtime()
    if runtime.error:
        output = {"allowed": False, "skipped": True, "reason": "Validation already failed; zero credits spent.", "credits_spent": 0}
        runtime.budget = output
        record_step("check_api_budget", {"credits_needed": credits_needed}, output, status="skipped")
        return _dump(output)
    settings = get_settings()
    live = bool(runtime.prefer_live and settings.live_fares_enabled)
    needed = 1 if live else 0
    decision = check_budget(needed)
    runtime.budget = decision
    record_step("check_api_budget", {"credits_needed": needed, "live": live}, decision, status="ok" if decision["allowed"] else "blocked")
    return _dump(decision)


@tool
def search_domestic_fares_tool(origin: str, destination: str, days_to_departure: int = 7, departure_date: str = "") -> str:
    """Search Pakistan domestic fares from the live snapshot or SerpApi. Never invents prices."""
    runtime = get_runtime()
    if runtime.error:
        output = {"offers": [], "skipped": True, "reason": runtime.error["message"], "credits_spent": 0}
        record_step("search_domestic_fares", {"origin": origin, "destination": destination}, output, status="skipped")
        return _dump(output)
    settings_for_budget = get_settings()
    budget_blocked = bool(runtime.budget and not runtime.budget.get("allowed", True))
    live_budget_fallback = budget_blocked and bool(runtime.prefer_live and settings_for_budget.live_fares_enabled)
    if budget_blocked and not live_budget_fallback:
        output = {"offers": [], "skipped": True, "reason": runtime.budget.get("reason"), "credits_spent": 0}
        runtime.error = {"code": "PROVIDER_QUOTA", "message": runtime.budget.get("reason"), "credits_spent": 0}
        record_step("search_domestic_fares", {"origin": origin, "destination": destination}, output, status="blocked")
        return _dump(output)

    settings = get_settings()
    live = bool(runtime.prefer_live and settings.live_fares_enabled) and not live_budget_fallback
    parsed = runtime.parsed
    try:
        if live_budget_fallback:
            raise BudgetExceeded(runtime.budget.get("reason") or "Live search budget reached.", runtime.budget)
        if live:
            date = departure_date or parsed.get("departure_date") or ""
            if not date:
                # Live searches without a date look the chosen number of days ahead.
                from datetime import timedelta

                date = (today_pk() + timedelta(days=days_to_departure)).isoformat()
            from app.providers.serpapi import live_cache_hit

            cached = live_cache_hit(origin, destination, date)
            if not cached:
                reserve_credits(1, "google_flights", f"{origin}-{destination}-{date}")
            result = search_live(origin, destination, date)
            if not cached and not result.get("cached"):
                runtime.credits_spent += 1
        else:
            reserve_credits(0, "snapshot_search", f"{origin}-{destination}")
            result = search_snapshot(origin, destination, days_to_departure, departure_date or None)
    except (BudgetExceeded, ProviderError) as exc:
        if not (live or live_budget_fallback):
            code = "PROVIDER_QUOTA" if isinstance(exc, BudgetExceeded) else exc.code
            runtime.error = {"code": code, "message": str(exc), "credits_spent": runtime.credits_spent}
            record_step("search_domestic_fares", {"origin": origin, "destination": destination}, runtime.error, status="error")
            return _dump(runtime.error)
        # Live failed (quota, key, timeout, provider error): show the last verified saved snapshot instead of nothing.
        code = "PROVIDER_QUOTA" if isinstance(exc, BudgetExceeded) else exc.code
        reason, reason_ur = {
            "PROVIDER_QUOTA": ("the live search limit is reached", "live search ki limit poori ho gayi hai"),
            "PROVIDER_AUTH": ("the live fare service did not accept its key", "live fare service ne apni key qubool nahi ki"),
            "PROVIDER_TIMEOUT": ("the live fare service took too long", "live fare service ne bohat waqt liya"),
        }.get(code, ("the live fare service failed", "live fare service mein masla aaya"))
        try:
            result = search_snapshot(origin, destination, days_to_departure, departure_date or None)
        except Exception:
            runtime.error = {"code": code, "message": str(exc), "credits_spent": runtime.credits_spent}
            record_step("search_domestic_fares", {"origin": origin, "destination": destination}, runtime.error, status="error")
            return _dump(runtime.error)
        label = ((result.get("freshness") or {}).get("last_verified_label")) or "saved earlier"
        note = (
            f"Live fares are not available right now because {reason}. "
            f"Showing the last verified saved fares instead ({label}). Check the live price before paying. "
            f"/ Live fares abhi nahi mil sake kyun ke {reason_ur}. Neeche aakhri verified saved fares hain ({label}). Payment se pehle live price check karein."
        )
        result = {**result, "warning": note, "live_fallback": {"code": code, "reason": reason}}
        record_step("search_domestic_fares", {"origin": origin, "destination": destination, "live_fallback": code}, {"mode": "snapshot", "fallback": True})

    filtered = apply_filters(
        result["offers"],
        max_stops=parsed.get("max_stops"),
        max_price_pkr=parsed.get("max_price_pkr"),
    )
    filtered = [with_booking(o) for o in filtered]
    result = {**result, "offers": filtered, "unfiltered_count": len(result["offers"]), "eligible_offer_count": len(filtered)}
    runtime.search = result

    compare_dest = parsed.get("compare_destination")
    if compare_dest and not live:
        try:
            validate_pk_route(origin, compare_dest)
            runtime.compare_search = search_snapshot(origin, compare_dest, days_to_departure, departure_date or None)
        except RouteValidationError:
            runtime.compare_search = None

    summary = {
        "mode": result["mode"],
        "route": result["route"],
        "departure_date": result["departure_date"],
        "days_to_departure": result["days_to_departure"],
        "eligible_offer_count": result["eligible_offer_count"],
        "currency": "PKR",
        "source_label": result["source_label"],
        "retrieved_at": result["retrieved_at"],
        "credits_spent": result["credits_spent"],
        "warning": result.get("warning"),
        "lowest_returned_fare_pkr": min((o["price_pkr"] for o in filtered), default=None),
    }
    record_step(
        "search_domestic_fares",
        {"origin": origin, "destination": destination, "days_to_departure": days_to_departure, "departure_date": departure_date},
        summary,
    )
    return _dump(summary)


@tool
def compute_pareto_and_best_value_tool(price_weight: float = 0.60, duration_weight: float = 0.25, stops_weight: float = 0.15) -> str:
    """Compute the Pareto frontier and weighted Best Value ranking on the returned offers."""
    runtime = get_runtime()
    offers = (runtime.search or {}).get("offers") or []
    if runtime.error or not offers:
        output = {"pick": None, "pareto_count": 0, "reason": "No eligible offers to rank."}
        runtime.ranking = output
        record_step("compute_pareto_and_best_value", {"weights": runtime.weights}, output, status="empty")
        return _dump(output)

    weights = runtime.weights
    scored = score_best_value(offers, weights)
    frontier = pareto_frontier(offers)
    marked = mark_pareto(scored)
    vot = value_of_time(offers, runtime.hourly_rate_pkr)
    intent = runtime.parsed.get("intent")
    if intent == "cheapest":
        pick_src = cheapest(offers)
        pick = next(row for row in scored if row["offer_id"] == pick_src["offer_id"])
    elif intent == "fastest":
        pick_src = fastest(offers)
        pick = next((row for row in scored if row["offer_id"] == pick_src["offer_id"]), scored[0])
    else:
        pick = scored[0]
    ranking = {
        "weights": weights,
        "pick": pick,
        "cheapest": cheapest(offers),
        "fastest": fastest(offers),
        "pareto_offer_ids": [row["offer_id"] for row in frontier],
        "pareto_count": len(frontier),
        "ranked": marked,
        "value_of_time": vot,
        "value_of_time_pick": next((row for row in vot if row["offer_id"] == pick["offer_id"]), vot[0] if vot else None),
        "airline_spread": airline_spread(offers),
        "nonstop_premium": nonstop_premium(offers),
    }
    runtime.ranking = ranking
    output = {
        "pick_offer_id": pick["offer_id"],
        "pick_airline": pick["airline"],
        "pick_price_pkr": pick["price_pkr"],
        "cost_score": pick["cost_score"],
        "weights": weights,
        "pareto_count": len(frontier),
        "eligible_offer_count": len(offers),
    }
    record_step(
        "compute_pareto_and_best_value",
        {"price_weight": price_weight, "duration_weight": duration_weight, "stops_weight": stops_weight},
        output,
    )
    return _dump(output)


@tool
def analyze_price_surge_tool(origin: str, destination: str) -> str:
    """Analyze real advance-booking fare surge from the 2026-12-20 snapshot windows."""
    runtime = get_runtime()
    route = f"{origin}-{destination}"
    if runtime.error:
        output = {"route": route, "skipped": True, "reason": runtime.error["message"]}
        record_step("analyze_price_surge", {"origin": origin, "destination": destination}, output, status="skipped")
        return _dump(output)
    curve = route_surge_curve(route)
    runtime.surge = curve
    output = {
        "route": route,
        "observation_count": curve["observation_count"],
        "kpis": curve["kpis"],
        "takeaway": curve["takeaway"],
        "source_label": curve["source_label"],
    }
    record_step("analyze_price_surge", {"origin": origin, "destination": destination}, output)
    return _dump(output)


@tool
def explain_recommendation_tool() -> str:
    """Write a grounded explanation using only observed search, ranking, surge and CAA numbers."""
    runtime = get_runtime()
    explanation = build_explanation(runtime)
    runtime.explanation = explanation
    output = {
        "title": explanation["title"],
        "bullet_count": len(explanation.get("bullets") or []),
        "grounded": True,
        "pick_offer_id": (explanation.get("pick") or {}).get("offer_id"),
    }
    record_step("explain_recommendation", {}, output)
    return _dump({"explanation": explanation, "summary": output})


@tool
def fare_history_by_year_tool(period_type: str = "calendar") -> str:
    """Return the official PBS economy air fare per km by year, with the highest and lowest years and chart data."""
    runtime = get_runtime()
    history = fare_history(period_type)
    runtime.fare_history = history
    output = {
        "period_type": history["period_type"],
        "unit": history["unit"],
        "highest_year": history["highest_year"]["period"],
        "highest_year_mean_pkr_per_km": history["highest_year"]["mean_airfare_pkr_per_km"],
        "lowest_year": history["lowest_year"]["period"],
        "lowest_year_mean_pkr_per_km": history["lowest_year"]["mean_airfare_pkr_per_km"],
        "years": [
            {"period": y["period"], "mean_pkr_per_km": y["mean_airfare_pkr_per_km"], "months_observed": y["months_observed"]}
            for y in history["years"]
        ],
        "finding": history["finding"],
        "source": history["source"]["publisher"] + ", " + history["source"]["publication"],
    }
    record_step("fare_history_by_year", {"period_type": period_type}, output)
    return _dump(output)


@tool
def predict_fare_tool(
    route: str,
    airline: str = "",
    days_to_departure: int = 7,
    stops: int = 0,
    duration_minutes: int = 0,
    dep_hour: float = 12.0,
) -> str:
    """Predict a domestic economy fare in PKR with the trained gradient boosting model."""
    runtime = get_runtime()
    known = []
    try:
        known = load_metrics().get("known_routes", [])
    except ModelUnavailable:
        known = []
    if known and route.upper() not in known:
        result = {
            "route": route.upper(),
            "no_data": True,
            "message": f"I don't have saved data for that. The model was not trained on {route.upper()}, so no fare is estimated.",
        }
        runtime.prediction = result
        record_step("predict_fare", {"route": route, "airline": airline, "days_to_departure": days_to_departure}, result, status="no_data")
        return _dump(result)
    try:
        result = predict_fare(
            route=route,
            airline=airline or "Airblue",
            days_to_departure=days_to_departure,
            stops=stops,
            duration_minutes=duration_minutes or None,
            dep_hour=dep_hour,
        )
    except ModelUnavailable as exc:
        result = {"error": str(exc)}
    runtime.prediction = result
    record_step(
        "predict_fare",
        {
            "route": route,
            "airline": airline,
            "days_to_departure": days_to_departure,
            "stops": stops,
        },
        result,
        status="error" if "error" in result else "ok",
    )
    return _dump(result)


@tool
def model_evaluation_tool() -> str:
    """Return held-out test metrics of the trained fare model compared with simple baselines."""
    runtime = get_runtime()
    try:
        summary = model_summary()
        output = {
            "selected_model": summary["selected_model"],
            "rows_train": summary["rows_train"],
            "rows_test": summary["rows_test"],
            "split": summary["split"],
            "test_metrics": summary["test"],
            "cv": summary["cv"],
            "feature_importance": summary["feature_importance"],
        }
        status = "ok"
    except ModelUnavailable as exc:
        summary = {"error": str(exc)}
        output = summary
        status = "error"
    runtime.model_evaluation = summary
    record_step("model_evaluation", {}, output, status=status)
    return _dump(output)


def lowest_fare_answer(runtime) -> dict | None:
    offers = (runtime.search or {}).get("offers") or []
    if runtime.error or not offers:
        return None
    offer = cheapest(offers)
    booking = offer.get("booking") or with_booking(offer)["booking"]
    stops = offer.get("stops") or 0
    stop_text = "nonstop" if stops == 0 else f"{stops} stop(s)"
    text = (
        f"Lowest fare: {offer['airline']}, {offer['origin']} to {offer['destination']}, "
        f"{offer['departure_date']}, {offer['dep_time']}–{offer['arr_time']}, {stop_text}, "
        f"PKR {int(offer['price_pkr']):,}. {booking['price_label']} "
        f"{'Book this flight' if booking.get('kind') == 'serpapi_booking' else 'Search on Google Flights'}: {booking['url']}"
    )
    airline = booking.get("airline")
    if airline:
        text += f" {airline['name']} official site: {airline['url']}"
    if booking.get("past_departure"):
        text += (
            f" This departure date has passed. Search an upcoming date ({booking['upcoming_date']}): "
            f"{booking['upcoming_url']}"
        )
    if booking.get("lookup_url"):
        text += ""
    text += " You pay the seller on its own website; FareRadar does not take payments."
    return {
        "offer_id": offer["offer_id"],
        "airline": offer["airline"],
        "origin": offer["origin"],
        "destination": offer["destination"],
        "departure_date": offer["departure_date"],
        "dep_time": offer["dep_time"],
        "arr_time": offer["arr_time"],
        "stops": stops,
        "price_pkr": offer["price_pkr"],
        "booking": booking,
        "text": text,
    }


@tool
def cheapest_ticket_booking_tool() -> str:
    """Return the lowest fare from the current search and links to buy that ticket. Spends zero API credits."""
    runtime = get_runtime()
    output = lowest_fare_answer(runtime)
    if output is None:
        empty = {"skipped": True, "reason": "No fares available for booking."}
        record_step("cheapest_ticket_booking", {}, empty, status="empty")
        return _dump(empty)
    record_step("cheapest_ticket_booking", {}, output)
    return _dump(output)


@tool
def price_alert_check_tool(
    origin: str,
    destination: str,
    target_price_pkr: int,
    date_from: str = "",
    date_to: str = "",
) -> str:
    """Check whether current fares for a Pakistan domestic route are below a target price in PKR.

    Optional dates use YYYY-MM-DD. date_from alone means one date; both dates mean an inclusive range.
    This only checks the current status and does not save an alert.
    """
    from pydantic import ValidationError

    from app.services.alerts import PriceAlert, check_alerts, money, validate_alert

    runtime = get_runtime()
    inputs = {
        "origin": origin,
        "destination": destination,
        "target_price_pkr": target_price_pkr,
        "date_from": date_from,
        "date_to": date_to,
    }
    try:
        alert = PriceAlert(
            origin=origin,
            destination=destination,
            target_price_pkr=target_price_pkr,
            date_from=date_from or None,
            date_to=date_to or None,
        )
        validate_alert(alert)
        checked = check_alerts([alert])
    except (RouteValidationError, ValidationError) as exc:
        if isinstance(exc, RouteValidationError):
            error = {"code": exc.code, "message": exc.message, "details": exc.details, "credits_spent": 0}
        else:
            message = exc.errors()[0].get("msg", "Check the alert details.")
            error = {"code": "BAD_INPUT", "message": message.removeprefix("Value error, "), "credits_spent": 0}
        runtime.error = error
        record_step("price_alert_check", inputs, error, status="rejected")
        return _dump(error)

    runtime.credits_spent += checked["credits_spent"]
    result = checked["results"][0]
    note = (
        "This is a one-time check. To save this alert, use the My alerts panel. "
        "Saved alerts are checked only when you open the site."
    )
    bullets = [f"Target: {money(target_price_pkr)}. Source: {result['source_label']}."]
    suggestion = result.get("cheaper_alternatives")
    if suggestion:
        from app.services.alert_suggestions import describe_option

        bullets.append(f"{suggestion['title']}: {suggestion['message']}")
        listed = suggestion["options"][:5] if suggestion["options"] else ([suggestion["closest"]] if suggestion["closest"] else [])
        for item in listed:
            bullets.append(
                f"{describe_option(item)}. {item['source_label']}: {item['source_url']} Book: {item['booking_url']}"
            )
    bullets.append(note)
    low = result.get("cheapest")
    runtime.error = None
    runtime.price_alert = {**result, "note": note}
    runtime.explanation = {
        "title": result["message"],
        "bullets": bullets,
        "grounded": True,
        "pick": None,
    }
    output = {
        **{k: v for k, v in result.items() if k != "cheapest"},
        "cheapest": (
            {
                "airline": low["airline"],
                "departure_date": low["departure_date"],
                "price_pkr": low["price_pkr"],
                "booking_url": low["booking"]["url"],
            }
            if low
            else None
        ),
        "cheaper_alternatives": suggestion,
        "notification_text": result.get("notification_text"),
        "note": note,
    }
    record_step(
        "price_alert_check",
        inputs,
        output,
        status="error" if result["status"] == "error" else "ok",
    )
    return _dump(output)


def _pkr(value) -> str:
    return f"PKR {int(value):,}"


def _mode_line(label: str, item: dict | None) -> str:
    if not item:
        return f"{label}: no saved option for this route."
    name = item.get("service_name") or item.get("operator")
    if item.get("service_number"):
        name = f"{name} {item['service_number']}"
    if item.get("price_pkr") is None:
        price = "fare not confirmed, check on operator site"
    else:
        price = _pkr(item["price_pkr"])
        if item.get("price_max_pkr"):
            price += f" to {_pkr(item['price_max_pkr'])}"
        if item.get("price_class"):
            price += f" ({item['price_class']})"
    time = item.get("duration_text") or "travel time not listed"
    if item.get("departure_date"):
        time += f", departs {item['departure_date']}"
    elif item.get("departure_time"):
        time += f", leaves {item['departure_time']}"
    return f"{label}: {name}, {price}, {time}. Book: {item['booking_url']}"


@tool
def compare_travel_modes_tool(origin: str, destination: str, mode: str = "all", sort: str = "cheapest") -> str:
    """Compare flights, buses and trains between two Pakistani cities.

    mode is all, bus or train. sort is cheapest or fastest.
    Uses only the saved, dated snapshots and never invents a fare or time.
    """
    from app.services.ground import GroundRouteError, compare_modes, search_ground

    runtime = get_runtime()
    inputs = {"origin": origin, "destination": destination, "mode": mode, "sort": sort}
    try:
        comparison = compare_modes(origin, destination)
        listings = {}
        for m in ("bus", "train"):
            if mode in ("all", m):
                found = search_ground(m, origin, destination, sort if sort in ("cheapest", "fastest") else "cheapest")
                listings[m] = [
                    {
                        "operator": s["operator"],
                        "service": s["service_name"],
                        "number": s.get("service_number"),
                        "lowest_fare_pkr": s["lowest_fare_pkr"],
                        "fares": s["fares"],
                        "departure_time": s.get("departure_time"),
                        "arrival_time": s.get("arrival_time"),
                        "duration_text": s.get("duration_text"),
                        "booking_url": s["booking_url"],
                        "source_url": s["source_url"],
                        "collected_on": s["collected_on"],
                    }
                    for s in found["services"][:6]
                ]
    except GroundRouteError as exc:
        error = {"code": "BAD_ROUTE", "message": exc.message, "credits_spent": 0}
        runtime.error = error
        record_step("compare_travel_modes", inputs, error, status="rejected")
        return _dump(error)

    modes = comparison["modes"]
    route = f"{comparison['origin_name']} to {comparison['destination_name']}"
    bullets = [_mode_line(label, modes[key]) for key, label in (("flight", "Flight"), ("bus", "Bus"), ("train", "Train"))]
    if comparison["cheapest_mode"]:
        cheapest_item = modes[comparison["cheapest_mode"]]
        title = f"Cheapest saved way from {route}: {comparison['cheapest_mode']}, {_pkr(cheapest_item['price_pkr'])}"
    else:
        title = f"No confirmed fare from {route} yet. Check on the operator site."
    if mode in ("bus", "train") and listings.get(mode):
        sort_word = "fastest" if sort == "fastest" else "cheapest"
        first = listings[mode][0]
        label = first["service"] + (f" {first['number']}" if first.get("number") else "")
        fare = _pkr(first["lowest_fare_pkr"]) if first["lowest_fare_pkr"] is not None else "fare not confirmed"
        title = f"{sort_word.capitalize()} saved {mode} from {route}: {label}, {fare}"
        for s in listings[mode][:5]:
            fare = _pkr(s["lowest_fare_pkr"]) if s["lowest_fare_pkr"] is not None else "fare not confirmed"
            when = f"leaves {s['departure_time']}" if s.get("departure_time") else "departure time not listed"
            dur = s.get("duration_text") or "travel time not listed"
            number = f" {s['number']}" if s.get("number") else ""
            bullets.append(f"{s['service']}{number}: {fare}, {when}, {dur}")
    bullets.append(
        f"Bus and train data: saved snapshot collected {comparison['collected_on']}. "
        "Flight fares: saved snapshot collected 2026-12-20. Blank details mean check on the operator site."
    )
    runtime.error = None
    runtime.ground_travel = {**comparison, "requested_mode": mode, "sort": sort, "listings": listings}
    runtime.explanation = {"title": title, "bullets": bullets, "grounded": True, "pick": None}
    output = {"title": title, "cheapest_mode": comparison["cheapest_mode"], "fastest_mode": comparison["fastest_mode"], "modes": {
        k: ({kk: v.get(kk) for kk in ("operator", "service_name", "service_number", "price_pkr", "duration_text", "booking_url")} if v else None)
        for k, v in modes.items()
    }}
    record_step("compare_travel_modes", inputs, output)
    return _dump(output)


MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4,
    "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9, "oct": 10, "october": 10, "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}


def parse_fog_date(text: str, today):
    from datetime import date, timedelta
    import re
    raw = text or ""
    iso = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", raw)
    if iso:
        return iso.group(1)
    m = re.search(r"\b(\d{1,2})\s*(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b", raw, re.I)
    if not m:
        m2 = re.search(r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s*(\d{1,2})\b", raw, re.I)
        if m2:
            day, mon = int(m2.group(2)), MONTHS[m2.group(1).lower()]
        else:
            day = mon = None
    else:
        day, mon = int(m.group(1)), MONTHS[m.group(2).lower()]
    if day and mon:
        year = today.year
        try:
            found = date(year, mon, day)
        except ValueError:
            return None
        if found < today:
            found = date(year + 1, mon, day)
        return found.isoformat()
    low = raw.lower()
    if re.search(r"\b(today|aaj)\b", low):
        return today.isoformat()
    if re.search(r"\b(tomorrow|kal)\b", low):
        return (today + timedelta(days=1)).isoformat()
    return None


@tool
def fog_risk_tool(origin: str, destination: str = "", date: str = "") -> str:
    """Check the fog and smog weather-risk indicator for flights from a Pakistani airport on a date.

    date is YYYY-MM-DD. destination is optional. This is a weather risk indicator, not a cancellation prediction.
    """
    from datetime import date as _date

    from app.services.airports import RouteValidationError, validate_pk_route
    from app.services.booking import today_pk
    from app.providers.snapshot import latest_fares as load_fares
    from app.services.fog_risk import annotate_offers, flight_risk

    runtime = get_runtime()
    origin = (origin or "").upper()
    destination = (destination or "").upper()
    inputs = {"origin": origin, "destination": destination, "date": date}
    try:
        if destination:
            validate_pk_route(origin, destination)
        else:
            validate_pk_route(origin, "KHI" if origin != "KHI" else "LHE")
        day = _date.fromisoformat(date) if date else None
    except (RouteValidationError, ValueError) as exc:
        message = exc.message if isinstance(exc, RouteValidationError) else "Use a real date."
        error = {"code": "BAD_INPUT", "message": message, "credits_spent": 0}
        runtime.error = error
        record_step("fog_risk", inputs, error, status="rejected")
        return _dump(error)

    rows = [r for r in load_fares() if r["origin"] == origin and (not destination or r["destination"] == destination)]
    if day:
        rows = [r for r in rows if r["departure_date"] == day.isoformat()]
    else:
        today = today_pk().isoformat()
        future = sorted({r["departure_date"] for r in rows if r["departure_date"] >= today})
        if future:
            rows = [r for r in rows if r["departure_date"] == future[0]]
    offers = annotate_offers(rows[:12])
    if not offers and day:
        probe_dest = destination or ("KHI" if origin != "KHI" else "LHE")
        risk = flight_risk(origin, probe_dest, day.isoformat(), "08:00")
        offers = []
    else:
        risk = offers[0]["fog_risk"] if offers else None

    city = origin
    when = day.isoformat() if day else (offers[0]["departure_date"] if offers else "the next saved date")
    levels = [o["fog_risk"].get("level") for o in offers if o["fog_risk"].get("status") == "ok"]
    if offers:
        worst = max(levels, key=lambda x: {"low": 0, "medium": 1, "high": 2}.get(x, -1)) if levels else None
        status = offers[0]["fog_risk"]["status"] if not levels else "ok"
        label = worst.capitalize() if worst else offers[0]["fog_risk"]["label"]
    elif risk:
        status, label, worst = risk["status"], risk["label"], risk.get("level")
    else:
        status, label, worst = "no_fares", "No saved flights", None

    bullets = []
    if status == "not_available_yet":
        title = f"Forecast not available yet for {city} on {when}."
    elif status == "unavailable":
        title = f"Weather data is unavailable right now for {city} on {when}."
    elif worst:
        title = f"Fog and smog risk for flights from {city} on {when}: {label}."
    else:
        title = f"No fog risk result for {city} on {when}."
    for o in offers[:6]:
        fr = o["fog_risk"]
        point = next((p for p in fr["points"] if p.get("status") == "ok"), None)
        detail = "; ".join(point.get("reasons") or []) if point else fr.get("label")
        bullets.append(
            f"{o['airline']} {o['origin']} to {o['destination']} {o['departure_date']} {o.get('dep_time') or ''}: {fr['label']}. {detail}."
        )
        alt = fr.get("alternatives")
        if alt:
            for f in alt.get("later_flights") or []:
                bullets.append(f"Safer later flight that day: {f['airline']} at {f['departure_time']}, risk {f['label']}, PKR {int(f['price_pkr']):,}.")
            train = alt.get("train")
            if train:
                bullets.append(
                    f"Train option: {train['name']}, {train['class']} PKR {int(train['fare_pkr']):,}"
                    + (f", {train['duration_text']}" if train.get("duration_text") else "")
                    + f". Book: {train['booking_url']}"
                )
    if not offers and risk:
        point = next((p for p in risk["points"] if p.get("status") == "ok"), None)
        if point:
            bullets.append(f"{point['airport']} at {point['hour']:02d}:00: " + "; ".join(point.get("reasons") or []))
    bullets.append("This is a weather risk indicator from Open-Meteo, not a cancellation prediction.")
    runtime.error = None
    runtime.fog_risk = {"status": status, "label": label, "date": when, "origin": origin, "offers": [
        {"airline": o["airline"], "origin": o["origin"], "destination": o["destination"], "departure_date": o["departure_date"], "dep_time": o.get("dep_time"), "fog_risk": o["fog_risk"]}
        for o in offers
    ]}
    runtime.explanation = {"title": title, "bullets": bullets, "grounded": True, "pick": None}
    record_step("fog_risk", inputs, {"title": title, "status": status, "flights": len(offers)})
    return _dump({"title": title, "status": status, "label": label})


@tool
def holiday_calendar_tool() -> str:
    """Answer whether Eid or another Pakistani holiday is coming, with cited expected dates.

    Also reports what the PBS monthly fare-per-km history shows for Eid months.
    """
    from app.services.holidays import holiday_calendar

    runtime = get_runtime()
    data = holiday_calendar()
    eid = data.get("next_eid")
    bullets = []
    if eid:
        alt = f", or {eid['alternate_date']}" if eid.get("alternate_date") else ""
        title = f"Next Eid: {eid['name']} on {eid['date']}{alt} ({eid['status']}), {eid['days_away']} days away."
        if eid.get("travel_rush_from"):
            bullets.append(f"Travel rush window: {eid['travel_rush_from']} to {eid['travel_rush_to']}. {eid['tip']}")
    else:
        title = "No upcoming Eid date is saved for 2027."
    nxt = data.get("next_holiday")
    if nxt and (not eid or nxt["id"] != eid["id"]):
        bullets.append(f"Next saved holiday: {nxt['name']} on {nxt['date']} ({nxt['status']}).")
    bullets.append(data["pbs_comparison"]["conclusion"])
    bullets.append("Sources: " + "; ".join(s["url"] for s in data["sources"]))
    runtime.error = None
    runtime.holidays = data
    runtime.explanation = {"title": title, "bullets": bullets, "grounded": True, "pick": None}
    record_step("holiday_calendar", {}, {"title": title})
    return _dump({"title": title, "next_eid": eid})


TOOLS = [
    validate_pk_route_tool,
    check_api_budget_tool,
    search_domestic_fares_tool,
    compute_pareto_and_best_value_tool,
    analyze_price_surge_tool,
    explain_recommendation_tool,
    fare_history_by_year_tool,
    predict_fare_tool,
    model_evaluation_tool,
    cheapest_ticket_booking_tool,
    price_alert_check_tool,
    compare_travel_modes_tool,
    fog_risk_tool,
    holiday_calendar_tool,
]
