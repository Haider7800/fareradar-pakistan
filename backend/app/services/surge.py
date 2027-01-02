from __future__ import annotations

import statistics
from collections import defaultdict

from app.providers.snapshot import latest_fares as load_fares
from app.services.ranking import percentile


WINDOWS = [28, 14, 7, 3]


def _window_stats(prices: list[int]) -> dict:
    ordered = sorted(prices)
    return {
        "n": len(ordered),
        "min_pkr": ordered[0],
        "median_pkr": round(percentile([float(v) for v in ordered], 0.5), 2),
        "mean_pkr": round(statistics.mean(ordered), 2),
        "max_pkr": ordered[-1],
    }


def surge_pct(later: float, earlier: float) -> float | None:
    if earlier == 0:
        return None
    return round((later - earlier) / earlier * 100.0, 1)


def route_surge_curve(route: str, offers: list[dict] | None = None) -> dict:
    pool = offers if offers is not None else [row for row in load_fares() if row["route"] == route]
    by_window: dict[int, list[dict]] = defaultdict(list)
    by_airline_window: dict[str, dict[int, list[int]]] = defaultdict(lambda: defaultdict(list))
    for offer in pool:
        if offer["route"] != route:
            continue
        window = int(offer["days_to_departure"])
        by_window[window].append(offer)
        by_airline_window[offer["airline"]][window].append(int(offer["price_pkr"]))

    series = []
    for window in WINDOWS:
        rows = by_window.get(window, [])
        if not rows:
            series.append({"days_to_departure": window, "observed": False})
            continue
        prices = [int(r["price_pkr"]) for r in rows]
        nonstop = [int(r["price_pkr"]) for r in rows if int(r["stops"]) == 0]
        stats = _window_stats(prices)
        stats.update(
            {
                "days_to_departure": window,
                "observed": True,
                "departure_date": rows[0]["departure_date"],
                "nonstop_min_pkr": min(nonstop) if nonstop else None,
                "airlines": sorted({r["airline"] for r in rows}),
            }
        )
        series.append(stats)

    observed = {item["days_to_departure"]: item for item in series if item.get("observed")}
    closest_short = 3 if 3 in observed else (7 if 7 in observed else None)
    kpis = {
        "formula_min_28_to_3": "Lowest observed PKR fare at 3 days vs lowest observed PKR fare at 28 days.",
        "formula_min_28_to_7": "Lowest observed PKR fare at 7 days vs lowest observed PKR fare at 28 days.",
        "min_surge_28_to_3_pct": None,
        "min_surge_28_to_7_pct": None,
        "median_surge_28_to_3_pct": None,
        "best_booking_window_days": None,
        "best_booking_window_min_pkr": None,
    }
    if 28 in observed and 3 in observed:
        kpis["min_surge_28_to_3_pct"] = surge_pct(observed[3]["min_pkr"], observed[28]["min_pkr"])
        kpis["median_surge_28_to_3_pct"] = surge_pct(observed[3]["median_pkr"], observed[28]["median_pkr"])
    if 28 in observed and 7 in observed:
        kpis["min_surge_28_to_7_pct"] = surge_pct(observed[7]["min_pkr"], observed[28]["min_pkr"])

    if observed:
        best = min(observed.values(), key=lambda item: (item["min_pkr"], -item["days_to_departure"]))
        kpis["best_booking_window_days"] = best["days_to_departure"]
        kpis["best_booking_window_min_pkr"] = best["min_pkr"]
        kpis["best_booking_departure_date"] = best.get("departure_date")

    airline_series = []
    for airline, windows in sorted(by_airline_window.items()):
        points = []
        for window in WINDOWS:
            prices = windows.get(window)
            if not prices:
                points.append({"days_to_departure": window, "observed": False})
            else:
                points.append(
                    {
                        "days_to_departure": window,
                        "observed": True,
                        "min_pkr": min(prices),
                        "median_pkr": round(percentile([float(v) for v in sorted(prices)], 0.5), 2),
                    }
                )
        airline_series.append({"airline": airline, "points": points})

    takeaway = None
    if kpis["best_booking_window_days"] is not None:
        takeaway = (
            f"On {route}, the lowest observed snapshot fare is PKR {kpis['best_booking_window_min_pkr']:,} "
            f"at {kpis['best_booking_window_days']} days before departure"
            f" ({kpis.get('best_booking_departure_date')})."
        )
        if kpis["min_surge_28_to_3_pct"] is not None:
            takeaway += (
                f" The lowest fare moved {kpis['min_surge_28_to_3_pct']:+.1f}% from 28 days out to 3 days out."
            )
        elif kpis["min_surge_28_to_7_pct"] is not None:
            takeaway += (
                f" No 3-day observation exists; the lowest fare moved {kpis['min_surge_28_to_7_pct']:+.1f}% "
                "from 28 days out to 7 days out."
            )

    return {
        "route": route,
        "currency": "PKR",
        "source_label": (pool[0].get("source_label") if pool else None) or "No saved fares",
        "retrieved_at": (pool[0].get("fetched_at") or pool[0]["retrieved_at"]) if pool else None,
        "series": series,
        "airline_series": airline_series,
        "kpis": kpis,
        "closest_short_window_days": closest_short,
        "takeaway": takeaway,
        "observation_count": len(pool),
    }


def all_route_surge_kpis() -> list[dict]:
    routes = sorted({row["route"] for row in load_fares()})
    cards = []
    for route in routes:
        curve = route_surge_curve(route)
        cards.append(
            {
                "route": route,
                "origin": route.split("-")[0],
                "destination": route.split("-")[1],
                "observation_count": curve["observation_count"],
                **curve["kpis"],
                "takeaway": curve["takeaway"],
                "lowest_fare_pkr": min(
                    (point["min_pkr"] for point in curve["series"] if point.get("observed")),
                    default=None,
                ),
            }
        )
    cards.sort(
        key=lambda row: (
            -(row["min_surge_28_to_7_pct"] if row["min_surge_28_to_7_pct"] is not None else -999),
            row["route"],
        )
    )
    return cards
