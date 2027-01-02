from fastapi.testclient import TestClient

from app.agent.orchestrator import run_agent
from app.agent.parser import parse_query
from app.agent.tools import TOOLS
from app.main import app
from app.services.ground import load_ground, search_ground

client = TestClient(app)


def test_every_row_has_source_and_collection_date():
    data = load_ground()
    assert data["collected_on"] == "2027-01-01"
    assert data["services"]
    for row in data["services"]:
        assert row["source_url"].startswith("https://")
        assert row["collected_on"] == "2027-01-01"
        assert row["source_observed"]
        assert row["booking_url"].startswith("https://")
        assert row["mode"] in {"bus", "train"}


def test_known_train_fares_match_source():
    rows = search_ground("train", "KHI", "LHE")["services"]
    green = next(r for r in rows if r["service_number"] == "5UP")
    fares = {f["class"]: f["fare_pkr"] for f in green["fares"]}
    assert green["service_name"] == "Green Line"
    assert green["departure_time"] == "22:00"
    assert fares["Economy"] == 5600
    assert fares["AC Business"] == 14600
    tezgam = next(r for r in rows if r["service_number"] == "7UP")
    assert {f["class"]: f["fare_pkr"] for f in tezgam["fares"]}["AC Sleeper"] == 14850


def test_cheapest_and_fastest_sort():
    cheap = search_ground("train", "LHE", "RWP", "cheapest")["services"]
    prices = [r["lowest_fare_pkr"] for r in cheap]
    assert prices == sorted(prices)
    assert prices[0] == 1100
    fast = search_ground("train", "LHE", "RWP", "fastest")["services"]
    durations = [r["duration_minutes"] for r in fast]
    assert durations == sorted(durations)
    assert fast[0]["service_name"] == "Islamabad Express"
    assert fast[0]["duration_minutes"] == 255


def test_islamabad_alias_and_unconfirmed_fields_stay_blank():
    via_isb = search_ground("train", "LHE", "ISB")
    via_rwp = search_ground("train", "Lahore", "Rawalpindi")
    assert via_isb["count"] == via_rwp["count"] == 9
    buses = search_ground("bus", "LHE", "KHI")["services"]
    daewoo = next(b for b in buses if b["operator"] == "Daewoo Express")
    assert daewoo["fares"] == []
    assert daewoo["lowest_fare_pkr"] is None
    assert daewoo["departure_time"] is None
    faisal = next(b for b in buses if b["operator"] == "Faisal Movers")
    assert {f["class"]: f["fare_pkr"] for f in faisal["fares"]} == {"Economy": 7250, "Business": 9700}
    assert faisal["departure_time"] is None


def test_return_fares_only_when_source_says_same():
    back = search_ground("train", "RWP", "KHI")["services"]
    assert back and all(r["lowest_fare_pkr"] is None for r in back)
    multan = search_ground("train", "MUX", "KHI")["services"]
    assert multan and all(r["lowest_fare_pkr"] == 2750 for r in multan if r["service_name"] in {"Awam Express", "Hazara Express"})
    peshawar = search_ground("train", "RWP", "PEW")["services"]
    assert peshawar and all(not r["fares"] for r in peshawar)


def test_ground_endpoints():
    res = client.get("/api/ground/search", params={"mode": "bus", "origin": "LHE", "destination": "RWP", "sort": "cheapest"})
    assert res.status_code == 200
    body = res.json()
    assert body["count"] == 3
    assert body["services"][0]["operator"] == "Niazi Express"
    bad = client.get("/api/ground/search", params={"mode": "train", "origin": "LHE", "destination": "DXB"})
    assert bad.status_code == 422
    same = client.get("/api/ground/compare", params={"origin": "LHE", "destination": "LHE"})
    assert same.status_code == 422
    cov = client.get("/api/ground/coverage").json()
    assert cov["services"] == len(load_ground()["services"])


def test_compare_all_modes():
    body = client.get("/api/ground/compare", params={"origin": "LHE", "destination": "KHI"}).json()
    assert body["modes"]["train"]["price_pkr"] == 3750
    assert body["modes"]["bus"]["price_pkr"] == 7250
    assert body["modes"]["flight"]["price_pkr"] == 22460  # freshest snapshot, collected 2027-01-02
    assert body["cheapest_mode"] == "train"
    assert body["fastest_mode"] == "flight"
    for mode in body["modes"].values():
        assert mode["booking_url"].startswith("https://")


def test_agent_answers_across_modes():
    assert "compare_travel_modes_tool" in {t.name for t in TOOLS}
    parsed = parse_query("cheapest way from Lahore to Karachi")
    assert parsed["intent"] == "ground_travel"
    result = run_agent("cheapest way from Lahore to Karachi")
    assert result["intent"] == "ground_travel"
    assert result["ground_travel"]["cheapest_mode"] == "train"
    assert "Cheapest saved way from Lahore to Karachi: train, PKR 3,750" == result["explanation"]["title"]
    assert result["booking_answer"] is None
    train = run_agent("train from Lahore to Rawalpindi")
    assert train["parsed"]["ground_mode"] == "train"
    assert "Islamabad Express 107UP" in train["explanation"]["title"]
    assert any(step["tool"] == "compare_travel_modes" for step in train["trace"])
    flight = run_agent("cheapest ticket Karachi to Lahore")
    assert flight["intent"] == "cheapest"
    assert flight["ground_travel"] is None
