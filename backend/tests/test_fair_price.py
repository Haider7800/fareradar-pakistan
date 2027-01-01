from fastapi.testclient import TestClient

from app.main import app
from app.services.fair_price import MAE_PKR, fair_price_verdict

client = TestClient(app)


def test_verdict_bands_use_model_mae():
    base = fair_price_verdict("LHE", "KHI", "Fly Jinnah", "2027-01-03", 1)
    fair = base["fair_price_pkr"]
    good = fair_price_verdict("LHE", "KHI", "Fly Jinnah", "2027-01-03", fair - MAE_PKR - 1)
    same = fair_price_verdict("LHE", "KHI", "Fly Jinnah", "2027-01-03", fair)
    high = fair_price_verdict("LHE", "KHI", "Fly Jinnah", "2027-01-03", fair + MAE_PKR + 1)
    assert good["verdict"] == "good_deal"
    assert good["label"].startswith("Good deal: PKR ")
    assert "below fair price" in good["label"]
    assert same["verdict"] == "fair"
    assert same["label"] == "Fair"
    assert high["verdict"] == "overpriced"
    assert "above" in high["label"]
    assert same["mae_pkr"] == 4775
    assert "model estimate" in same["estimate_note"].lower()
    assert same["site_url"] == "https://fareradar-pakistan.vercel.app"


def test_fair_price_endpoint_and_validation():
    ok = client.post("/api/fair-price", json={
        "origin": "LHE", "destination": "KHI", "airline": "Fly Jinnah",
        "departure_date": "2027-01-03", "price_paid": 32080,
    })
    assert ok.status_code == 200
    body = ok.json()
    assert body["price_paid_pkr"] == 32080
    assert body["fair_price_pkr"] > 0
    assert body["verdict"] in {"good_deal", "fair", "overpriced"}
    bad = client.post("/api/fair-price", json={
        "origin": "LHE", "destination": "DXB", "airline": "Airblue",
        "departure_date": "2027-01-03", "price_paid": 20000,
    })
    assert bad.status_code == 422
