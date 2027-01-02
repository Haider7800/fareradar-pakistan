from __future__ import annotations

import time

from app.agent.context import AgentRuntime, record_step, reset_runtime, set_runtime
from app.agent.parser import parse_query
from app.agent.tools import (
    analyze_price_surge_tool,
    check_api_budget_tool,
    compute_pareto_and_best_value_tool,
    cheapest_ticket_booking_tool,
    explain_recommendation_tool,
    fare_history_by_year_tool,
    model_evaluation_tool,
    predict_fare_tool,
    search_domestic_fares_tool,
    validate_pk_route_tool,
)
from app.core.config import get_settings
from app.services.ranking import normalize_weights
from app.agent.tools import lowest_fare_answer, price_alert_check_tool, compare_travel_modes_tool, fog_risk_tool, holiday_calendar_tool

SYSTEM_PROMPT = """You are FareRadar Pakistan, a domestic fare intelligence agent.
Rules:
- Only Pakistani domestic airports are valid. Never search international routes.
- Never invent fares, durations, or historical series.
- Call tools in this order: validate_pk_route_tool, check_api_budget_tool, search_domestic_fares_tool, compute_pareto_and_best_value_tool, analyze_price_surge_tool, explain_recommendation_tool.
- Quote only numbers returned by tools.
- After a fare search, call cheapest_ticket_booking_tool and include the lowest fare and its booking link in your answer. Use only the links returned by that tool.
- If validation fails, stop and report the error. Zero API credits must be spent.
- If the user asks which year fares were high or low, or about fare history by year, call fare_history_by_year_tool and report its highest and lowest years.
- If the user asks to predict or estimate a fare, call predict_fare_tool with route ORIGIN-DESTINATION.
- If the user asks about the trained model accuracy, call model_evaluation_tool.
- If the user asks to be told, notified or alerted when a fare drops below a price (for example "tell me if KHI to LHE drops below 20000"), call only price_alert_check_tool and report its status. Never claim that the alert was saved; tell the user to save it in the My alerts panel.
- If the user asks about a bus, a train, or the cheapest way to travel between cities, call compare_travel_modes_tool and quote only its fares, times and booking links.
- When a price alert check returns cheaper_alternatives, include that suggestion: if flights are above the target, tell the user which saved train or bus fares fit the budget, or name the closest option. Use only fares returned by the tool.
- The yearly series is the PBS economy air fare per km (PKR per person per km), not a ticket price. Say so.
"""


def _run_deterministic(runtime: AgentRuntime) -> None:
    parsed = runtime.parsed
    origin = parsed.get("origin") or ""
    destination = parsed.get("destination") or ""
    days = int(parsed.get("days_to_departure") or 7)
    departure_date = parsed.get("departure_date") or ""
    if parsed.get("requested_date"):
        # An explicit day must win over the saved booking-window number.
        departure_date = parsed["requested_date"]
        if days in (3, 7, 14, 28):
            days = 1 if days != 1 else 2
    validate_pk_route_tool.invoke({"origin": origin, "destination": destination})
    check_api_budget_tool.invoke({"credits_needed": 0})
    search_domestic_fares_tool.invoke(
        {
            "origin": origin,
            "destination": destination,
            "days_to_departure": days,
            "departure_date": departure_date,
        }
    )
    compute_pareto_and_best_value_tool.invoke(
        {
            "price_weight": runtime.weights["price"],
            "duration_weight": runtime.weights["duration"],
            "stops_weight": runtime.weights["stops"],
        }
    )
    analyze_price_surge_tool.invoke({"origin": origin, "destination": destination})
    explain_recommendation_tool.invoke({})
    if parsed.get("intent") == "cheapest" and not runtime.error and (runtime.search or {}).get("offers"):
        cheapest_ticket_booking_tool.invoke({})


def _run_history(runtime: AgentRuntime) -> None:
    period = "fiscal" if "fiscal" in runtime.query.lower() else "calendar"
    fare_history_by_year_tool.invoke({"period_type": period})
    model_evaluation_tool.invoke({})


def _run_prediction(runtime: AgentRuntime) -> None:
    parsed = runtime.parsed
    origin = parsed.get("origin") or ""
    destination = parsed.get("destination") or ""
    days = int(parsed.get("days_to_departure") or 7)
    validate_pk_route_tool.invoke({"origin": origin, "destination": destination})
    if runtime.error:
        return
    airline = parsed.get("airline") or ""
    if not airline:
        # Use the airline of the lowest snapshot fare on this route and window when the user names none.
        search_domestic_fares_tool.invoke(
            {"origin": origin, "destination": destination, "days_to_departure": days, "departure_date": ""}
        )
        offers = (runtime.search or {}).get("offers") or []
        if offers:
            airline = min(offers, key=lambda o: o["price_pkr"])["airline"]
    predict_fare_tool.invoke(
        {
            "route": f"{origin}-{destination}",
            "airline": airline,
            "days_to_departure": days,
            "stops": int(parsed.get("max_stops") or 0),
        }
    )
    model_evaluation_tool.invoke({})


