from datetime import date
import json
import logging
from datetime import datetime, timezone
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.agent.orchestrator import run_agent
from app.core.config import get_settings
from app.db.session import SearchLog, ping_db, session_factory, utcnow
from app.providers.snapshot import search_snapshot
from app.schemas.models import AgentRequest, SearchRequest
from app.services.airports import RouteValidationError, lookup_airports, validate_pk_route
from app.services.analytics import airline_spread, caa_dashboard, corridor_lowest_fares, nonstop_premium, route_movements
from app.services.budget import budget_snapshot
from app.services.data_store import data_inventory, load_airports, load_fares, snapshot_routes
from app.services.ranking import (
    apply_filters,
    cheapest,
    deal_band,
    fastest,
    mark_pareto,
    normalize_weights,
    pareto_frontier,
    price_distribution,
    score_best_value,
    value_of_time,
)
from app.services.surge import all_route_surge_kpis, route_surge_curve
from app.services.fare_history import fare_history
from app.services.booking import BookingError, lookup_booking, today_pk
from app.services.alerts import AlertCheckRequest, check_alerts
from app.services.fare_model import ModelUnavailable, model_summary, predict_fare
from app.services.ground import GroundRouteError, compare_modes, ground_coverage, search_ground
from app.services.holidays import holiday_calendar
from app.services.fair_price import fair_price_verdict
from app.services.fog_risk import THRESHOLDS, annotate_offers, flight_risk
from app.services.freshness import annotate_freshness, search_freshness
from app.services.verdict import build_verdict


def _decorate(result: dict) -> dict:
    """Add per-fare freshness, a search freshness summary and the verdict panel data."""
    search = result.get("search") or {}
    if search:
        offers = annotate_freshness(search.get("offers") or [])
        search["offers"] = offers
        if "freshness" not in search:
            search["freshness"] = search_freshness(search)
        ranking = result.get("ranking") or {}
        if ranking:
            by_id = {o.get("offer_id"): o for o in offers}
            for key in ("pick", "cheapest", "fastest"):
                item = ranking.get(key)
                if item and item.get("offer_id") in by_id:
                    ranking[key] = {**item, **{k: v for k, v in by_id[item["offer_id"]].items() if k not in item or k in ("fog_risk",)}}
            if ranking.get("ranked"):
                ranking["ranked"] = [
                    {**o, **{k: v for k, v in by_id.get(o.get("offer_id"), {}).items() if k not in o or k == "fog_risk"}}
                    for o in ranking["ranked"]
                ]
        result["verdict"] = build_verdict(search, ranking)
    return result


router = APIRouter(prefix="/api")


def _log_search(origin: str, destination: str, mode: str, offer_count: int, credits: int) -> None:
    db = session_factory()
    try:
        db.add(
            SearchLog(
                origin=origin,
                destination=destination,
                mode=mode,
                offer_count=offer_count,
                credits_spent=credits,
                created_at=utcnow(),
            )
        )
        db.commit()
    finally:
        db.close()


@router.get("/health/live")
def health_live():
    return {"status": "ok"}


@router.get("/health/ready")
def health_ready():
    ping_db()
    inventory = data_inventory()
    return {"status": "ready", "inventory": inventory}


@router.get("/meta")
def meta():
    settings = get_settings()
    return {
        "product": "FareRadar Pakistan",
        "scope": "Pakistan domestic scheduled airports only",
        "mode": "live" if settings.live_fares_enabled else "snapshot",
        "llm_enabled": settings.llm_ready,
        "currency": "PKR",
        "inventory": data_inventory(),
        "examples": [
            "Best value flight from Karachi to Lahore 7 days out",
            "Cheapest nonstop flight from Lahore to Karachi under 30,000 PKR",
            "Why are flights from Karachi to Multan spiking this week?",
            "Compare Islamabad to Skardu vs Gilgit",
            "Which year were fares highest and lowest?",
            "Predict fare from Karachi to Lahore on Airblue 7 days out",
            "Tell me if KHI to LHE drops below 20000",
        ],
    }


@router.get("/airports")
def airports(q: str = Query(default="", max_length=40), limit: int = Query(default=23, ge=1, le=23)):
    return {"airports": lookup_airports(q, limit) if q else load_airports()}


