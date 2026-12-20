from __future__ import annotations

from app.agent.context import AgentRuntime, reset_runtime, set_runtime
from app.agent.parser import parse_query
from app.agent.tools import (
    analyze_price_surge_tool,
    check_api_budget_tool,
    compute_pareto_and_best_value_tool,
    explain_recommendation_tool,
    search_domestic_fares_tool,
    validate_pk_route_tool,
)
from app.core.config import get_settings
from app.services.ranking import normalize_weights

SYSTEM_PROMPT = """You are FareRadar Pakistan, a domestic fare intelligence agent.
Rules:
- Only Pakistani domestic airports are valid. Never search international routes.
- Never invent fares, durations, or historical series.
- Call tools in this order: validate_pk_route_tool, check_api_budget_tool, search_domestic_fares_tool, compute_pareto_and_best_value_tool, analyze_price_surge_tool, explain_recommendation_tool.
- Quote only numbers returned by tools.
- If validation fails, stop and report the error. Zero API credits must be spent.
"""


def _run_deterministic(runtime: AgentRuntime) -> None:
    parsed = runtime.parsed
    origin = parsed.get("origin") or ""
    destination = parsed.get("destination") or ""
    days = int(parsed.get("days_to_departure") or 7)
    validate_pk_route_tool.invoke({"origin": origin, "destination": destination})
    check_api_budget_tool.invoke({"credits_needed": 0})
    search_domestic_fares_tool.invoke(
        {
            "origin": origin,
            "destination": destination,
            "days_to_departure": days,
            "departure_date": parsed.get("departure_date") or "",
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
                _run_deterministic(runtime)
                pipeline = "deterministic_langchain_tools_after_llm_fallback"
        else:
            _run_deterministic(runtime)
    finally:
        reset_runtime(token)

    settings = get_settings()
    return {
        "query": runtime.query,
        "parsed": parsed,
        "pipeline": pipeline,
        "mode": "live" if (prefer_live and settings.live_fares_enabled) else "snapshot",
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
    }
