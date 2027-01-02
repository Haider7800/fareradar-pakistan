from datetime import date, datetime, timezone

from fastapi.testclient import TestClient

from app.main import app
from app.services import booking

client = TestClient(app)


def test_pakistan_midnight_edge(monkeypatch):
    # 2027-01-02 19:30 UTC is 2027-01-03 00:30 PKT: Pakistan is already on the next day.
    class FakeDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            base = datetime(2027, 1, 2, 19, 30, tzinfo=timezone.utc)
            return base.astimezone(tz) if tz else base

    monkeypatch.setattr(booking, "datetime", FakeDatetime)
    assert booking.today_pk() == date(2027, 1, 3)
    past = client.post("/api/searches", json={"origin": "KHI", "destination": "LHE", "departure_date": "2027-01-02"})
    assert past.status_code == 422
    assert past.json()["detail"]["code"] == "PAST_DATE"
    ok = client.post("/api/searches", json={"origin": "KHI", "destination": "LHE", "departure_date": "2027-01-03"})
    assert ok.status_code == 200
    assert ok.json()["search"]["departure_date"] == "2027-01-03"


def test_exact_date_without_data_keeps_requested_date_and_lists_alternatives():
    body = client.post("/api/searches", json={"origin": "KHI", "destination": "LHE", "departure_date": "2027-01-20"}).json()
    search = body["search"]
    assert search["departure_date"] == "2027-01-20"
    assert search["offers"] == []
    assert search["alternatives"]
    assert all(a["departure_date"] != "2027-01-20" for a in search["alternatives"])


def test_freshness_state_and_pkt_time_on_each_fare():
    body = client.post("/api/searches", json={"origin": "KHI", "destination": "LHE", "departure_date": "2027-01-16"}).json()
    offers = body["search"]["offers"]
    assert offers
    for offer in offers:
        assert offer["fare_state"] in {"Live", "Cached", "Saved", "Old/Stale"}
        assert "PKT" in offer["freshness_line"]
        assert offer["source_label"] or offer.get("source")


def test_public_api_hides_credit_counts():
    for path in ("/api/meta", "/api/budget"):
        text = client.get(path).text
        assert "credits_spent" not in text and "month_remaining" not in text
    assert client.get("/api/budget").status_code == 404
    text = client.post("/api/agent/query", json={"query": "cheapest Karachi to Lahore"}).text
    assert "credits_spent" not in text
    assert "SerpApi credit" not in text


def test_security_headers_and_json_api_errors():
    r = client.get("/api/meta")
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "microphone=(self)" in r.headers["permissions-policy"]
    missing = client.get("/api/does-not-exist")
    assert missing.status_code == 404 and missing.headers["content-type"].startswith("application/json")
    wrong = client.delete("/api/meta")
    assert wrong.status_code == 405 and wrong.headers["content-type"].startswith("application/json")
    big = client.post("/api/agent/query", content=b"x" * 40000, headers={"content-type": "application/json"})
    assert big.status_code == 413
    cors = client.get("/api/meta", headers={"Origin": "https://evil.example"})
    assert cors.headers.get("access-control-allow-origin") is None
