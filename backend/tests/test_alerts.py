from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.agent.tools import TOOLS, price_alert_check_tool
from app.core.config import get_settings
from app.main import app
from app.providers.serpapi import ProviderError, normalize_serpapi
from app.services import alerts
from app.services.data_store import load_fares

client = TestClient(app)


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "serpapi_api_key", "")
    monkeypatch.setattr(settings, "llm_enabled", False)
    monkeypatch.setattr(alerts, "today_pk", lambda: date(2027, 1, 1))
    alerts._cache.clear()
    yield
    alerts._cache.clear()


def alert(target=27000, **extra):
    return {"id": "one", "origin": "KHI", "destination": "LHE", "target_price_pkr": target, **extra}


def check(*items):
    response = client.post("/api/alerts/check", json={"alerts": list(items)})
    assert response.status_code == 200, response.text
    return response.json()


def recorded(days):
    from app.providers.snapshot import latest_route_rows

    return [
        f["price_pkr"]
        for f in latest_route_rows("KHI", "LHE")
        if f["departure_date"] in days
    ]


def test_alert_below_and_above_target_use_recorded_fares():
    fare = min(recorded(["2027-01-05"]))
    body = check(
        alert(fare + 1000, id="below", departure_date="2027-01-05"),
        alert(fare - 1000, id="watching", date_from="2027-01-05"),
        alert(fare, id="equal", date_from="2027-01-05", date_to="2027-01-05"),
    )
    below, watching, equal = body["results"]
    assert body["mode"] == "snapshot"
    assert "credits_spent" not in body  # credit counts are not public
    assert [r["id"] for r in body["results"]] == ["below", "watching", "equal"]
    assert fare == 22460
    assert below["status"] == "below_target"
    assert below["message"].startswith("Below target now: PKR 22,460 on ")
    assert below["message"].endswith(", 2027-01-05")
    assert below["cheapest"]["booking"]["url"].startswith("https://")
    assert watching["status"] == "watching"
    assert watching["message"] == "Watching: cheapest is PKR 22,460, PKR 1,000 above your target"
    assert equal["status"] == "watching"
    assert all(r["cheapest"]["price_pkr"] == fare for r in body["results"])


def test_alert_any_date_and_inclusive_range_skip_past_flights():
    any_date = check(alert())["results"][0]
    days = ["2027-01-05", "2027-01-09", "2027-01-16", "2027-01-30"]
    assert any_date["dates_checked"] == days
    assert any_date["cheapest"]["price_pkr"] == min(recorded(days))

    ranged = check(alert(date_from="2026-12-23", date_to="2027-01-05"))["results"][0]
    assert ranged["dates_checked"] == ["2027-01-05"]
    assert ranged["cheapest"]["price_pkr"] == min(recorded(["2027-01-05"]))


@pytest.mark.parametrize("extra", [
    {"departure_date": "2027-01-04"},
    {"departure_date": "2026-12-23"},
    {"origin": "GWD", "destination": "MFG"},
])
def test_alert_without_matching_fares_does_not_invent_prices(extra):
    result = check(alert(**extra))["results"][0]
    assert result["status"] == "no_fares"
    assert result["cheapest"] is None
    assert "PKR" not in result["message"]


@pytest.mark.parametrize("extra", [
    {"target_price_pkr": 0},
    {"target_price_pkr": -5},
    {"target_price_pkr": True},
    {"target_price_pkr": 10.5},
    {"origin": "DXB"},
    {"destination": "KHI"},
    {"date_from": "2027-02-30"},
    {"date_from": "2027-01-17", "date_to": "2027-01-03"},
    {"departure_date": "2027-01-03", "date_from": "2027-01-03"},
])
def test_alert_rejects_invalid_input(extra):
    item = {**alert(), **extra}
    assert client.post("/api/alerts/check", json={"alerts": [item]}).status_code == 422


def test_alert_batch_limits():
    assert check()["results"] == []
    response = client.post("/api/alerts/check", json={"alerts": [alert()] * (alerts.MAX_ALERTS + 1)})
    assert response.status_code == 422


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setattr(get_settings(), "serpapi_api_key", "test-key")
    calls = []
    sample = load_fares()[0]

    def fake_live(origin, destination, day):
        calls.append((origin, destination, day))
        payload = {"best_flights": [{
            "price": sample["price_pkr"],
            "flights": [{
                "airline": sample["airline"],
                "departure_airport": {"time": f"{day} 08:00"},
                "arrival_airport": {"time": f"{day} 10:00"},
            }],
            "booking_token": "token-abc",
        }]}
        return {"offers": normalize_serpapi(payload, origin, destination, day)}

    monkeypatch.setattr(alerts, "search_live", fake_live)
    return calls, sample


