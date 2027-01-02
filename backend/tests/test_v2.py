"""v2 review fixes: freshness, verdict, clickout, snapshots, time split, intervals."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

ROOT = Path(__file__).resolve().parents[2]
client = TestClient(app)


def search(origin="KHI", destination="LHE", departure_date="2027-01-09"):
    res = client.post("/api/searches", json={"origin": origin, "destination": destination, "departure_date": departure_date})
    assert res.status_code == 200, res.text
    return res.json()


def test_every_offer_has_source_timestamp_ttl_and_label():
    body = search()
    offers = body["search"]["offers"]
    assert offers
    for offer in offers:
        assert offer["source"] or offer["source_label"]
        assert offer["fetched_at"]
        assert offer["ttl_hours"] > 0
        assert offer["freshness_status"] in {"fresh", "stale", "snapshot"}
        assert offer["last_verified_label"].startswith("Last verified ")


def test_search_prefers_freshest_snapshot_for_route():
    body = search()
    assert body["search"]["mode"] == "snapshot"
    assert "2027-01-02" in body["search"]["source_label"]
    assert body["search"]["freshness"]["last_verified_label"].startswith("Last verified 2027-01-02")
    assert body["search"]["freshness"]["show_stale_banner"] is True
    assert "Check the live price before paying" in body["search"]["freshness"]["banner"]


def test_verdict_has_cheapest_fastest_best_value_and_timing():
    verdict = search()["verdict"]
    for key in ("cheapest", "fastest", "best_value"):
        assert verdict[key]["price_pkr"] > 0
    prices = [o["price_pkr"] for o in search()["search"]["offers"]]
    assert verdict["cheapest"]["price_pkr"] == min(prices)
    timing = verdict["timing"]
    assert timing["decision"] in {"book_now", "wait", "no_clear_signal", "not_enough_data"}
    assert "20 Dec 2026" not in timing["caveat"]


def test_timing_says_not_enough_data_for_thin_route():
    from app.services.verdict import book_now_or_wait

    result = book_now_or_wait("ISB-GIL", None)
    assert result["decision"] == "not_enough_data"
    assert result["label"] == "Not enough data"


def test_fair_price_returns_range_and_percentile():
    res = client.post("/api/fair-price", json={"origin": "KHI", "destination": "LHE", "airline": "Air Sial", "departure_date": "2027-01-09", "price_paid": 23000})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["fair_low_pkr"] <= body["fair_high_pkr"]
    assert 0 <= body["percentile"] <= 100
    assert "Experimental estimate" in body["label"] or "Not enough evidence" in body["label"]
    assert "4,775" not in json.dumps(body)


def test_model_metrics_use_time_split_and_report_baselines():
    m = client.get("/api/model/metrics").json()
    assert m["split_details"]["split_key"] == "collection_date"
    assert m["rows_test"] > 0 and m["test_median_fare_pkr"] > 0
    names = json.dumps(m)
    assert "baseline_route_window_median" in names
    assert m["prediction_interval"]["empirical_coverage_pct"] >= 0
    assert m["per_route"]


def test_clickout_accepts_event_and_rejects_bad_route():
    ok = client.post("/api/clickout", json={"route": "KHI-LHE", "operator": "Air Sial", "price_pkr": 23000, "mode": "flight", "target_domain": "www.google.com", "placement": "book"})
    assert ok.status_code == 202, ok.text
    assert ok.json()["stored"] == "function_logs"
    bad = client.post("/api/clickout", json={"route": "not a route", "mode": "flight"})
    assert bad.status_code == 422


def test_snapshot_files_are_immutable_dated_and_sourced():
    folder = ROOT / "data" / "snapshots" / "2027-01-02"
    files = sorted(folder.glob("*.json"))
    assert len(files) == 24
    routes = set()
    for path in files:
        data = json.loads(path.read_text())
        assert data["source"]
        assert data["fetched_at"]
        routes.add(data["route"])
    assert routes == {"KHI-LHE", "LHE-KHI", "KHI-ISB", "ISB-KHI", "LHE-ISB", "ISB-LHE"}


def test_snapshot_files_do_not_contain_api_key():
    import os

    key = os.environ.get("SERPAPI_API_KEY") or ""
    for path in (ROOT / "data" / "snapshots").rglob("*.json"):
        text = path.read_text()
        assert "api_key" not in text
        if len(key) > 10:
            assert key not in text


def test_collector_never_overwrites(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("collect_snapshot", ROOT / "scripts" / "collect_snapshot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    target = tmp_path / "KHI-LHE-7d.json"
    assert mod.write_immutable(target, {"a": 1}) is True
    assert mod.write_immutable(target, {"a": 2}) is False
    assert json.loads(target.read_text()) == {"a": 1}


def test_provider_no_results_is_empty_not_error(monkeypatch):
    from app.core.config import get_settings
    from app.providers import serpapi

    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"error": "Google Flights hasn't returned any results for this query."}

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, *a, **k):
            return FakeResponse()

    monkeypatch.setenv("SERPAPI_API_KEY", "test-key-not-real")
    get_settings.cache_clear() if hasattr(get_settings, "cache_clear") else None
    monkeypatch.setattr(serpapi.httpx, "Client", FakeClient)
    try:
        result = serpapi.search_live("GWD", "TUK", "2027-01-09")
    finally:
        monkeypatch.undo()
        if hasattr(get_settings, "cache_clear"):
            get_settings.cache_clear()
    assert result["offers"] == []
    assert result["mode"] == "live"
