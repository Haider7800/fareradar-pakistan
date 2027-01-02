from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.providers.serpapi import normalize_serpapi
from app.services import booking
from app.services.booking import booking_for_offer, google_flights_link
from app.services.budget import budget_snapshot

client = TestClient(app)


@pytest.fixture
def live_settings(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "serpapi_api_key", "test-key")
    booking._cache.clear()
    yield settings
    booking._cache.clear()


def live_payload(**extra):
    item = {
        "price": 20000,
        "flights": [{
            "airline": "Airblue",
            "departure_airport": {"time": "2027-01-10 08:00"},
            "arrival_airport": {"time": "2027-01-10 09:45"},
            "duration": 105,
        }],
        "booking_token": "token-abc",
    }
    item.update(extra)
    return {
        "search_metadata": {"google_flights_url": "https://www.google.com/travel/flights?tfs=abc"},
        "best_flights": [item],
    }


def snapshot_offer(airline="Airblue"):
    return {
        "origin": "KHI", "destination": "LHE", "departure_date": "2099-01-10",
        "airline": airline, "provider": "snapshot_2026_12_20",
        "retrieved_at": "2026-12-20T04:30:00+05:00",
    }


def test_google_flights_link_contains_route_and_date():
    url = google_flights_link("khi", "lhe", "2027-01-10")
    assert url == "https://www.google.com/travel/flights?q=Flights%20from%20KHI%20to%20LHE%20on%202027-01-10"
    assert parse_qs(urlsplit(url).query)["q"] == ["Flights from KHI to LHE on 2027-01-10"]
    with pytest.raises(ValueError):
        google_flights_link("KHI", "LHE", "not-a-date")
    with pytest.raises(ValueError):
        google_flights_link("KHI&x=1", "LHE", "2027-01-10")


@pytest.mark.parametrize("airline,url", [
    ("Pakistan International Airlines", "https://www.piac.com.pk"),
    ("PIA", "https://www.piac.com.pk"),
    ("Airblue", "https://www.airblue.com"),
    ("Serene Air", "https://www.sereneair.com"),
    ("Air Sial", "https://www.airsial.com"),
    ("Fly Jinnah", "https://www.flyjinnah.com"),
])
def test_snapshot_links_and_price_label(airline, url):
    info = booking_for_offer(snapshot_offer(airline))
    assert info["kind"] == "google_flights"
    assert info["url"] == google_flights_link("KHI", "LHE", "2099-01-10")
    assert info["airline"]["url"] == url
    assert info["price_label"] == "Snapshot price from 2026-12-20, the live price may differ."
    assert info["lookup_url"] is None


def test_unknown_airline_and_past_date():
    offer = snapshot_offer("Unknown Air")
    offer["departure_date"] = "2020-01-01"
    info = booking_for_offer(offer)
    assert info["airline"] is None
    assert info["past_departure"] is True
    assert info["upcoming_date"] > booking.today_pk().isoformat()


def test_live_response_keeps_booking_data_without_extra_calls(live_settings):
    offer = normalize_serpapi(live_payload(), "KHI", "LHE", "2027-01-10")[0]
    before = budget_snapshot()["month_used"]
    info = booking_for_offer(offer)
    assert info["url"] == "https://www.google.com/travel/flights?tfs=abc"
    assert info["lookup_url"].startswith("/api/fares/booking?")
    assert "test-key" not in str(info)
    assert budget_snapshot()["month_used"] == before

    direct = live_payload(booking_options=[{
        "together": {"book_with": "Airblue", "price": 20000,
                     "booking_request": {"url": "https://www.airblue.com/book/123"}}
    }])
    info = booking_for_offer(normalize_serpapi(direct, "KHI", "LHE", "2027-01-10")[0])
    assert info["url"] == "https://www.airblue.com/book/123"
    assert info["kind"] == "serpapi_booking"
    assert info["lookup_url"] is None


def fake_http(monkeypatch, calls, payload=None):
    def handler(request):
        calls.append(request)
        if request.url.host == "serpapi.com":
            return httpx.Response(200, json=payload if payload is not None else {
                "booking_options": [
                    {"together": {"book_with": "Expensive", "price": 30000,
                                  "booking_request": {"url": "https://example.com/expensive"}}},
                    {"together": {"book_with": "Airblue", "price": 20000,
                                  "booking_request": {"url": "https://www.google.com/travel/clk/f",
                                                      "post_data": "u=abc%2Bdef"}}},
                ]
            })
        if request.url.host == "www.google.com":
            return httpx.Response(302, headers={"location": "https://www.airblue.com/checkout"})
        return httpx.Response(404)

    real = httpx.Client
    monkeypatch.setattr(booking.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))


def live_lookup():
    offer = normalize_serpapi(live_payload(), "KHI", "LHE", "2027-01-10")[0]
    return booking_for_offer(offer)["lookup_url"]


