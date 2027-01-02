from __future__ import annotations

from datetime import date

from app.services.data_store import load_fares, snapshot_routes

SNAPSHOT_WINDOWS = {
    3: "2026-12-23",
    7: "2026-12-27",
    14: "2027-01-03",
    28: "2027-01-17",
}
COLLECTION_DATE = "2026-12-20"
STANDARD_WINDOWS = [3, 7, 14, 28]


def _fetched(row: dict) -> str:
    """Collection day (PKT) of a fare row. Files of one collection are fetched minutes apart."""
    return (row.get("fetched_at") or row["retrieved_at"])[:10]


def latest_route_rows(origin: str, destination: str) -> list[dict]:
    """Rows for a route from its newest collection only."""
    rows = [row for row in load_fares() if row["origin"] == origin and row["destination"] == destination]
    if not rows:
        return []
    newest = max(_fetched(row) for row in rows)
    return [row for row in rows if _fetched(row) == newest]


def latest_fares() -> list[dict]:
    """All fares, keeping for each route only the rows from that route's newest collection."""
    newest: dict[str, str] = {}
    fares = load_fares()
    for row in fares:
        newest[row["route"]] = max(newest.get(row["route"], ""), _fetched(row))
    return [row for row in fares if _fetched(row) == newest[row["route"]]]


def route_windows(origin: str, destination: str) -> dict[int, str]:
    """Booking windows available in the newest collection of a route -> departure date."""
    out: dict[int, str] = {}
    for row in latest_route_rows(origin, destination):
        out.setdefault(int(row["days_to_departure"]), row["departure_date"])
    return out or dict(SNAPSHOT_WINDOWS)


def saved_departure_dates(origin: str | None = None, destination: str | None = None) -> list[str]:
    rows = latest_route_rows(origin, destination) if origin and destination else latest_fares()
    return sorted({row["departure_date"] for row in rows})


def nearest_window(days_to_departure: int | None, departure_date: str | None, windows: dict[int, str] | None = None) -> tuple[int, str]:
    windows = windows or SNAPSHOT_WINDOWS
    if days_to_departure in windows:
        return days_to_departure, windows[days_to_departure]
    if departure_date:
        for window, day in windows.items():
            if day == departure_date:
                return window, day
        try:
            target = date.fromisoformat(departure_date)
        except ValueError:
            target = None
        if target:
            return min(
                windows.items(),
                key=lambda item: abs((date.fromisoformat(item[1]) - target).days),
            )
    if days_to_departure is not None and windows:
        best = min(windows.items(), key=lambda item: abs(item[0] - int(days_to_departure)))
        return best
    if 7 in windows:
        return 7, windows[7]
    first = sorted(windows.items())[0]
    return first


def search_snapshot(
    origin: str,
    destination: str,
    days_to_departure: int | None = 7,
    departure_date: str | None = None,
) -> dict:
    from app.services.freshness import annotate_freshness, search_freshness

    route = f"{origin}-{destination}"
    route_rows = latest_route_rows(origin, destination)
    windows = route_windows(origin, destination)
    saved_dates = sorted({row["departure_date"] for row in route_rows})
    exact_request = bool(departure_date)
    alternatives: list[dict] = []
    if exact_request:
        # A chosen calendar date is matched exactly. Never show another date under the chosen date.
        matched_date = departure_date
        offers = [row for row in route_rows if row["departure_date"] == departure_date]
        window = int(offers[0]["days_to_departure"]) if offers else None
        if not offers and saved_dates:
            try:
                target = date.fromisoformat(departure_date)
                near = sorted(saved_dates, key=lambda d: (abs((date.fromisoformat(d) - target).days), d))[:3]
            except ValueError:
                near = saved_dates[:3]
            for d in sorted(near):
                rows = [row for row in route_rows if row["departure_date"] == d]
                alternatives.append({
                    "departure_date": d,
                    "days_to_departure": int(rows[0]["days_to_departure"]),
                    "lowest_fare_pkr": min(int(r["price_pkr"]) for r in rows),
                    "fare_count": len(rows),
                })
    else:
        window, matched_date = nearest_window(days_to_departure, departure_date, windows)
        offers = [row for row in route_rows if int(row["days_to_departure"]) == window]
        if offers:
            matched_date = offers[0]["departure_date"]
    offers = annotate_freshness(offers)
    coverage = route in snapshot_routes()
    collected = offers[0]["retrieved_at"][:10] if offers else COLLECTION_DATE
    warning = None
    if not coverage:
        warning = (
            f"No live-collected fare snapshot exists for {route}. "
            "FareRadar will not invent prices. CAA movement frequency may still be shown."
        )
    elif exact_request and not offers:
        warning = (
            f"No saved fares for {route} on {departure_date}. FareRadar will not invent prices. "
            f"/ {route} ke liye {departure_date} ko koi saved fare nahi hai."
        )
    elif not offers:
        warning = (
            f"The {collected} snapshot has no {route} observations at the {window}-day window "
            f"(matched departure date {matched_date})."
        )
    elif departure_date and departure_date != matched_date:
        warning = (
            f"Snapshot mode cannot quote {departure_date}. Results are the real observations for "
            f"{matched_date} ({window} days before departure as of the {collected} PKT collection)."
        )
    source_label = offers[0]["source_label"] if offers else "Live airline and booking partner fare search snapshot (2026-12-20 PKT)"
    result = {
        "mode": "snapshot",
        "freshness_state": "SNAPSHOT",
        "provider": offers[0]["provider"] if offers else "snapshot_2026_12_20",
        "origin": origin,
        "destination": destination,
        "route": route,
        "days_to_departure": window,
        "departure_date": matched_date,
        "requested_departure_date": departure_date,
        "currency": "PKR",
        "cabin": "economy",
        "passenger_count": 1,
        "journey_scope": "ONE_WAY",
        "source_label": source_label,
        "retrieved_at": offers[0]["retrieved_at"] if offers else "2026-12-20T04:30:00+05:00",
        "credits_spent": 0,
        "offers": offers,
        "coverage": coverage,
        "warning": warning,
        "saved_dates": saved_dates,
        "alternatives": alternatives,
        "exact_date_requested": exact_request,
    }
    result["freshness"] = search_freshness(result)
    return result
