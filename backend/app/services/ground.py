from __future__ import annotations

import json
from functools import lru_cache

from app.core.config import DATA_DIR
from app.services.booking import today_pk, with_booking
from app.providers.snapshot import latest_fares as load_fares

SNAPSHOT_FILE = "ground_fares_snapshot.json"
CHECK = "Check on operator site"

ALIASES = {
    "KHI": "KHI", "KARACHI": "KHI",
    "LHE": "LHE", "LAHORE": "LHE",
    "RWP": "RWP", "ISB": "RWP", "ISLAMABAD": "RWP", "RAWALPINDI": "RWP",
    "MUX": "MUX", "MULTAN": "MUX",
    "LYP": "LYP", "FAISALABAD": "LYP",
    "PEW": "PEW", "PESHAWAR": "PEW",
    "UET": "UET", "QUETTA": "UET",
}
FLIGHT_CODE = {"RWP": "ISB"}


class GroundRouteError(ValueError):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


@lru_cache
def load_ground() -> dict:
    with (DATA_DIR / SNAPSHOT_FILE).open(encoding="utf-8") as handle:
        return json.load(handle)


def normalize_city(value: str) -> str:
    code = ALIASES.get((value or "").strip().upper())
    if not code:
        raise GroundRouteError(
            "Choose one of these cities: Karachi, Lahore, Islamabad/Rawalpindi, Multan, Faisalabad, Peshawar, Quetta."
        )
    return code


def city_name(code: str) -> str:
    for city in load_ground()["cities"]:
        if city["code"] == code:
            return city["name"]
    return code


def _pair(origin: str, destination: str) -> tuple[str, str]:
    o, d = normalize_city(origin), normalize_city(destination)
    if o == d:
        raise GroundRouteError("Origin and destination must be different cities.")
    return o, d


def lowest_fare(service: dict) -> int | None:
    prices = [f["fare_pkr"] for f in service.get("fares") or [] if f.get("fare_pkr") is not None]
    return min(prices) if prices else None


def _public(service: dict) -> dict:
    low = lowest_fare(service)
    low_class = None
    if low is not None:
        low_class = next(f["class"] for f in service["fares"] if f.get("fare_pkr") == low)
    return {
        **service,
        "lowest_fare_pkr": low,
        "lowest_fare_class": low_class,
        "source_label": f"Source · collected {service['collected_on']}",
    }


def search_ground(mode: str, origin: str, destination: str, sort: str = "cheapest") -> dict:
    if mode not in {"bus", "train"}:
        raise GroundRouteError("Mode must be bus or train.")
    if sort not in {"cheapest", "fastest"}:
        raise GroundRouteError("Sort must be cheapest or fastest.")
    o, d = _pair(origin, destination)
    rows = [
        _public(s) for s in load_ground()["services"]
        if s["mode"] == mode and s["origin"] == o and s["destination"] == d
    ]
    if sort == "cheapest":
        rows.sort(key=lambda s: (
            s["lowest_fare_pkr"] is None,
            s["lowest_fare_pkr"] or 0,
            s["duration_minutes"] is None,
            s["duration_minutes"] or 0,
            s["departure_time"] or "99:99",
        ))
    else:
        rows.sort(key=lambda s: (
            s["duration_minutes"] is None,
            s["duration_minutes"] or 0,
            s["lowest_fare_pkr"] is None,
            s["lowest_fare_pkr"] or 0,
            s["departure_time"] or "99:99",
        ))
    data = load_ground()
    return {
        "mode": mode,
        "sort": sort,
        "origin": o,
        "destination": d,
        "origin_name": city_name(o),
        "destination_name": city_name(d),
        "count": len(rows),
        "with_fare": sum(1 for s in rows if s["lowest_fare_pkr"] is not None),
        "collected_on": data["collected_on"],
        "note": data["note"],
        "services": rows,
        "message": None if rows else f"No {mode} data is saved for this route yet. {CHECK}.",
    }