def test_live_alerts_share_provider_and_reuse_recent_results(live):
    calls, sample = live
    body = check(
        alert(sample["price_pkr"] + 1, id="a", date_from="2027-01-10", date_to="2027-01-11"),
        alert(sample["price_pkr"] - 1, id="b", departure_date="2027-01-10"),
        alert(id="c"),
    )
    assert body["mode"] == "live"
    assert calls == [
        ("KHI", "LHE", "2027-01-10"),
        ("KHI", "LHE", "2027-01-11"),
        ("KHI", "LHE", "2027-01-08"),
    ]
    assert "credits_spent" not in body  # credit counts are not public
    assert body["results"][0]["status"] == "below_target"
    assert body["results"][0]["cheapest"]["booking"]["lookup_url"].startswith("/api/fares/booking?")
    assert body["results"][1]["status"] == "watching"

    again = check(alert(departure_date="2027-01-10"))
    assert "credits_spent" not in again  # credit counts are not public
    assert len(calls) == 3


def test_live_alert_errors_and_limits(live, monkeypatch):
    calls, _ = live

    invalid = client.post("/api/alerts/check", json={"alerts": [
        alert(), alert(destination="DXB"),
    ]})
    assert invalid.status_code == 422
    assert calls == []

    long_range = check(alert(date_from="2027-01-03", date_to="2027-01-17"))["results"][0]
    assert long_range["status"] == "error"
    assert calls == []

    def fail(*args):
        raise ProviderError("PROVIDER_ERROR", "SerpApi request failed.")

    monkeypatch.setattr(alerts, "search_live", fail)
    # v2: when the live provider fails, the alert falls back to the last verified saved fares.
    failed = check(alert())["results"][0]
    assert failed["status"] != "error"
    assert failed["mode"] == "snapshot"
    assert failed["live_fallback"] is True
    assert "last verified saved fares" in failed["message"]

    from app.services.budget import BudgetExceeded

    def no_budget(*args, **kwargs):
        raise BudgetExceeded("Monthly SerpApi budget exhausted.", {})

    monkeypatch.setattr(alerts, "reserve_credits", no_budget)
    limited = check(alert())
    assert limited["results"][0]["status"] != "error"
    assert limited["results"][0]["mode"] == "snapshot"
    assert "credits_spent" not in limited  # credit counts are not public


@pytest.mark.parametrize("query,status", [
    ("tell me if KHI to LHE drops below 20000", "watching"),
    ("Notify me when Karachi to Lahore goes under PKR 27k on 2027-01-05", "below_target"),
    ("Alert me if Karachi to Lahore falls below 27,000 between 2027-01-04 and 2027-01-06", "below_target"),
])
def test_agent_answers_price_alert_questions_without_llm(query, status):
    response = client.post("/api/agent/query", json={"query": query})
    assert response.status_code == 200
    body = response.json()
    assert body["error"] is None
    assert body["intent"] == "price_alert"
    assert [step["tool"] for step in body["trace"]] == ["price_alert_check"]
    assert body["price_alert"]["status"] == status
    assert body["explanation"]["title"] == body["price_alert"]["message"]
    assert "credits_spent" not in body  # credit counts are not public
    assert body["booking_answer"] is None
    if status == "below_target":
        assert body["price_alert"]["cheapest"]["price_pkr"] == min(recorded(["2027-01-05"]))


def test_price_alert_tool_is_registered_and_invokable():
    from app.agent.context import AgentRuntime, reset_runtime, set_runtime
    import json

    assert "price_alert_check_tool" in [tool.name for tool in TOOLS]
    runtime = AgentRuntime(
        query="", parsed={}, weights={}, hourly_rate_pkr=1500, prefer_live=False,
    )
    token = set_runtime(runtime)
    try:
        output = json.loads(price_alert_check_tool.invoke({
            "origin": "Karachi",
            "destination": "Lahore",
            "target_price_pkr": 27000,
            "date_from": "2027-01-05",
        }))
    finally:
        reset_runtime(token)
    assert output["status"] == "below_target"
    assert output["cheapest"]["price_pkr"] == min(recorded(["2027-01-05"]))
    assert output["cheapest"]["booking_url"].startswith("https://")


@pytest.mark.parametrize("query", [
    "tell me if KHI to DXB drops below 20000",
    "tell me if KHI to LHE drops below",
    "tell me if fares drop below 20000",
    "alert me if KHI to LHE drops below 20000 on 2027-02-30",
])
def test_agent_rejects_incomplete_or_invalid_price_alerts(query):
    response = client.post("/api/agent/query", json={"query": query})
    assert response.status_code == 200
    body = response.json()
    assert body["error"]
    assert "credits_spent" not in body  # credit counts are not public