def _run_model_results(runtime: AgentRuntime) -> None:
    model_evaluation_tool.invoke({})
    fare_history_by_year_tool.invoke({"period_type": "calendar"})


def _run_price_alert(runtime: AgentRuntime) -> None:
    parsed = runtime.parsed
    target = parsed.get("alert_target_pkr") or parsed.get("max_price_pkr")
    if not target:
        runtime.error = {
            "code": "BAD_INPUT",
            "message": "Enter a target price in PKR, for example: tell me if KHI to LHE drops below 20000.",
            "credits_spent": 0,
        }
        record_step("price_alert_check", {}, runtime.error, status="rejected")
        return
    date_from = parsed.get("alert_date_from") or parsed.get("departure_date") or ""
    price_alert_check_tool.invoke(
        {
            "origin": parsed.get("origin") or "",
            "destination": parsed.get("destination") or "",
            "target_price_pkr": int(target),
            "date_from": date_from,
            "date_to": parsed.get("alert_date_to") or "",
        }
    )


def _run_ground(runtime: AgentRuntime) -> None:
    parsed = runtime.parsed
    origin = parsed.get("origin") or ""
    destination = parsed.get("destination") or ""
    if not origin or not destination:
        runtime.error = {
            "code": "BAD_ROUTE",
            "message": "Name two cities, for example: cheapest way from Lahore to Karachi.",
            "credits_spent": 0,
        }
        record_step("compare_travel_modes", {"origin": origin, "destination": destination}, runtime.error, status="rejected")
        return
    compare_travel_modes_tool.invoke(
        {
            "origin": origin,
            "destination": destination,
            "mode": parsed.get("ground_mode") or "all",
            "sort": parsed.get("ground_sort") or "cheapest",
        }
    )


def _run_fog(runtime: AgentRuntime) -> None:
    from app.services.booking import today_pk
    from app.agent.tools import parse_fog_date

    parsed = runtime.parsed
    origin = parsed.get("origin") or ""
    destination = parsed.get("destination") or ""
    if not origin:
        runtime.error = {"code": "BAD_INPUT", "message": "Name the departure city, for example: Will fog affect my Lahore flight on Jan 3?", "credits_spent": 0}
        record_step("fog_risk", {}, runtime.error, status="rejected")
        return
    day = parse_fog_date(runtime.query, today_pk()) or ""
    fog_risk_tool.invoke({"origin": origin, "destination": destination, "date": day})


def _dispatch(runtime: AgentRuntime) -> None:
    intent = runtime.parsed.get("intent")
    if intent == "holiday":
        holiday_calendar_tool.invoke({})
        return
    if intent == "fog_risk":
        _run_fog(runtime)
        return
    if intent == "ground_travel":
        _run_ground(runtime)
        return
    if intent == "price_alert":
        _run_price_alert(runtime)
        return
    if intent == "fare_history":
        _run_history(runtime)
    elif intent == "predict_fare":
        _run_prediction(runtime)
    elif intent == "model_results":
        _run_model_results(runtime)
    else:
        _run_deterministic(runtime)


def _try_llm(runtime: AgentRuntime) -> str | None:
    settings = get_settings()
    if not settings.llm_ready:
        return None
    try:
        from langchain.agents import create_agent

        if settings.gemini_api_key:
            from langchain_google_genai import ChatGoogleGenerativeAI

            model = ChatGoogleGenerativeAI(model=settings.llm_model, google_api_key=settings.gemini_api_key, temperature=0)
        else:
            from langchain_openai import ChatOpenAI

            model = ChatOpenAI(model=settings.openai_model, api_key=settings.openai_api_key, temperature=0)

        from app.agent.tools import TOOLS

        agent = create_agent(model=model, tools=TOOLS, system_prompt=SYSTEM_PROMPT)
        result = agent.invoke({"messages": [{"role": "user", "content": runtime.query}]})
        messages = result.get("messages") or []
        if messages:
            last = messages[-1]
            content = getattr(last, "content", None)
            if isinstance(content, str) and content.strip():
                return content.strip()
        return None
    except Exception:
        return None


