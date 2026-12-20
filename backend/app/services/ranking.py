from __future__ import annotations

from copy import deepcopy


DEFAULT_WEIGHTS = {"price": 0.60, "duration": 0.25, "stops": 0.15}


def normalize_weights(price: float, duration: float, stops: float) -> dict[str, float]:
    values = [max(0.0, float(price)), max(0.0, float(duration)), max(0.0, float(stops))]
    total = sum(values)
    if total <= 0:
        return dict(DEFAULT_WEIGHTS)
    return {
        "price": values[0] / total,
        "duration": values[1] / total,
        "stops": values[2] / total,
    }


def _minmax(values: list[float]) -> tuple[float, float]:
    return min(values), max(values)


def _norm(value: float, lo: float, hi: float) -> float:
    if hi == lo:
        return 0.0
    return (value - lo) / (hi - lo)


def eligible_for_value(offers: list[dict]) -> list[dict]:
    return [
        offer
        for offer in offers
        if offer.get("price_pkr") is not None
        and offer.get("duration_minutes") is not None
        and offer.get("stops") is not None
        and offer.get("currency") == "PKR"
    ]


def score_best_value(offers: list[dict], weights: dict[str, float] | None = None) -> list[dict]:
    weights = weights or dict(DEFAULT_WEIGHTS)
    pool = eligible_for_value(offers)
    if not pool:
        return []
    prices = [float(o["price_pkr"]) for o in pool]
    durations = [float(o["duration_minutes"]) for o in pool]
    stops = [float(o["stops"]) for o in pool]
    p_lo, p_hi = _minmax(prices)
    d_lo, d_hi = _minmax(durations)
    s_lo, s_hi = _minmax(stops)

    scored = []
    for offer in pool:
        p = _norm(float(offer["price_pkr"]), p_lo, p_hi)
        d = _norm(float(offer["duration_minutes"]), d_lo, d_hi)
        s = _norm(float(offer["stops"]), s_lo, s_hi)
        cost = weights["price"] * p + weights["duration"] * d + weights["stops"] * s
        item = deepcopy(offer)
        item["norm_price"] = round(p, 6)
        item["norm_duration"] = round(d, 6)
        item["norm_stops"] = round(s, 6)
        item["cost_score"] = round(cost, 6)
        item["weights"] = {k: round(v, 6) for k, v in weights.items()}
        scored.append(item)
    scored.sort(key=lambda row: (row["cost_score"], row["price_pkr"], row["duration_minutes"], row["offer_id"]))
    for rank, row in enumerate(scored, start=1):
        row["best_value_rank"] = rank
    return scored


def pareto_frontier(offers: list[dict]) -> list[dict]:
    pool = eligible_for_value(offers)
    frontier = []
    for candidate in pool:
        dominated = False
        for other in pool:
            if other["offer_id"] == candidate["offer_id"]:
                continue
            better_or_equal = (
                other["price_pkr"] <= candidate["price_pkr"]
                and other["duration_minutes"] <= candidate["duration_minutes"]
                and other["stops"] <= candidate["stops"]
            )
            strictly_better = (
                other["price_pkr"] < candidate["price_pkr"]
                or other["duration_minutes"] < candidate["duration_minutes"]
                or other["stops"] < candidate["stops"]
            )
            if better_or_equal and strictly_better:
                dominated = True
                break
        item = deepcopy(candidate)
        item["pareto_optimal"] = not dominated
        if not dominated:
            frontier.append(item)
    frontier.sort(key=lambda row: (row["price_pkr"], row["duration_minutes"], row["offer_id"]))
    return frontier


def mark_pareto(offers: list[dict]) -> list[dict]:
    ids = {row["offer_id"] for row in pareto_frontier(offers)}
    marked = []
    for offer in offers:
        item = deepcopy(offer)
        item["pareto_optimal"] = offer.get("offer_id") in ids
        marked.append(item)
    return marked


def cheapest(offers: list[dict]) -> dict | None:
    pool = [o for o in offers if o.get("price_pkr") is not None]
    if not pool:
        return None
    return sorted(pool, key=lambda o: (o["price_pkr"], o.get("duration_minutes") or 10**9, o["offer_id"]))[0]


def fastest(offers: list[dict]) -> dict | None:
    pool = [o for o in offers if o.get("duration_minutes") is not None]
    if not pool:
        return None
    return sorted(pool, key=lambda o: (o["duration_minutes"], o.get("price_pkr") or 10**9, o["offer_id"]))[0]


def value_of_time(offers: list[dict], hourly_rate_pkr: float) -> list[dict]:
    pool = eligible_for_value(offers)
    if not pool:
        return []
    fastest_minutes = min(o["duration_minutes"] for o in pool)
    ranked = []
    for offer in pool:
        extra_hours = (offer["duration_minutes"] - fastest_minutes) / 60.0
        effective = offer["price_pkr"] + extra_hours * float(hourly_rate_pkr)
        item = deepcopy(offer)
        item["extra_hours_vs_fastest"] = round(extra_hours, 4)
        item["hourly_rate_pkr"] = float(hourly_rate_pkr)
        item["effective_cost_pkr"] = round(effective, 2)
        ranked.append(item)
    ranked.sort(key=lambda row: (row["effective_cost_pkr"], row["price_pkr"], row["offer_id"]))
    return ranked


def percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        raise ValueError("empty")
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    k = (len(sorted_vals) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = k - lo
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac


def price_distribution(offers: list[dict]) -> dict | None:
    prices = sorted(float(o["price_pkr"]) for o in offers if o.get("price_pkr") is not None)
    if not prices:
        return None
    return {
        "n": len(prices),
        "min": prices[0],
        "p25": round(percentile(prices, 0.25), 2),
        "median": round(percentile(prices, 0.50), 2),
        "p75": round(percentile(prices, 0.75), 2),
        "max": prices[-1],
    }


def deal_band(price: float, dist: dict) -> str:
    if price <= dist["p25"]:
        return "Low"
    if price <= dist["p75"]:
        return "Typical"
    return "High"


def apply_filters(
    offers: list[dict],
    max_stops: int | None = None,
    max_price_pkr: int | None = None,
    airline: str | None = None,
) -> list[dict]:
    filtered = []
    for offer in offers:
        if max_stops is not None and offer["stops"] > max_stops:
            continue
        if max_price_pkr is not None and offer["price_pkr"] > max_price_pkr:
            continue
        if airline and offer["airline"].lower() != airline.lower() and offer.get("airline_short", "").lower() != airline.lower():
            continue
        filtered.append(offer)
    return filtered
