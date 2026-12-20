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
    if runtime.budget and not runtime.budget.get("allowed", True):
        output = {"offers": [], "skipped": True, "reason": runtime.budget.get("reason"), "credits_spent": 0}
        runtime.error = {"code": "PROVIDER_QUOTA", "message": runtime.budget.get("reason"), "credits_spent": 0}
        record_step("search_domestic_fares", {"origin": origin, "destination": destination}, output, status="blocked")
        return _dump(output)

    settings = get_settings()
    live = bool(runtime.prefer_live and settings.live_fares_enabled)
    parsed = runtime.parsed
    try:
        if live:
            date = departure_date or parsed.get("departure_date") or ""
            if not date:
                # Live mode still needs a date; fall back to the snapshot window date only as a labeled request date.
                from app.providers.snapshot import nearest_window

                _, date = nearest_window(days_to_departure, None)
            reserve_credits(1, "google_flights", f"{origin}-{destination}-{date}")
            result = search_live(origin, destination, date)
            runtime.credits_spent += 1
        else:
            reserve_credits(0, "snapshot_search", f"{origin}-{destination}")
            result = search_snapshot(origin, destination, days_to_departure, departure_date or None)
    except BudgetExceeded as exc:
        runtime.error = {"code": "PROVIDER_QUOTA", "message": str(exc), "credits_spent": 0}
        record_step("search_domestic_fares", {"origin": origin, "destination": destination}, runtime.error, status="blocked")
        return _dump(runtime.error)
    except ProviderError as exc:
        runtime.error = {"code": exc.code, "message": exc.message, "credits_spent": runtime.credits_spent}
        record_step("search_domestic_fares", {"origin": origin, "destination": destination}, runtime.error, status="error")
        return _dump(runtime.error)

    filtered = apply_filters(
        result["offers"],
        max_stops=parsed.get("max_stops"),
        max_price_pkr=parsed.get("max_price_pkr"),
    )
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


TOOLS = [
    validate_pk_route_tool,
    check_api_budget_tool,
    search_domestic_fares_tool,
    compute_pareto_and_best_value_tool,
    analyze_price_surge_tool,
    explain_recommendation_tool,
]
