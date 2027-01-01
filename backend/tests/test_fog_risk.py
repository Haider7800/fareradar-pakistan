from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import fog_risk

client = TestClient(app)


def hourly(day, visibility, code, humidity=80):
    times = [f"{day}T{h:02d}:00" for h in range(24)]
    return {"hourly": {"time": times, "visibility": [visibility] * 24, "weather_code": [code] * 24, "relative_humidity_2m": [humidity] * 24}}


def air(day, pm):
    times = [f"{day}T{h:02d}:00" for h in range(24)]
    return {"hourly": {"time": times, "pm2_5": [pm] * 24}}


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr(fog_risk, "today_pk", lambda: date(2027, 1, 1))
    fog_risk.clear_cache()
    yield
    fog_risk.clear_cache()


def stub(monkeypatch, visibility=8000, code=0, pm=20, fail=False):
    calls = {"n": 0}

    def fake(url, params):
        calls["n"] += 1
        if fail:
            raise RuntimeError("down")
        day = "2027-01-03"
        if "air-quality" in url:
            return air(day, pm)
        return hourly(day, visibility, code)

    monkeypatch.setattr(fog_risk, "_fetch", fake)
    return calls


def test_high_when_visibility_below_1000(monkeypatch):
    stub(monkeypatch, visibility=800, pm=20)
    r = fog_risk.flight_risk("LHE", "KHI", "2027-01-03", "07:00", "08:45")
    assert r["level"] == "high"
    assert r["label"] == "High"


def test_medium_when_visibility_below_3000(monkeypatch):
    stub(monkeypatch, visibility=2200, pm=20)
    r = fog_risk.flight_risk("LHE", "KHI", "2027-01-03", "07:00")
    assert r["level"] == "medium"


def test_high_for_fog_code_and_smog(monkeypatch):
    stub(monkeypatch, visibility=9000, code=45, pm=20)
    assert fog_risk.flight_risk("LHE", "KHI", "2027-01-03", "07:00")["level"] == "high"
    stub(monkeypatch, visibility=9000, code=0, pm=180)
    assert fog_risk.flight_risk("LHE", "KHI", "2027-01-03", "07:00")["level"] == "high"


def test_low_when_clear(monkeypatch):
    stub(monkeypatch, visibility=9000, code=0, pm=20)
    assert fog_risk.flight_risk("KHI", "LHE", "2027-01-03", "09:00")["level"] == "low"


def test_beyond_forecast_says_not_available(monkeypatch):
    calls = stub(monkeypatch)
    r = fog_risk.flight_risk("LHE", "KHI", "2027-01-17", "11:15")
    assert r["status"] == "not_available_yet"
    assert r["label"] == "Forecast not available yet"
    assert calls["n"] == 0


def test_api_failure_is_graceful(monkeypatch):
    stub(monkeypatch, fail=True)
    r = fog_risk.flight_risk("LHE", "KHI", "2027-01-03", "07:00")
    assert r["status"] == "unavailable"
    assert r["level"] is None


def test_cache_reuses_response(monkeypatch):
    calls = {"n": 0}

    class Resp:
        def raise_for_status(self):
            return None
        def json(self):
            return hourly("2027-01-03", 8000, 0)

    def fake_get(url, params, timeout):
        calls["n"] += 1
        return Resp()

    monkeypatch.setattr(fog_risk.httpx, "get", fake_get)
    fog_risk._fetch(fog_risk.FORECAST_URL, {"latitude": 1})
    fog_risk._fetch(fog_risk.FORECAST_URL, {"latitude": 1})
    assert calls["n"] == 1


def test_fog_endpoint_and_agent(monkeypatch):
    stub(monkeypatch, visibility=700, pm=30)
    res = client.get("/api/weather/fog-risk", params={"origin": "LHE", "destination": "KHI", "date": "2027-01-03", "dep_time": "07:00"})
    assert res.status_code == 200
    assert res.json()["level"] == "high"
    body = client.post("/api/agent/query", json={"query": "Will fog affect my Lahore flight on Jan 3?"}).json()
    assert body["intent"] == "fog_risk"
    assert body["error"] is None
    assert "High" in body["explanation"]["title"]
    assert any("not a cancellation prediction" in b for b in body["explanation"]["bullets"])
    assert any(step["tool"] == "fog_risk" for step in body["trace"])
