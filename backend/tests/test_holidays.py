from datetime import date

from fastapi.testclient import TestClient

from app.main import app
from app.services.holidays import holiday_calendar

client = TestClient(app)


def test_holiday_dates_and_sources():
    data = holiday_calendar(date(2027, 1, 1))
    by_id = {h["id"]: h for h in data["holidays"]}
    assert by_id["eid_fitr"]["date"] == "2027-03-10"
    assert by_id["eid_adha"]["date"] == "2027-05-17"
    assert by_id["ramadan"]["date"] == "2027-02-08"
    assert by_id["ashura"]["date"] == "2027-06-15"
    assert by_id["independence"]["date"] == "2027-08-14"
    assert by_id["quaid"]["date"] == "2027-12-25"
    assert by_id["pakistan_day"]["date"] == "2027-03-23"
    assert by_id["labour_day"]["date"] == "2027-05-01"
    assert by_id["iqbal"]["date"] == "2027-11-09"
    assert "moon sighting" in by_id["eid_fitr"]["status"]
    assert by_id["eid_fitr"]["travel_rush_from"] == "2027-03-05"
    assert by_id["eid_fitr"]["travel_rush_to"] == "2027-03-09"
    assert all(h["source_url"].startswith("https://") for h in data["holidays"])
    assert client.get("/api/holidays").status_code == 200


def test_pbs_comparison_is_honest():
    pbs = holiday_calendar(date(2027, 1, 1))["pbs_comparison"]
    assert "does not show a clear Eid surge" in pbs["conclusion"]
    assert pbs["eid_al_fitr"]["months"]


def test_agent_answers_eid_question():
    body = client.post("/api/agent/query", json={"query": "Is Eid coming, should I book now?"}).json()
    assert body["intent"] == "holiday"
    assert body["error"] is None
    assert "Eid al-Fitr" in body["explanation"]["title"]
    assert any("moon sighting" in body["explanation"]["title"] for _ in [0])
    assert any(step["tool"] == "holiday_calendar" for step in body["trace"])
