from __future__ import annotations

from collections import defaultdict

from app.services.data_store import (
    load_airline_traffic,
    load_airport_traffic,
    load_fares,
    load_movements_summary,
    load_openflights_routes,
)
from app.providers.snapshot import latest_fares
from app.services.ranking import price_distribution
from app.services.surge import all_route_surge_kpis, route_surge_curve


def airline_spread(offers: list[dict]) -> list[dict]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for offer in offers:
        groups[offer["airline"]].append(offer)
    rows = []
    for airline, items in groups.items():
        prices = sorted(item["price_pkr"] for item in items)
        durations = [item["duration_minutes"] for item in items]
        dist = price_distribution(items)
        rows.append(
            {
                "airline": airline,
                "n": len(items),
                "min_pkr": prices[0],
                "median_pkr": dist["median"] if dist else None,
                "max_pkr": prices[-1],
                "avg_duration_minutes": round(sum(durations) / len(durations), 1),
                "nonstop_count": sum(1 for item in items if item["stops"] == 0),
            }
        )
    rows.sort(key=lambda row: row["min_pkr"])
    return rows


def nonstop_premium(offers: list[dict]) -> dict | None:
    nonstop = [o for o in offers if o["stops"] == 0]
    connecting = [o for o in offers if o["stops"] >= 1]
    if not nonstop or not connecting:
        return None
    cheap_ns = min(nonstop, key=lambda o: o["price_pkr"])
    cheap_cn = min(connecting, key=lambda o: o["price_pkr"])
    hours_saved = (cheap_cn["duration_minutes"] - cheap_ns["duration_minutes"]) / 60.0
    fare_delta = cheap_ns["price_pkr"] - cheap_cn["price_pkr"]
    pkr_per_hour = None if hours_saved == 0 else round(fare_delta / hours_saved, 2)
    return {
        "cheapest_nonstop": cheap_ns,
        "cheapest_connecting": cheap_cn,
        "hours_saved_by_nonstop": round(hours_saved, 2),
        "fare_delta_pkr": fare_delta,
        "pkr_per_hour_saved": pkr_per_hour,
        "note": (
            "Positive PKR-per-hour means the cheapest nonstop costs more than the cheapest connecting fare. "
            "Negative means the cheapest nonstop is both faster and cheaper in this returned set."
        ),
    }


def corridor_lowest_fares() -> list[dict]:
    cards = []
    for kpi in all_route_surge_kpis():
        route_offers = [row for row in latest_fares() if row["route"] == kpi["route"]]
        cards.append(
            {
                **kpi,
                "min_fare_pkr": min(row["price_pkr"] for row in route_offers),
                "max_fare_pkr": max(row["price_pkr"] for row in route_offers),
            }
        )
    return cards


def caa_dashboard() -> dict:
    airline_rows = load_airline_traffic()
    airport_rows = load_airport_traffic()
    years = sorted({row["year"] for row in airline_rows})
    latest = years[-1]
    latest_airlines = [
        row for row in airline_rows if row["year"] == latest and row["passenger_total"] is not None
    ]
    latest_airlines.sort(key=lambda row: row["passenger_total"] or 0, reverse=True)

    airport_latest = [row for row in airport_rows if row["year"] == latest]
    airport_latest.sort(key=lambda row: row["passenger_domestic"], reverse=True)

    # Keep the eight largest domestic airports by latest-year passengers, plus any scheduled airport with traffic.
    top_names = [row["airport"] for row in airport_latest[:8]]
    airport_series = []
    for name in top_names:
        points = [
            {"year": row["year"], "passenger_domestic": row["passenger_domestic"]}
            for row in airport_rows
            if row["airport"] == name
        ]
        points.sort(key=lambda item: item["year"])
        airport_series.append({"airport": name, "iata": next((r["iata"] for r in airport_rows if r["airport"] == name), None), "points": points})

    airline_series = []
    names = sorted({row["airline_display"] for row in airline_rows})
    for name in names:
        points = [
            {"year": row["year"], "passenger_total": row["passenger_total"], "services_dep": row["services_dep"]}
            for row in airline_rows
            if row["airline_display"] == name
        ]
        points.sort(key=lambda item: item["year"])
        airline_series.append({"airline": name, "points": points})

    movements = load_movements_summary()
    return {
        "airline_traffic": {
            "source": "Pakistan Civil Aviation Authority domestic traffic by airline, FY2006-07 to FY2023-24, via Open Data Pakistan. CC BY.",
            "years": years,
            "series": airline_series,
            "latest_year": latest,
            "latest": latest_airlines,
        },
        "airport_traffic": {
            "source": "Pakistan Civil Aviation Authority traffic by airport, FY2006-07 to FY2023-24, via Open Data Pakistan. CC BY.",
            "latest_year": latest,
            "latest_top": airport_latest[:12],
            "series": airport_series,
        },
        "movements": movements,
        "openflights": {
            "source": "OpenFlights PK-to-PK routes, ODbL. Historical connectivity around 2014; airline code I6 is unreliable.",
            "route_count": len(load_openflights_routes()),
            "pairs": sorted({f"{row['src']}-{row['dst']}" for row in load_openflights_routes()}),
        },
        "fare_surge": all_route_surge_kpis(),
    }


def route_movements(origin: str, destination: str) -> dict | None:
    summary = load_movements_summary()
    key = f"{origin}-{destination}"
    reverse = f"{destination}-{origin}"
    match = next((row for row in summary["top_routes"] if row["route"] in {key, reverse}), None)
    if match:
        return match
    # Search is limited to summarized top routes; compute a note if absent.
    return {
        "route": key,
        "movements": 0,
        "airlines": {},
        "note": "This directed pair is not among the summarized high-frequency CAA departure-sheet routes, or the sheet airports do not include both endpoints.",
    }
