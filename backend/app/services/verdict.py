from __future__ import annotations

import statistics
from collections import defaultdict

from app.providers.snapshot import latest_fares as load_fares
from app.services.ranking import cheapest, fastest

PK_AIRPORTS = {
    "KHI", "LHE", "ISB", "PEW", "MUX", "UET", "SKT", "LYP", "GIL", "KDU", "GWD", "TUK", "BHV", "DEA",
    "CJL", "DSK", "PZH", "RYK", "SUL", "WNS", "DBA", "ATG", "BNP", "CWP", "HDD", "JIW", "KDD", "MJD",
    "ORW", "PSI", "SKZ", "TFT", "BDN", "PJG", "SDT", "SBQ",
}


def connects_outside_pakistan(layover) -> bool:
    """True when a connection airport is known and is outside Pakistan (for example AUH, DXB, BKK)."""
    text = str(layover or "").strip()
    if not text:
        return False
    codes = [c.strip().upper() for c in text.replace(";", ",").split(",")]
    codes = [c for c in codes if len(c) == 3 and c.isalpha()]
    return any(c not in PK_AIRPORTS for c in codes)

MIN_PER_WINDOW = 3


def _short(offer: dict | None) -> dict | None:
    if not offer:
        return None
    return {
        "offer_id": offer.get("offer_id"),
        "airline": offer.get("airline"),
        "airline_short": offer.get("airline_short") or offer.get("airline"),
        "price_pkr": int(offer["price_pkr"]),
        "duration_minutes": int(offer["duration_minutes"]),
        "duration_text": offer.get("duration_text"),
        "stops": int(offer.get("stops") or 0),
        "dep_time": offer.get("dep_time"),
        "arr_time": offer.get("arr_time"),
        "departure_date": offer.get("departure_date"),
    }


def book_now_or_wait(route: str, window: int | None) -> dict:
    """Honest booking-timing advice from the saved advance-booking curve of this route.

    Compares the median fare more than 7 days before departure (14 and 28 days)
    with the median fare inside 7 days (7 and 3 days). Says "Not enough data"
    when either side has fewer than 3 observations.
    """
    route_rows = [r for r in load_fares() if r["route"] == route and r.get("days_to_departure") is not None]
    rows = [r for r in route_rows if not connects_outside_pakistan(r.get("layover_info"))]
    excluded_intl = len(route_rows) - len(rows)
    collected = sorted({str(r.get("fetched_at") or r.get("retrieved_at") or "")[:10] for r in rows} - {""})
    collected_text = ", ".join(collected) if collected else "unknown date"
    by_window: dict[int, list[int]] = defaultdict(list)
    for r in rows:
        by_window[int(r["days_to_departure"])].append(int(r["price_pkr"]))
    curve = [
        {"days_to_departure": w, "n": len(by_window[w]), "median_pkr": statistics.median(by_window[w]), "min_pkr": min(by_window[w])}
        for w in sorted(by_window, reverse=True)
    ]
    early = [p for w, prices in by_window.items() if w > 7 for p in prices]
    late = [p for w, prices in by_window.items() if w <= 7 for p in prices]
    base = {
        "route": route,
        "searched_window_days": window,
        "curve": curve,
        "excluded_international_connections": excluded_intl,
        "early_n": len(early),
        "late_n": len(late),
        "method": "Median saved fare more than 7 days before departure (14 and 28 days) vs median saved fare inside 7 days (7 and 3 days), same route.",
        "collected_on": collected,
        "caveat": f"Based on saved fares collected on {collected_text}, with one departure date per booking window. Connections outside Pakistan are left out of this curve. It shows how fares differed by booking window in that data, not a forecast.",
    }
    if len(early) < MIN_PER_WINDOW or len(late) < MIN_PER_WINDOW:
        return {
            **base,
            "decision": "not_enough_data",
            "label": "Not enough data",
            "reason": f"Only {len(early)} saved fares more than 7 days out and {len(late)} inside 7 days for {route}. At least {MIN_PER_WINDOW} on each side are needed.",
            "change_pct": None,
        }
    early_median = statistics.median(early)
    late_median = statistics.median(late)
    change = round((late_median - early_median) / early_median * 100.0, 1)
    base.update({"early_median_pkr": early_median, "late_median_pkr": late_median, "change_pct": change})
    close_in = window is not None and window <= 7
    if change >= 10:
        decision = "book_now"
        label = "Book now"
        reason = f"In our saved data, {route} fares are {change}% higher inside 7 days of departure (median PKR {late_median:,.0f} vs PKR {early_median:,.0f} earlier)."
        if close_in:
            reason += " This search is already inside 7 days, so waiting is unlikely to help."
    elif change <= -10:
        decision = "wait" if not close_in else "no_clear_signal"
        label = "Consider waiting" if not close_in else "No clear signal"
        reason = f"In our saved data, {route} fares are {abs(change)}% lower inside 7 days of departure (median PKR {late_median:,.0f} vs PKR {early_median:,.0f} earlier)."
        if close_in:
            reason = f"In our saved data, {route} fares are {abs(change)}% lower inside 7 days, and this search is already inside 7 days."
    else:
        decision = "no_clear_signal"
        label = "No clear signal"
        direction = "higher" if change > 0 else "lower"
        reason = f"In our saved data, {route} fares are only {abs(change)}% {direction} inside 7 days of departure (median PKR {late_median:,.0f} vs PKR {early_median:,.0f} earlier). Less than 10% is treated as no clear signal."
    return {**base, "decision": decision, "label": label, "reason": reason}


def build_verdict(search: dict, ranking: dict) -> dict | None:
    offers = (search or {}).get("offers") or []
    if not offers:
        return None
    route = search.get("route") or f"{search.get('origin')}-{search.get('destination')}"
    cheap = cheapest(offers)
    fast = fastest(offers)
    pick = (ranking or {}).get("pick")
    weights = (ranking or {}).get("weights") or (pick or {}).get("weights")
    return {
        "route": route,
        "window_days": search.get("days_to_departure"),
        "departure_date": search.get("departure_date"),
        "offer_count": len(offers),
        "cheapest": _short(cheap),
        "fastest": _short(fast),
        "best_value": _short(pick),
        "best_value_weights": weights,
        "timing": book_now_or_wait(route, search.get("days_to_departure")),
        "freshness": search.get("freshness"),
    }
