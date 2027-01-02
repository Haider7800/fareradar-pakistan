from fastapi.testclient import TestClient

from app.main import app
from app.services.fair_price import fair_price_verdict

client = TestClient(app)


def test_verdict_uses_quantile_fair_range():
    base = fair_price_verdict("LHE", "KHI", "Fly Jinnah", "2027-01-10", 1)
    low, high = base["fair_low_pkr"], base["fair_high_pkr"]
    assert 0 < low <= base["fair_price_pkr"] <= high
    good = fair_price_verdict("LHE", "KHI", "Fly Jinnah", "2027-01-10", low - 1)
    inside = fair_price_verdict("LHE", "KHI", "Fly Jinnah", "2027-01-10", (low + high) // 2)
    above = fair_price_verdict("LHE", "KHI", "Fly Jinnah", "2027-01-10", high + 1)
    assert good["verdict"] == "good_deal"
    assert inside["verdict"] == "fair"
    assert above["verdict"] == "overpriced"
    for v in (good, inside, above):
        assert v["label"].split(". ")[1].startswith("Fair range PKR ") or "Fair range PKR " in v["label"]
        assert "percentile" in v["label"]
        assert 1 <= v["percentile"] <= 99
    assert "mae_pkr" not in inside
    assert "4,775" not in inside["estimate_note"]
    assert "model estimate" in inside["estimate_note"].lower()
    assert inside["site_url"] == "https://fareradar-pakistan.vercel.app"


def test_fair_price_endpoint_and_validation():
    ok = client.post("/api/fair-price", json={
        "origin": "LHE", "destination": "KHI", "airline": "Fly Jinnah",
        "departure_date": "2027-01-03", "price_paid": 32080,
    })
    assert ok.status_code == 200
    body = ok.json()
    assert body["price_paid_pkr"] == 32080
    assert body["fair_price_pkr"] > 0
    assert body["fair_low_pkr"] <= body["fair_high_pkr"]
    assert body["verdict"] in {"good_deal", "fair", "overpriced"}
    bad = client.post("/api/fair-price", json={
        "origin": "LHE", "destination": "DXB", "airline": "Airblue",
        "departure_date": "2027-01-03", "price_paid": 20000,
    })
    assert bad.status_code == 422