@router.get("/corridors")
def corridors():
    return {
        "snapshot_routes": snapshot_routes(),
        "surge": all_route_surge_kpis(),
        "lowest_fares": corridor_lowest_fares(),
        "source_label": "Saved fare snapshots (newest collection per route). See lowest_fares for each route's source.",
        "retrieved_at": max((str(r.get("fetched_at") or r.get("retrieved_at") or "") for r in corridor_lowest_fares()), default="2026-12-20T04:30:00+05:00"),
    }


@router.get("/surge")
def surge(route: str | None = None):
    if route:
        route = route.upper()
        origin, _, destination = route.partition("-")
        try:
            validate_pk_route(origin, destination)
        except RouteValidationError as exc:
            raise HTTPException(status_code=422, detail={"code": exc.code, "message": exc.message, "credits_spent": 0})
        return route_surge_curve(route)
    return {"routes": all_route_surge_kpis()}


@router.get("/analytics/caa")
def analytics_caa():
    return caa_dashboard()


@router.get("/fares/snapshot")
def snapshot_fares(route: str | None = None, days_to_departure: int | None = None):
    from app.providers.snapshot import latest_fares

    # Only the newest collection of each route, so old and new snapshots are not mixed.
    rows = latest_fares()
    if route:
        rows = [row for row in rows if row["route"] == route.upper()]
    if days_to_departure:
        rows = [row for row in rows if row["days_to_departure"] == days_to_departure]
    return {
        "count": len(rows),
        "currency": "PKR",
        "source_label": "; ".join(sorted({row.get("source_label") or "" for row in rows} - {""})) or "No saved fares",
        "retrieved_at": max((row.get("fetched_at") or row["retrieved_at"] for row in rows), default="2026-12-20T04:30:00+05:00"),
        "offers": annotate_freshness(rows),
        "windows": sorted(
            [
                {"days": d, "date": min(r["departure_date"] for r in rows if int(r["days_to_departure"]) == d)}
                for d in {int(r["days_to_departure"]) for r in rows}
            ],
            key=lambda item: item["days"],
        ),
    }


@router.post("/searches")
def create_search(payload: SearchRequest):
    origin = payload.origin.upper()
    destination = payload.destination.upper()
    try:
        validate_pk_route(origin, destination)
    except RouteValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": exc.code, "message": exc.message, "details": exc.details, "credits_spent": 0},
        )

    if payload.departure_date:
        try:
            requested = date.fromisoformat(payload.departure_date)
        except ValueError:
            raise HTTPException(status_code=422, detail={"code": "BAD_DATE", "message": "Please enter the date as YYYY-MM-DD. / Date YYYY-MM-DD mein likhein.", "credits_spent": 0})
        if requested < today_pk():
            raise HTTPException(status_code=422, detail={"code": "PAST_DATE", "message": "That date has already passed. Please choose today or a later date. / Yeh date guzar chuki hai. Aaj ya baad ki date chunein.", "credits_spent": 0})
        if (requested - today_pk()).days > 330:
            raise HTTPException(status_code=422, detail={"code": "DATE_TOO_FAR", "message": "Please choose a date within the next 11 months. / Agle 11 mahine ke andar ki date chunein.", "credits_spent": 0})
    if payload.days_to_departure is not None and not 0 <= payload.days_to_departure <= 330:
        raise HTTPException(status_code=422, detail={"code": "BAD_WINDOW", "message": "Days before departure must be between 0 and 330. / Departure se pehle ke din 0 se 330 ke darmiyan hone chahiye.", "credits_spent": 0})
    result = run_agent(
        query=f"{origin} to {destination} {payload.days_to_departure or 7} days out",
        price_weight=payload.price_weight,
        duration_weight=payload.duration_weight,
        stops_weight=payload.stops_weight,
        hourly_rate_pkr=payload.hourly_rate_pkr,
        prefer_live=payload.prefer_live,
        origin=origin,
        destination=destination,
        days_to_departure=payload.days_to_departure,
        departure_date=payload.departure_date,
        max_stops=payload.max_stops,
        max_price_pkr=payload.max_price_pkr,
    )
    search = result.get("search") or {}
    offers = annotate_offers(search.get("offers") or [])
    if search:
        search["offers"] = offers
    _log_search(origin, destination, result["mode"], len(offers), result.get("credits_spent") or 0)
    dist = price_distribution(offers)
    ranking = result.get("ranking") or {}
    pick = ranking.get("pick")
    if ranking.get("ranked"):
        fog_by_id = {o.get("offer_id"): o.get("fog_risk") for o in offers}
        ranking["ranked"] = [{**o, "fog_risk": fog_by_id.get(o.get("offer_id"))} for o in ranking["ranked"]]
    return _decorate({
        **result,
        "distribution": dist,
        "deal_band": deal_band(pick["price_pkr"], dist) if pick and dist else None,
        "airline_spread": airline_spread(offers),
        "nonstop_premium": nonstop_premium(offers),
        "movements": route_movements(origin, destination),
        "pareto": pareto_frontier(offers),
        "weights": normalize_weights(payload.price_weight, payload.duration_weight, payload.stops_weight),
    })


