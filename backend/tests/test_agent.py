from fastapi.testclient import TestClient

from app.agent.parser import parse_query
from app.main import app
from app.services.data_store import load_fares

client = TestClient(app)


def test_parser_example_prompts():
    best = parse_query("Best value flight from Karachi to Lahore 7 days out")
    assert best["origin"] == "KHI"
    assert best["destination"] == "LHE"
    assert best["days_to_departure"] == 7
    assert best["intent"] == "best_value"

    cheap = parse_query("Cheapest nonstop flight from Lahore to Karachi under 30,000 PKR")
    assert cheap["origin"] == "LHE"
    assert cheap["destination"] == "KHI"
    assert cheap["max_stops"] == 0
    assert cheap["max_price_pkr"] == 30000
    assert cheap["intent"] == "cheapest"

    surge = parse_query("Why are flights from Karachi to Multan spiking this week?")
    assert surge["origin"] == "KHI"
    assert surge["destination"] == "MUX"
    assert surge["intent"] == "surge"

    compare = parse_query("Compare Islamabad to Skardu vs Gilgit")
    assert compare["origin"] == "ISB"
    assert compare["destination"] == "KDU"
    assert compare["compare_destination"] == "GIL"
    assert compare["intent"] == "compare"


def test_agent_pipeline_trace_and_grounded_pick():
    response = client.post(
        "/api/agent/query",
        json={"query": "Best value flight from Karachi to Lahore 7 days out"},
    )
    assert response.status_code == 200
    body = response.json()
    tools = [step["tool"] for step in body["trace"]]
    assert tools == [
        "validate_pk_route",
        "check_api_budget",
        "search_domestic_fares",
        "compute_pareto_and_best_value",
        "analyze_price_surge",
        "explain_recommendation",
    ]
    pick = body["ranking"]["pick"]
    snapshot_prices = {
        row["price_pkr"]
        for row in load_fares()
        if row["route"] == "KHI-LHE" and row["days_to_departure"] == 7
    }
    assert pick["price_pkr"] in snapshot_prices
    assert pick["currency"] == "PKR"
    assert pick["source_label"]
    assert pick["retrieved_at"]
    assert body["explanation"]["grounded"] is True
    assert "credits_spent" not in body  # credit counts are not public
    assert body["mode"] == "snapshot"


def test_agent_rejects_dubai_with_zero_credits():
    response = client.post("/api/agent/query", json={"query": "Flights from LHE to DXB 7 days out"})
    body = response.json()
    assert body["error"]["code"] == "DOMESTIC_ONLY"
    assert "credits_spent" not in body  # credit counts are not public
    assert body["trace"][0]["tool"] == "validate_pk_route"
    assert body["trace"][0]["status"] == "rejected"
    search_step = next(step for step in body["trace"] if step["tool"] == "search_domestic_fares")
    assert search_step["status"] == "skipped"


def test_snapshot_search_returns_real_pkr_fields():
    response = client.post(
        "/api/searches",
        json={"origin": "KHI", "destination": "ISB", "days_to_departure": 28},
    )
    assert response.status_code == 200
    body = response.json()
    offers = body["search"]["offers"]
    assert offers
    for offer in offers:
        assert offer["currency"] == "PKR"
        assert offer["airline"]
        assert offer["duration_minutes"] > 0
        assert offer["departure_date"] == "2027-01-30"
        assert "2027-01-02" in offer["retrieved_at"]
        assert offer["freshness_status"] == "snapshot"
        assert offer["last_verified_label"].startswith("Last verified 2027-01-02")
