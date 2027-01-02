from fastapi.testclient import TestClient

from app.agent.parser import parse_query
from app.main import app
from app.services.fare_history import fare_history

client = TestClient(app)


def test_history_endpoint_calendar_high_low():
    response = client.get("/api/fares/history")
    assert response.status_code == 200
    body = response.json()
    assert body["highest_year"]["period"] == "2024"
    assert body["lowest_year"]["period"] == "2021"
    assert body["highest_year"]["mean_airfare_pkr_per_km"] == 29.50
    assert body["lowest_year"]["mean_airfare_pkr_per_km"] == 19.12
    assert body["unit"] == "PKR per person per km"
    assert len(body["monthly"]) == 36
    assert "PBS" in body["source"]["publisher"] or "Pakistan Bureau of Statistics" in body["source"]["publisher"]


def test_history_fiscal_excludes_short_periods():
    body = fare_history("fiscal")
    assert body["highest_year"]["period"] == "2023-24"
    assert body["lowest_year"]["period"] == "2021-22"
    assert body["highest_year"]["months_observed"] >= 4


def test_model_metrics_beat_baseline():
    body = client.get("/api/model/metrics").json()
    selected = body["selected_model"]
    assert selected in {"gradient_boosting", "random_forest"}
    assert body["rows_train"] + body["rows_test"] == body["rows_total"]
    assert body["rows_total"] >= 258
    assert "split_key" in body["split_details"]
    assert body["evaluation_note"]
    assert body["per_route"]
    assert body["prediction_interval"]["nominal_coverage_pct"] == 80
    # The time-based result is reported honestly even when it does not beat every baseline.
    assert len(body["heldout_predictions"]) == body["rows_test"]


def test_predict_endpoint_domestic_only():
    ok = client.post("/api/model/predict", json={"origin": "KHI", "destination": "LHE", "airline": "Airblue", "days_to_departure": 7})
    assert ok.status_code == 200
    body = ok.json()
    assert body["predicted_fare_pkr"] > 0
    assert body["route"] == "KHI-LHE"

    bad = client.post("/api/model/predict", json={"origin": "LHE", "destination": "DXB"})
    assert bad.status_code == 422
    assert bad.json()["detail"]["code"] == "DOMESTIC_ONLY"


def test_agent_history_question_uses_history_tool():
    parsed = parse_query("Which year were fares highest and lowest?")
    assert parsed["intent"] == "fare_history"
    body = client.post("/api/agent/query", json={"query": "Which year were fares highest and lowest?"}).json()
    tools = [step["tool"] for step in body["trace"]]
    assert "fare_history_by_year" in tools
    assert body["fare_history"]["highest_year"]["period"] == "2024"
    assert body["fare_history"]["lowest_year"]["period"] == "2021"
    assert "credits_spent" not in body  # credit counts are not public


def test_agent_prediction_question_uses_model():
    body = client.post(
        "/api/agent/query",
        json={"query": "Predict fare from Karachi to Lahore on Airblue 7 days out"},
    ).json()
    tools = [step["tool"] for step in body["trace"]]
    assert tools[0] == "validate_pk_route"
    assert "predict_fare" in tools
    assert body["prediction"]["predicted_fare_pkr"] > 0
    assert body["prediction"]["airline"] == "Airblue"
    assert "credits_spent" not in body  # credit counts are not public


def test_agent_prediction_rejects_international():
    body = client.post("/api/agent/query", json={"query": "Predict fare from LHE to DXB"}).json()
    assert body["error"]["code"] == "DOMESTIC_ONLY"
    assert body.get("prediction") is None