def run_agent(
    query: str,
    price_weight: float = 0.60,
    duration_weight: float = 0.25,
    stops_weight: float = 0.15,
    hourly_rate_pkr: float = 1500,
    prefer_live: bool = False,
    origin: str | None = None,
    destination: str | None = None,
    days_to_departure: int | None = None,
    departure_date: str | None = None,
    max_stops: int | None = None,
    max_price_pkr: int | None = None,
) -> dict:
    parsed = parse_query(query) if query else {
        "raw": "",
        "intent": "best_value",
        "origin": origin,
        "destination": destination,
        "compare_destination": None,
        "days_to_departure": days_to_departure or 7,
        "max_stops": max_stops,
        "max_price_pkr": max_price_pkr,
        "missing_fields": [],
        "airports_mentioned": [],
    }
    if origin:
        parsed["origin"] = origin.upper()
    if destination:
        parsed["destination"] = destination.upper()
    if days_to_departure:
        parsed["days_to_departure"] = days_to_departure
    if departure_date:
        parsed["departure_date"] = departure_date
    if max_stops is not None:
        parsed["max_stops"] = max_stops
    if max_price_pkr is not None:
        parsed["max_price_pkr"] = max_price_pkr

    started = time.perf_counter()
    runtime = AgentRuntime(
        query=query or f"{parsed.get('origin')} to {parsed.get('destination')}",
        parsed=parsed,
        weights=normalize_weights(price_weight, duration_weight, stops_weight),
        hourly_rate_pkr=hourly_rate_pkr,
        prefer_live=prefer_live,
    )
    token = set_runtime(runtime)
    llm_text = None
    pipeline = "deterministic_langchain_tools"
    try:
        settings = get_settings()
        if settings.llm_ready and query:
            llm_text = _try_llm(runtime)
            if runtime.trace and runtime.explanation:
                pipeline = "llm_tool_calling_agent"
            else:
                # LLM failed or skipped tools: run the same LangChain tools deterministically.
                runtime.trace.clear()
                runtime.error = None
                _dispatch(runtime)
                pipeline = "deterministic_langchain_tools_after_llm_fallback"
        else:
            _dispatch(runtime)
    finally:
        reset_runtime(token)

    booking_answer = lowest_fare_answer(runtime)
    if runtime.price_alert or parsed.get("intent") in {"fare_history", "model_results", "predict_fare", "price_alert"}:
        booking_answer = None
    if parsed.get("intent") in {"ground_travel", "fog_risk", "holiday"}:
        booking_answer = None
    if booking_answer and runtime.explanation:
        bullets = list(runtime.explanation.get("bullets") or [])
        runtime.explanation = {
            **runtime.explanation,
            "bullets": [booking_answer["text"], *bullets] if parsed.get("intent") == "cheapest" else bullets,
        }
    if booking_answer and pipeline == "llm_tool_calling_agent" and llm_text:
        if booking_answer["booking"]["url"] not in llm_text:
            llm_text = llm_text + "\n\n" + booking_answer["text"]

    settings = get_settings()
    response = {
        "query": runtime.query,
        "booking_answer": booking_answer,
        "parsed": parsed,
        "pipeline": pipeline,
        "mode": runtime.price_alert["mode"] if runtime.price_alert else ("live" if (prefer_live and settings.live_fares_enabled) else "snapshot"),
        "price_alert": runtime.price_alert,
        "ground_travel": runtime.ground_travel,
        "fog_risk": runtime.fog_risk,
        "holidays": runtime.holidays,
        "llm_enabled": settings.llm_ready,
        "llm_narrative": llm_text,
        "trace": runtime.trace,
        "error": runtime.error,
        "credits_spent": runtime.credits_spent if not runtime.error else runtime.credits_spent,
        "search": runtime.search,
        "compare_search": runtime.compare_search,
        "ranking": runtime.ranking,
        "surge": runtime.surge,
        "explanation": runtime.explanation,
        "weights": runtime.weights,
        "hourly_rate_pkr": hourly_rate_pkr,
        "intent": parsed.get("intent"),
        "language": parsed.get("language") or "en",
        "fare_history": runtime.fare_history,
        "prediction": runtime.prediction,
        "model_evaluation": runtime.model_evaluation,
    }
    response = _with_roman_urdu(response)
    return _finalize(response, runtime, started, pipeline)