@router.post("/agent/query")
def agent_query(payload: AgentRequest):
    result = run_agent(
        query=payload.query,
        price_weight=payload.price_weight,
        duration_weight=payload.duration_weight,
        stops_weight=payload.stops_weight,
        hourly_rate_pkr=payload.hourly_rate_pkr,
        prefer_live=payload.prefer_live,
    )
    if result.get("error") and result["error"].get("code") in {"DOMESTIC_ONLY", "UNKNOWN_AIRPORT", "SAME_AIRPORT", "MISSING_AIRPORT"}:
        # Return 200 with structured error so the UI can show the trace, but make the rejection explicit.
        result["credits_spent"] = 0
    search = result.get("search") or {}
    offers = search.get("offers") or []
    parsed = result.get("parsed") or {}
    if parsed.get("origin") and parsed.get("destination") and not result.get("error"):
        _log_search(parsed["origin"], parsed["destination"], result["mode"], len(offers), result.get("credits_spent") or 0)
    dist = price_distribution(offers)
    ranking = result.get("ranking") or {}
    pick = ranking.get("pick")
    return _decorate({
        **result,
        "distribution": dist,
        "deal_band": deal_band(pick["price_pkr"], dist) if pick and dist else None,
        "airline_spread": airline_spread(offers),
        "nonstop_premium": nonstop_premium(offers),
        "movements": route_movements(parsed.get("origin") or "", parsed.get("destination") or "") if parsed.get("origin") else None,
        "pareto": pareto_frontier(offers) if offers else [],
    })


@router.get("/fares/booking")
def fare_booking(
    token: str = Query(min_length=1, max_length=8000),
    origin: str = Query(min_length=3, max_length=3),
    destination: str = Query(min_length=3, max_length=3),
    departure_date: str = Query(min_length=10, max_length=10),
    sig: str = Query(default="", max_length=128),
):
    """Look up live booking options only when the user clicks Buy ticket."""
    origin, destination = origin.upper(), destination.upper()
    try:
        validate_pk_route(origin, destination)
    except RouteValidationError as exc:
        raise HTTPException(status_code=422, detail={"code": exc.code, "message": exc.message})
    try:
        return lookup_booking(token, origin, destination, departure_date, sig)
    except ValueError:
        raise HTTPException(status_code=422, detail={"code": "BAD_INPUT", "message": "Invalid booking request."})
    except BookingError as exc:
        raise HTTPException(status_code=exc.status, detail={"code": "BAD_BOOKING_TOKEN", "message": exc.message})


@router.post("/rank")
def rerank(payload: dict):
    offers = payload.get("offers") or []
    weights = normalize_weights(
        payload.get("price_weight", 0.60),
        payload.get("duration_weight", 0.25),
        payload.get("stops_weight", 0.15),
    )
    hourly = float(payload.get("hourly_rate_pkr") or 1500)
    scored = score_best_value(offers, weights)
    return {
        "weights": weights,
        "ranked": mark_pareto(scored),
        "pick": scored[0] if scored else None,
        "cheapest": cheapest(offers),
        "fastest": fastest(offers),
        "pareto": pareto_frontier(offers),
        "value_of_time": value_of_time(offers, hourly),
        "distribution": price_distribution(offers),
    }


@router.get("/fares/history")
def fares_history(period: str = Query(default="calendar", pattern="^(calendar|fiscal)$")):
    """PBS economy air fare per km by year, with highest and lowest years and monthly chart data."""
    return fare_history(period)


@router.get("/model/metrics")
def model_metrics():
    """Held-out metrics of the trained fare model, baselines, and held-out predictions."""
    try:
        return model_summary()
    except ModelUnavailable as exc:
        raise HTTPException(status_code=503, detail={"code": "MODEL_UNAVAILABLE", "message": str(exc)})


