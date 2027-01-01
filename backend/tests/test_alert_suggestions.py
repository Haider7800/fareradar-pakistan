from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.services import alert_suggestions, alerts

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


def check(target, origin="KHI", destination="LHE"):
    response = client.post(
        "/api/alerts/check",
        json={"alerts": [{"id": "a", "origin": origin, "destination": destination, "target_price_pkr": target}]},
    )
    assert response.status_code == 200
    return response.json()["results"][0]


def test_alert_suggests_ground_fares_within_budget_cheapest_first():
    result = check(5000)
    assert result["status"] == "watching"
    s = result["cheaper_alternatives"]
    assert s["title"] == "Cheaper ways within your budget"
    assert s["status"] == "within_budget"
    assert s["closest"] is None
    prices = [o["fare_pkr"] for o in s["options"]]
    assert prices == sorted(prices)
    assert prices == [3750, 3750, 3750, 3750, 4900, 4900]
    first = s["options"][0]
    assert first["mode"] == "train"
    assert first["name"] == "Allama Iqbal Express 9UP"
    assert first["class"] == "Economy"
    assert first["duration_text"]
    assert first["booking_url"].startswith("https://")
    assert first["source_url"].startswith("https://")
    assert first["collected_on"] == "2027-01-01"
    assert all(o["mode"] == "train" for o in s["options"])
    assert "train ticket" in result["notification_text"]
    assert check(3750)["cheaper_alternatives"]["status"] == "within_budget"


def test_alert_keeps_route_direction_and_maps_islamabad():
    reverse = check(8000, "LHE", "KHI")["cheaper_alternatives"]
    buses = [o for o in reverse["options"] if o["mode"] == "bus"]
    assert [(b["operator"], b["fare_pkr"]) for b in buses] == [("Faisal Movers", 7250)]
    assert all(o["service_number"].endswith("DN") for o in reverse["options"] if o["mode"] == "train")
    isb = check(2500, "LHE", "ISB")["cheaper_alternatives"]
    assert isb["destination"] == "RWP"
    assert isb["status"] == "within_budget"
    assert {o["mode"] for o in isb["options"]} == {"bus", "train"}


def test_alert_shows_single_closest_option_above_budget():
    result = check(3000, "LHE", "KHI")
    s = result["cheaper_alternatives"]
    assert s["status"] == "closest"
    assert s["options"] == []
    assert s["closest"]["fare_pkr"] == 3750
    assert s["message"] == "Closest: Train Allama Iqbal Express 10DN Economy, PKR 3,750, PKR 750 above your budget"
    assert result["notification_text"] is None
    forward = check(3000)["cheaper_alternatives"]
    assert forward["closest"]["name"] == "Allama Iqbal Express 9UP"
    assert forward["closest"]["above_budget_pkr"] == 750


def test_alert_says_when_no_ground_data_exists():
    s = check(3000, "ISB", "GIL")["cheaper_alternatives"]
    assert s["status"] == "no_data"
    assert s["options"] == []
    assert s["closest"] is None
    assert s["message"] == "No bus or train data is saved for Islamabad / Rawalpindi to Gilgit."


@pytest.mark.parametrize("blank", [[], [{"class": "Economy", "fare_pkr": None}], [{"class": "Economy", "fare_pkr": 0}], [{"class": "Economy"}]])
def test_blank_fares_are_never_suggested(monkeypatch, blank):
    result = check(20000)
    assert all(o["operator"] != "Daewoo Express" for o in result["cheaper_alternatives"]["options"])
    monkeypatch.setattr(
        alert_suggestions,
        "load_ground",
        lambda: {
            "cities": [{"code": "KHI", "name": "Karachi"}, {"code": "LHE", "name": "Lahore"}],
            "services": [{
                "id": "bus-daewoo-KHI-LHE", "mode": "bus", "operator": "Daewoo Express",
                "origin": "KHI", "destination": "LHE", "fares": blank,
                "booking_url": "https://daewoo.com.pk/", "source_url": "https://pakera.pk/",
                "collected_on": "2027-01-01",
            }],
        },
    )
    result = check(5000)
    s = result["cheaper_alternatives"]
    assert s["status"] == "no_data"
    assert s["options"] == []
    assert s["closest"] is None
    assert "No confirmed bus or train fares" in s["message"]
    assert result["notification_text"] is None


def test_no_ground_suggestions_when_flight_is_within_target():
    result = check(50000)
    assert result["status"] == "below_target"
    assert result["cheaper_alternatives"] is None


@pytest.mark.parametrize("target,expected", [
    (5000, "We suggest you buy a train ticket"),
    (3000, "Closest: Train Allama Iqbal Express 9UP Economy"),
])
def test_agent_alert_includes_ground_suggestion(target, expected):
    body = client.post("/api/agent/query", json={"query": f"tell me if KHI to LHE drops below {target}"}).json()
    assert body["error"] is None
    assert body["intent"] == "price_alert"
    text = " ".join(body["explanation"]["bullets"])
    assert "Cheaper ways within your budget" in text
    assert expected in text
    assert "Daewoo" not in text
    assert body["trace"][0]["output"]["cheaper_alternatives"]["status"] in {"within_budget", "closest"}