def _cheapest_flight(o: str, d: str) -> dict | None:
    fo, fd = FLIGHT_CODE.get(o, o), FLIGHT_CODE.get(d, d)
    today = today_pk().isoformat()
    rows = [r for r in load_fares() if r["origin"] == fo and r["destination"] == fd]
    upcoming = [r for r in rows if r["departure_date"] >= today]
    pool = upcoming or []
    if not pool:
        return None
    best = min(pool, key=lambda r: (int(r["price_pkr"]), int(r["duration_minutes"] or 10**6)))
    booked = with_booking({**best, "price_pkr": int(best["price_pkr"])})
    return {
        "mode": "flight",
        "operator": best["airline"],
        "service_name": best["airline"],
        "price_pkr": int(best["price_pkr"]),
        "price_class": best.get("cabin") or "economy",
        "departure_date": best["departure_date"],
        "departure_time": best.get("dep_time") or None,
        "arrival_time": best.get("arr_time") or None,
        "duration_text": best.get("duration_text") or None,
        "duration_minutes": int(best["duration_minutes"]) if best.get("duration_minutes") else None,
        "booking_url": booked["booking"]["url"],
        "booking_label": "Google Flights",
        "source_label": "Source · collected 2026-12-20",
        "source_url": None,
        "note": "Cheapest saved flight fare for a departure on or after today.",
    }


def _cheapest_ground(mode: str, o: str, d: str) -> dict | None:
    result = search_ground(mode, o, d, "cheapest")
    priced = [s for s in result["services"] if s["lowest_fare_pkr"] is not None]
    if not priced:
        if result["services"]:
            s = result["services"][0]
            return {
                "mode": mode,
                "operator": s["operator"],
                "service_name": s["service_name"],
                "service_number": s.get("service_number"),
                "price_pkr": None,
                "duration_text": s.get("duration_text"),
                "duration_minutes": s.get("duration_minutes"),
                "departure_time": s.get("departure_time"),
                "arrival_time": s.get("arrival_time"),
                "booking_url": s["booking_url"],
                "booking_label": s["booking_label"],
                "source_label": s["source_label"],
                "source_url": s["source_url"],
                "note": f"Services are listed, but no fare was confirmed. {CHECK}.",
                "options_listed": len(result["services"]),
            }
        return None
    s = priced[0]
    fare = next(f for f in s["fares"] if f.get("fare_pkr") == s["lowest_fare_pkr"])
    return {
        "mode": mode,
        "operator": s["operator"],
        "service_name": s["service_name"],
        "service_number": s.get("service_number"),
        "price_pkr": s["lowest_fare_pkr"],
        "price_max_pkr": fare.get("fare_max_pkr"),
        "price_class": s["lowest_fare_class"],
        "departure_time": s.get("departure_time"),
        "arrival_time": s.get("arrival_time"),
        "arrival_day_offset": s.get("arrival_day_offset"),
        "duration_text": s.get("duration_text"),
        "duration_minutes": s.get("duration_minutes"),
        "booking_url": s["booking_url"],
        "booking_label": s["booking_label"],
        "source_label": s["source_label"],
        "source_url": s["source_url"],
        "source_observed": s.get("source_observed"),
        "note": s.get("fare_note"),
        "options_listed": len(result["services"]),
    }


def compare_modes(origin: str, destination: str) -> dict:
    o, d = _pair(origin, destination)
    modes = {
        "flight": _cheapest_flight(o, d),
        "bus": _cheapest_ground("bus", o, d),
        "train": _cheapest_ground("train", o, d),
    }
    priced = [(m, v["price_pkr"]) for m, v in modes.items() if v and v.get("price_pkr") is not None]
    timed = [(m, v["duration_minutes"]) for m, v in modes.items() if v and v.get("duration_minutes")]
    return {
        "origin": o,
        "destination": d,
        "origin_name": city_name(o),
        "destination_name": city_name(d),
        "modes": modes,
        "cheapest_mode": min(priced, key=lambda x: x[1])[0] if priced else None,
        "fastest_mode": min(timed, key=lambda x: x[1])[0] if timed else None,
        "collected_on": load_ground()["collected_on"],
        "note": "Each column is the cheapest saved option for that mode. Blank prices were not confirmed.",
    }


def ground_coverage() -> dict:
    data = load_ground()
    routes: dict[str, dict] = {}
    for s in data["services"]:
        key = f"{s['origin']}-{s['destination']}"
        item = routes.setdefault(key, {"route": key, "bus": 0, "train": 0, "operators": set()})
        item[s["mode"]] += 1
        item["operators"].add(s["operator"])
    out = []
    for item in routes.values():
        out.append({**item, "operators": sorted(item["operators"])})
    return {
        "collected_on": data["collected_on"],
        "cities": data["cities"],
        "routes": sorted(out, key=lambda r: r["route"]),
        "services": len(data["services"]),
    }