@router.post("/model/predict")
def model_predict(payload: dict):
    """Predict a domestic economy fare with the trained model. Uses no API credits."""
    origin = str(payload.get("origin") or "").upper()
    destination = str(payload.get("destination") or "").upper()
    route = str(payload.get("route") or f"{origin}-{destination}").upper()
    o, _, d = route.partition("-")
    try:
        validate_pk_route(o, d)
    except RouteValidationError as exc:
        raise HTTPException(status_code=422, detail={"code": exc.code, "message": exc.message, "credits_spent": 0})
    try:
        days = int(payload.get("days_to_departure") or 7)
        stops = int(payload.get("stops") or 0)
        duration = payload.get("duration_minutes")
        dep_hour = float(payload.get("dep_hour") if payload.get("dep_hour") is not None else 12.0)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail={"code": "BAD_INPUT", "message": "days_to_departure, stops, duration_minutes and dep_hour must be numbers."})
    if days < 0 or days > 365 or stops < 0 or stops > 3 or not (0 <= dep_hour < 24):
        raise HTTPException(status_code=422, detail={"code": "BAD_INPUT", "message": "Check days_to_departure (0-365), stops (0-3) and dep_hour (0-24)."})
    airline = str(payload.get("airline") or "Airblue")
    try:
        return predict_fare(route, airline, days, stops, float(duration) if duration else None, dep_hour)
    except ModelUnavailable as exc:
        raise HTTPException(status_code=503, detail={"code": "MODEL_UNAVAILABLE", "message": str(exc)})


@router.get("/budget")
def budget():
    # Credit and budget counts are internal and not shown to the public.
    raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "This API path does not exist."})


@router.post("/alerts/check")
def check_price_alerts(payload: AlertCheckRequest):
    """Check browser-saved price alerts against current fares. Stores no alerts."""
    try:
        return check_alerts(payload.alerts)
    except RouteValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": exc.code, "message": exc.message, "details": exc.details, "credits_spent": 0},
        )


@router.get("/ground/coverage")
def ground_coverage_route():
    return ground_coverage()


@router.get("/ground/search")
def ground_search(
    mode: str = Query(default="train", pattern="^(bus|train)$"),
    origin: str = Query(min_length=2, max_length=40),
    destination: str = Query(min_length=2, max_length=40),
    sort: str = Query(default="cheapest", pattern="^(cheapest|fastest)$"),
):
    try:
        return search_ground(mode, origin, destination, sort)
    except GroundRouteError as exc:
        raise HTTPException(status_code=422, detail={"code": "BAD_ROUTE", "message": exc.message, "credits_spent": 0})


@router.get("/ground/compare")
def ground_compare(
    origin: str = Query(min_length=2, max_length=40),
    destination: str = Query(min_length=2, max_length=40),
):
    try:
        return compare_modes(origin, destination)
    except GroundRouteError as exc:
        raise HTTPException(status_code=422, detail={"code": "BAD_ROUTE", "message": exc.message, "credits_spent": 0})


@router.get("/weather/fog-risk")
def fog_risk(
    origin: str = Query(min_length=3, max_length=3),
    destination: str = Query(min_length=3, max_length=3),
    date: str = Query(pattern=r"^\d{4}-\d{2}-\d{2}$"),
    dep_time: str = Query(default="", max_length=5),
    arr_time: str = Query(default="", max_length=5),
):
    """Fog and smog weather-risk indicator for one flight. Not a cancellation prediction."""
    try:
        validate_pk_route(origin.upper(), destination.upper())
        from datetime import date as _date
        _date.fromisoformat(date)
    except RouteValidationError as exc:
        raise HTTPException(status_code=422, detail={"code": exc.code, "message": exc.message, "credits_spent": 0})
    except ValueError:
        raise HTTPException(status_code=422, detail={"code": "BAD_INPUT", "message": "Use a real date in YYYY-MM-DD format."})
    return {**flight_risk(origin, destination, date, dep_time or None, arr_time or None), "thresholds": THRESHOLDS}


