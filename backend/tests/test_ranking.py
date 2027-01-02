from app.services.ranking import (
    cheapest,
    normalize_weights,
    pareto_frontier,
    score_best_value,
    value_of_time,
)
from app.services.surge import route_surge_curve, surge_pct


def _offer(oid, price, duration, stops):
    return {
        "offer_id": oid,
        "price_pkr": price,
        "duration_minutes": duration,
        "stops": stops,
        "currency": "PKR",
        "airline": "Test",
    }


def test_best_value_worked_example_from_spec():
    # Spec appendix: A 200/600/1, B 250/300/0, C 300/450/1
    # Scores 0.400, 0.300, 0.875 with default weights. B wins best value; A stays cheapest.
    offers = [
        _offer("A", 200, 600, 1),
        _offer("B", 250, 300, 0),
        _offer("C", 300, 450, 1),
    ]
    scored = score_best_value(offers)
    by_id = {row["offer_id"]: row for row in scored}
    assert round(by_id["A"]["cost_score"], 3) == 0.400
    assert round(by_id["B"]["cost_score"], 3) == 0.300
    assert round(by_id["C"]["cost_score"], 3) == 0.875
    assert scored[0]["offer_id"] == "B"
    assert cheapest(offers)["offer_id"] == "A"


def test_zero_denominator_assigns_zero():
    offers = [_offer("A", 100, 90, 0), _offer("B", 100, 90, 0)]
    scored = score_best_value(offers)
    assert all(row["cost_score"] == 0 for row in scored)


def test_weights_normalize_to_one():
    weights = normalize_weights(6, 2.5, 1.5)
    assert round(sum(weights.values()), 6) == 1
    assert round(weights["price"], 2) == 0.60


def test_pareto_frontier_excludes_dominated():
    offers = [
        _offer("cheap-slow", 100, 200, 1),
        _offer("fast-dear", 180, 80, 0),
        _offer("dominated", 190, 220, 1),
    ]
    frontier = {row["offer_id"] for row in pareto_frontier(offers)}
    assert "dominated" not in frontier
    assert "cheap-slow" in frontier
    assert "fast-dear" in frontier


def test_value_of_time_uses_hourly_rate():
    offers = [_offer("fast", 20000, 60, 0), _offer("slow", 15000, 180, 0)]
    ranked = value_of_time(offers, hourly_rate_pkr=2000)
    by_id = {row["offer_id"]: row for row in ranked}
    assert by_id["fast"]["effective_cost_pkr"] == 20000
    assert by_id["slow"]["effective_cost_pkr"] == 15000 + 2 * 2000


def test_real_khi_lhe_min_surge_28_to_3():
    curve = route_surge_curve("KHI-LHE")
    series = {p["days_to_departure"]: p for p in curve["series"] if p.get("observed")}
    assert curve["kpis"]["min_surge_28_to_3_pct"] == surge_pct(series[3]["min_pkr"], series[28]["min_pkr"])
    assert surge_pct(34100, 23400) == 45.7


def test_real_lhe_khi_min_surge_28_to_7():
    curve = route_surge_curve("LHE-KHI")
    series = {p["days_to_departure"]: p for p in curve["series"] if p.get("observed")}
    assert curve["kpis"]["min_surge_28_to_7_pct"] == surge_pct(series[7]["min_pkr"], series[28]["min_pkr"])