def test_booking_lookup_spends_one_credit_and_caches(live_settings, monkeypatch):
    calls = []
    fake_http(monkeypatch, calls)
    url = live_lookup()
    before = budget_snapshot()["month_used"]
    response = client.get(url)
    assert response.status_code == 200
    body = response.json()
    assert body["url"] == "https://www.airblue.com/checkout"
    assert body["seller"] == "Airblue"
    assert "credits_spent" not in body  # credit counts are not public
    serp = [c for c in calls if c.url.host == "serpapi.com"]
    assert len(serp) == 1
    assert serp[0].url.params["booking_token"] == "token-abc"
    post = next(c for c in calls if c.method == "POST")
    assert post.content == b"u=abc%2Bdef"
    assert budget_snapshot()["month_used"] == before + 1

    again = client.get(url).json()
    assert "credits_spent" not in again  # credit counts are not public
    assert len([c for c in calls if c.url.host == "serpapi.com"]) == 1


def test_booking_lookup_respects_budget_and_signature(live_settings, monkeypatch):
    calls = []
    fake_http(monkeypatch, calls)
    url = live_lookup()
    bad = client.get(url.replace("token-abc", "token-other"))
    assert bad.status_code == 400

    monkeypatch.setattr(live_settings, "monthly_search_budget", 0)
    response = client.get(url)
    assert response.status_code == 200
    body = response.json()
    assert "credits_spent" not in body  # credit counts are not public
    assert body["url"] == google_flights_link("KHI", "LHE", "2027-01-10")
    assert "budget" in body["warning"].lower()
    assert calls == []


def test_booking_lookup_falls_back_when_no_options(live_settings, monkeypatch):
    calls = []
    fake_http(monkeypatch, calls, payload={
        "search_metadata": {"google_flights_url": "https://www.google.com/travel/flights?tfs=xyz"},
        "booking_options": [],
    })
    body = client.get(live_lookup()).json()
    assert body["url"] == "https://www.google.com/travel/flights?tfs=xyz"


def test_unsafe_booking_urls_are_ignored():
    assert booking.safe_url("javascript:alert(1)") is None
    assert booking.safe_url("http://example.com") is None
    assert booking.safe_url("https://127.0.0.1/a") is None
    assert booking.safe_url("https://serpapi.com/search?api_key=secret") is None


def test_agent_cheapest_answer_includes_booking():
    response = client.post("/api/agent/query", json={"query": "cheapest ticket Karachi to Lahore"})
    assert response.status_code == 200
    body = response.json()
    assert body["error"] is None
    offers = body["search"]["offers"]
    assert offers and all(o.get("booking") for o in offers)
    answer = body["booking_answer"]
    assert answer["price_pkr"] == min(o["price_pkr"] for o in offers)
    assert answer["booking"]["url"] in answer["text"]
    assert answer["text"] in body["explanation"]["bullets"]
    assert body["trace"][-1]["tool"] == "cheapest_ticket_booking"
    assert "credits_spent" not in body  # credit counts are not public


def test_live_agent_search_attaches_booking(live_settings, monkeypatch):
    from app.agent import tools

    monkeypatch.setattr(tools, "search_live", lambda o, d, day: {
        "mode": "live", "route": f"{o}-{d}", "origin": o, "destination": d,
        "departure_date": day, "days_to_departure": None,
        "source_label": "live", "retrieved_at": "2027-01-01T00:00:00+00:00",
        "credits_spent": 1, "warning": None,
        "offers": normalize_serpapi(live_payload(), o, d, day),
    })
    body = client.post("/api/searches", json={
        "origin": "KHI", "destination": "LHE", "prefer_live": True,
        "departure_date": "2027-01-10",
    }).json()
    assert body["search"]["offers"][0]["booking"]["lookup_url"]
    assert body["ranking"]["ranked"][0]["booking"]["lookup_url"]


def test_cheapest_query_defaults_to_upcoming_snapshot(monkeypatch):
    from datetime import date
    from app.agent.parser import parse_query

    # On 31 Dec 2026 the 3-day window of the 20 Dec snapshot (23 Dec) had passed, so 14 days was chosen.
    # The 2 Jan 2027 snapshot has an upcoming 3-day window (5 Jan), so the default 7-day window is kept
    # and the search maps it to the nearest saved upcoming window.
    monkeypatch.setattr(booking, "today_pk", lambda: date(2026, 12, 31))
    assert parse_query("cheapest ticket Karachi to Lahore")["days_to_departure"] == 7
    assert parse_query("cheapest ticket Karachi to Lahore 7 days out")["days_to_departure"] == 7
    assert parse_query("Best value flight from Karachi to Lahore")["days_to_departure"] == 7