@router.get("/weather/fog-risk/route")
def fog_risk_route(origin: str = Query(min_length=3, max_length=3), destination: str = Query(min_length=3, max_length=3), date: str | None = None):
    """Fog and smog risk for each saved flight on a route and date."""
    from app.providers.snapshot import latest_fares as load_fares
    try:
        validate_pk_route(origin.upper(), destination.upper())
    except RouteValidationError as exc:
        raise HTTPException(status_code=422, detail={"code": exc.code, "message": exc.message, "credits_spent": 0})
    rows = [r for r in load_fares() if r["origin"] == origin.upper() and r["destination"] == destination.upper()]
    if date:
        rows = [r for r in rows if r["departure_date"] == date]
    offers = annotate_offers(rows)
    return {"origin": origin.upper(), "destination": destination.upper(), "date": date, "count": len(offers), "offers": offers, "thresholds": THRESHOLDS}


@router.get("/holidays")
def holidays():
    """2027 Pakistan holidays and expected Eid dates, with sources."""
    return holiday_calendar()


@router.post("/fair-price")
def fair_price(payload: dict):
    """Compare a paid fare with the trained model's fair-price estimate."""
    origin = str(payload.get("origin") or "").upper()
    destination = str(payload.get("destination") or "").upper()
    route = str(payload.get("route") or f"{origin}-{destination}").upper()
    o, _, d = route.partition("-")
    try:
        validate_pk_route(o, d)
    except RouteValidationError as exc:
        raise HTTPException(status_code=422, detail={"code": exc.code, "message": exc.message, "credits_spent": 0})
    departure_date = str(payload.get("departure_date") or payload.get("date") or "")
    try:
        date.fromisoformat(departure_date)
    except ValueError:
        raise HTTPException(status_code=422, detail={"code": "BAD_INPUT", "message": "departure_date must be YYYY-MM-DD."})
    try:
        price = float(payload.get("price_paid") if payload.get("price_paid") is not None else payload.get("price_paid_pkr"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail={"code": "BAD_INPUT", "message": "price_paid must be a number."})
    if price <= 0 or price > 1000000:
        raise HTTPException(status_code=422, detail={"code": "BAD_INPUT", "message": "price_paid must be between 1 and 1,000,000 PKR."})
    airline = str(payload.get("airline") or "").strip()
    if not airline:
        raise HTTPException(status_code=422, detail={"code": "BAD_INPUT", "message": "airline is required."})
    stops = int(payload.get("stops") or 0)
    duration = payload.get("duration_minutes")
    dep_hour = payload.get("dep_hour")
    if dep_hour is None and payload.get("dep_time"):
        try:
            dep_hour = int(str(payload["dep_time"]).split(":")[0])
        except ValueError:
            dep_hour = 12.0
    return fair_price_verdict(
        o, d, airline, departure_date, price,
        stops=stops,
        duration_minutes=float(duration) if duration is not None else None,
        dep_hour=float(dep_hour) if dep_hour is not None else 12.0,
    )


clickout_logger = logging.getLogger("fareradar.clickout")


class ClickoutEvent(BaseModel):
    route: str = Field(min_length=7, max_length=7, pattern=r"^[A-Za-z]{3}-[A-Za-z]{3}$")
    operator: str = Field(default="", max_length=80)
    price_pkr: float | None = Field(default=None, ge=0, le=10_000_000)
    mode: str = Field(default="flight", pattern=r"^(flight|bus|train|compare)$")
    target_url: str | None = Field(default=None, max_length=2000)
    target_domain: str | None = Field(default=None, max_length=200)
    placement: str | None = Field(default=None, max_length=40)


@router.post("/clickout", status_code=202)
async def clickout(request: Request):
    """Record an anonymous Book click. No IP, cookie, user agent or other personal data is stored."""
    try:
        raw = await request.body()
        payload = ClickoutEvent.model_validate_json(raw or b"{}")
    except Exception:
        raise HTTPException(status_code=422, detail={"code": "BAD_CLICKOUT", "message": "Invalid clickout event."})
    domain = (payload.target_domain or "").lower().strip()
    if payload.target_url:
        domain = (urlparse(payload.target_url).hostname or domain).lower()
    domain = "".join(c for c in domain if c.isalnum() or c in ".-")[:200]
    event = {
        "event": "clickout",
        "route": payload.route.upper(),
        "operator": payload.operator.strip()[:80],
        "price_pkr": int(payload.price_pkr) if payload.price_pkr is not None else None,
        "mode": payload.mode,
        "target_domain": domain or None,
        "placement": payload.placement,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    # Structured JSON line: appears in Vercel function logs (Logs tab, filter "clickout").
    clickout_logger.info(json.dumps(event, separators=(",", ":")))
    print(json.dumps(event, separators=(",", ":")), flush=True)
    return {"status": "recorded", "stored": "function_logs"}
