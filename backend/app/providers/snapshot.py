from __future__ import annotations

from app.services.data_store import load_fares, snapshot_routes

SNAPSHOT_WINDOWS = {
    3: "2026-12-23",
    7: "2026-12-27",
    14: "2027-01-03",
    28: "2027-01-17",
}
COLLECTION_DATE = "2026-12-20"


def nearest_window(days_to_departure: int | None, departure_date: str | None) -> tuple[int, str]:
    if days_to_departure in SNAPSHOT_WINDOWS:
        return days_to_departure, SNAPSHOT_WINDOWS[days_to_departure]
    if departure_date:
        for window, date in SNAPSHOT_WINDOWS.items():
            if date == departure_date:
                return window, date
        # Map an arbitrary requested date onto the nearest observed snapshot departure date.
        from datetime import date

        try:
            target = date.fromisoformat(departure_date)
        except ValueError:
            target = None
        if target:
            best = min(
                SNAPSHOT_WINDOWS.items(),
                key=lambda item: abs((date.fromisoformat(item[1]) - target).days),
            )
            return best
    return 7, SNAPSHOT_WINDOWS[7]


def search_snapshot(
    origin: str,
    destination: str,
    days_to_departure: int | None = 7,
    departure_date: str | None = None,
) -> dict:
    route = f"{origin}-{destination}"
    window, matched_date = nearest_window(days_to_departure, departure_date)
    offers = [
        row
        for row in load_fares()
        if row["origin"] == origin and row["destination"] == destination and row["days_to_departure"] == window
    ]
    coverage = route in snapshot_routes()
    warning = None
    if not coverage:
        warning = (
            f"No live-collected fare snapshot exists for {route}. "
            "FareRadar will not invent prices. CAA movement frequency may still be shown."
        )
    elif not offers:
        warning = (
            f"The 2026-12-20 snapshot has no {route} observations at the {window}-day window "
            f"(matched departure date {matched_date})."
        )
    elif departure_date and departure_date != matched_date:
        warning = (
            f"Snapshot mode cannot quote {departure_date}. Results are the real observations for "
            f"{matched_date} ({window} days before departure as of the 2026-12-20 PKT collection)."
        )
    return {
        "mode": "snapshot",
        "freshness_state": "SNAPSHOT",
        "provider": "snapshot_2026_12_20",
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
        "source_label": "Live airline and booking partner fare search snapshot (2026-12-20 PKT)",
        "retrieved_at": offers[0]["retrieved_at"] if offers else "2026-12-20T04:30:00+05:00",
        "credits_spent": 0,
        "offers": offers,
        "coverage": coverage,
        "warning": warning,
    }
