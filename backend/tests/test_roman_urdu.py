from fastapi.testclient import TestClient

from datetime import timedelta

from app.agent.parser import parse_query
from app.services.booking import today_pk
from app.main import app

client = TestClient(app)


def ask(query: str) -> dict:
    return client.post("/api/agent/query", json={"query": query}).json()


def test_roman_urdu_cheapest_route():
    parsed = parse_query("Lahore se Karachi sab se sasta ticket")
    assert parsed["language"] == "roman_urdu"
    assert parsed["intent"] == "cheapest"
    assert parsed["origin"] == "LHE"
    assert parsed["destination"] == "KHI"
    body = ask("Lahore se Karachi sab se sasta ticket")
    assert body["language"] == "roman_urdu"
    assert "sab se sasta" in body["explanation"]["title"]
    assert "PKR" in body["explanation"]["title"]


def test_kal_destination_only_asks_for_cities():
    parsed = parse_query("kal Islamabad jana hai")
    assert parsed["language"] == "roman_urdu"
    assert parsed["origin"] == "ISB"
    assert parsed["requested_date"] == (today_pk() + timedelta(days=1)).isoformat()
    body = ask("kal Islamabad jana hai")
    assert "Shehar" in body["explanation"]["title"]


def test_train_fare_pindi_alias():
    parsed = parse_query("train ka kiraya Lahore se Pindi")
    assert parsed["intent"] == "ground_travel"
    assert parsed["ground_mode"] == "train"
    assert parsed["origin"] == "LHE"
    assert parsed["destination"] == "RWP"
    body = ask("train ka kiraya Lahore se Pindi")
    assert "train ka kiraya" in body["explanation"]["title"]
    assert "PKR" in body["explanation"]["title"]


def test_budget_se_kam():
    parsed = parse_query("Lahore se Karachi 5000 se kam")
    assert parsed["max_price_pkr"] == 5000
    body = ask("Lahore se Karachi 5000 se kam")
    assert "5,000 se kam" in body["explanation"]["title"]


def test_budget_that_matches_a_saved_fare():
    body = ask("Karachi se Lahore 40000 se kam")
    assert body["parsed"]["max_price_pkr"] == 40000
    pick_price = None
    offers = (body.get("search") or {}).get("offers") or []
    assert offers
    assert all(offer["price_pkr"] < 40000 for offer in offers)
    assert "Budget" in " ".join(body["explanation"]["bullets"])


def test_agle_hafte_sets_next_week():
    parsed = parse_query("agle hafte Lahore se Karachi sasta ticket")
    assert parsed["requested_date"] == (today_pk() + timedelta(days=7)).isoformat()
    assert parsed["intent"] == "cheapest"
    body = ask("agle hafte Lahore se Karachi sasta ticket")
    assert "agle hafte" in " ".join(body["explanation"]["bullets"])
    assert any(o["departure_date"] in " ".join(body["explanation"]["bullets"]) for o in (body.get("search") or {}).get("offers") or [])


def test_short_aliases_lhr_and_khi():
    parsed = parse_query("Lhr se Khi flight")
    assert parsed["origin"] == "LHE"
    assert parsed["destination"] == "KHI"
    assert parsed["language"] == "roman_urdu"


def test_uppercase_lhr_stays_heathrow():
    parsed = parse_query("flights from LHR to Karachi")
    assert parsed["origin"] == "LHR"


def test_isloo_alias():
    parsed = parse_query("Isloo se Lahore sasta ticket")
    assert parsed["origin"] == "ISB"
    assert parsed["destination"] == "LHE"


def test_is_jummay():
    parsed = parse_query("is jummay Karachi se Lahore")
    assert parsed["requested_date"] == (today_pk() + timedelta(days=(4 - today_pk().weekday()) % 7)).isoformat()
    assert parsed["origin"] == "KHI"
    assert parsed["destination"] == "LHE"


def test_parson_and_cheapest():
    parsed = parse_query("parson Lahore se Karachi sasta ticket")
    assert parsed["requested_date"] == (today_pk() + timedelta(days=2)).isoformat()
    assert parsed["intent"] == "cheapest"


def test_aaj_bus():
    parsed = parse_query("aaj bus Lahore se Islamabad")
    assert parsed["intent"] == "ground_travel"
    assert parsed["ground_mode"] == "bus"
    assert parsed["requested_date"] == today_pk().isoformat()
    body = ask("aaj bus Lahore se Islamabad")
    assert "bus ka kiraya" in body["explanation"]["title"]


def test_jaldi_means_fastest():
    parsed = parse_query("Karachi se Lahore jaldi flight")
    assert parsed["intent"] == "fastest"


def test_jahaz_is_a_flight_question():
    parsed = parse_query("kal Lahore se Karachi jahaz")
    assert parsed["origin"] == "LHE"
    assert parsed["destination"] == "KHI"
    assert parsed["requested_date"] == (today_pk() + timedelta(days=1)).isoformat()
    body = ask("kal Lahore se Karachi jahaz")
    assert body["explanation"]["title"].startswith(("Lahore se Karachi", "Mere paas is ke liye saved data nahi hai"))


def test_roman_urdu_eid_question():
    body = ask("Eid kab hai, abhi book karun?")
    assert body["intent"] == "holiday"
    assert body["language"] == "roman_urdu"
    assert "Eid al-Fitr" in body["explanation"]["title"]
    assert "moon sighting" in body["explanation"]["title"]


def test_roman_urdu_fog_question():
    body = ask("kya dhund Lahore flight ko affect karegi 3 January?")
    assert body["intent"] == "fog_risk"
    assert "dhund" in body["explanation"]["title"]
    assert "High" in body["explanation"]["title"] or "risk" in body["explanation"]["title"]


def test_pindi_to_khi_cheapest():
    parsed = parse_query("Pindi se Khi sab se sasta")
    assert parsed["origin"] in {"ISB", "RWP"}
    assert parsed["destination"] == "KHI"
    body = ask("Pindi se Khi sab se sasta")
    assert "sab se sasta" in body["explanation"]["title"]


def test_english_query_stays_english():
    body = ask("Cheapest nonstop flight from Lahore to Karachi under 30,000 PKR")
    assert body["language"] == "en"
    assert body["explanation"]["title"] == "Why the agent chose this for you"


def test_mixed_query():
    parsed = parse_query("Lahore se Karachi cheapest ticket kal")
    assert parsed["language"] == "roman_urdu"
    assert parsed["origin"] == "LHE"
    assert parsed["destination"] == "KHI"
    assert parsed["intent"] == "cheapest"
    assert parsed["requested_date"] == (today_pk() + timedelta(days=1)).isoformat()