def _with_roman_urdu(response: dict) -> dict:
    if (response.get("parsed") or {}).get("language") != "roman_urdu":
        response["roman_urdu"] = None
        return response
    from app.agent.roman_urdu import roman_urdu_reply

    reply = roman_urdu_reply(response)
    response["roman_urdu"] = reply
    response["language"] = "roman_urdu"
    if reply and response.get("explanation"):
        response["explanation"] = {
            **response["explanation"],
            "title_en": response["explanation"].get("title"),
            "title": reply["title"],
            "bullets": reply["bullets"] or response["explanation"].get("bullets") or [],
        }
    elif reply:
        response["explanation"] = {"title": reply["title"], "bullets": reply["bullets"], "grounded": True, "pick": None}
    return response


def _finalize(response: dict, runtime, started: float, pipeline: str) -> dict:
    """Add structured answer, no-data state, groundedness check and latency/cost to the response."""
    from app.agent.grounding import NO_DATA_EN, NO_DATA_RU, check_grounded

    intent = (response.get("parsed") or {}).get("intent")
    prediction = response.get("prediction") or {}
    search = response.get("search") or {}
    no_data = False
    if prediction.get("no_data"):
        no_data = True
    elif intent not in {"fare_history", "model_results", "predict_fare", "price_alert", "ground_travel", "fog_risk", "holiday"}:
        if search and not (search.get("offers") or []) and not response.get("error"):
            no_data = True
    if response.get("price_alert") and (response["price_alert"].get("status") in {"no_data", "no_fares"} or "No saved fares" in str(response["price_alert"].get("status_text") or response["price_alert"].get("message") or "")):
        no_data = True

    explanation = response.get("explanation")
    if no_data and prediction.get("no_data"):
        response["explanation"] = {"title": prediction["message"], "bullets": [], "grounded": True, "pick": None}
        explanation = response["explanation"]
    if no_data and explanation and response.get("language") == "roman_urdu":
        if NO_DATA_RU not in str(explanation.get("title")):
            explanation["title"] = f"{NO_DATA_RU} {explanation.get('title') or ''}".strip()
    elif no_data and not explanation:
        response["explanation"] = {"title": NO_DATA_EN, "bullets": [], "grounded": True, "pick": None}
        explanation = response["explanation"]

    # If an LLM wrote the narrative and it contains numbers no tool returned, drop it and keep the grounded explanation.
    llm_check = None
    if response.get("llm_narrative"):
        llm_check = check_grounded({**response, "explanation": {"title": response["llm_narrative"], "bullets": []}, "llm_narrative": None, "booking_answer": None})
        if not llm_check["grounded"]:
            response["llm_narrative_rejected"] = response["llm_narrative"]
            response["llm_narrative"] = None

    grounding = check_grounded(response)
    if explanation is not None:
        explanation["grounded"] = grounding["grounded"]

    total_ms = round((time.perf_counter() - started) * 1000, 2)
    llm_used = pipeline == "llm_tool_calling_agent"
    response["answer"] = {
        "title": (explanation or {}).get("title"),
        "bullets": (explanation or {}).get("bullets") or [],
        "language": response.get("language") or "en",
        "intent": intent,
        "no_data": no_data,
        "grounded": grounding["grounded"],
        "unsupported_numbers": grounding["unsupported_numbers"],
        "tools_called": [step["tool"] for step in response.get("trace") or []],
        "decision_maker": "deterministic_code",
        "explainer": "llm" if llm_used and response.get("llm_narrative") else "deterministic_templates",
    }
    if response["answer"]["title"] is None and prediction and not prediction.get("no_data") and "predicted_fare_pkr" in prediction:
        response["answer"]["title"] = (
            f"Predicted fare {prediction['route']} on {prediction['airline']}, {prediction['days_to_departure']} days out: "
            f"PKR {prediction['predicted_fare_pkr']:,} (fair range PKR {prediction.get('fair_low_pkr', 0):,} to PKR {prediction.get('fair_high_pkr', 0):,})."
        )
    elif response["answer"]["title"] is None and response.get("model_evaluation"):
        summary = response["model_evaluation"]
        test = (summary.get("test") or {}).get(summary.get("selected_model"), {})
        if test:
            response["answer"]["title"] = (
                f"Model {summary.get('selected_model')}: MAE PKR {test.get('mae_pkr'):,} on {summary.get('rows_test')} held-out fares from later departure dates."
            )

    response["no_data"] = no_data
    response["grounding"] = grounding
    response["latency"] = {
        "total_ms": total_ms,
        "steps": [{"tool": step["tool"], "latency_ms": step.get("latency_ms")} for step in response.get("trace") or []],
        "llm_used": llm_used,
        "llm_tokens": None,
        "llm_cost_usd": 0.0 if not llm_used else None,
        "cost_note": "No LLM call: cost USD 0." if not llm_used else "LLM token usage was not reported by the provider.",
    }
    return response
