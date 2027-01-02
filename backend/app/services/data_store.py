from __future__ import annotations

import csv
import json
from functools import lru_cache
from pathlib import Path

from app.core.config import DATA_DIR

AIRLINE_DISPLAY = {
    "Pakistan International Airlines": "PIA",
    "Airblue": "Airblue",
    "Air Sial": "Air Sial",
    "AirSial": "Air Sial",
    "Fly Jinnah": "Fly Jinnah",
    "SereneAir": "SereneAir",
}

CAA_AIRLINE_NAMES = {
    "AIR BLUE": "Airblue",
    "PAKISTAN INT'": "PIA",
    "FLY JINNAH": "Fly Jinnah",
    "AIR SIAL": "Air Sial",
    "SERENE AIR": "SereneAir",
    "SHAHEEN AIR": "Shaheen Air",
    "AERO ASIA": "Aero Asia",
    "AIR INDUS": "Air Indus",
}

AIRPORT_TRAFFIC_IATA = {
    "KARACHI JIAP": "KHI",
    "LAHORE AIIAP": "LHE",
    "ISLAMABAD": "ISB",
    "PESHAWAR": "PEW",
    "QUETTA": "UET",
    "MULTAN": "MUX",
    "FAISALABAD": "LYP",
    "SIALKOT": "SKT",
    "GILGIT": "GIL",
    "SKARDU": "KDU",
    "GWADAR": "GWD",
    "TURBAT": "TUK",
    "SUKKUR": "SKZ",
    "BAHAWALPUR": "BHV",
    "RAHIM YAR KHAN": "RYK",
    "R.Y. KHAN": "RYK",
    "RAHIM YAR": "RYK",
    "D.G KHAN": "DEA",
    "CHITRAL": "CJL",
    "HYDERABAD": "HDD",
    "NAWABSHAH": "WNS",
    "MUZAFFARABAD": "MFG",
    "MUZAFFARABA": "MFG",
    "ZHOB": "PZH",
    "DALBANDIN": "DBA",
    "KHUZDAR": "KDD",
}


def _read_csv(name: str) -> list[dict[str, str]]:
    path = DATA_DIR / name
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


@lru_cache
def load_airports() -> list[dict]:
    rows = []
    for raw in _read_csv("pk_airports.csv"):
        rows.append(
            {
                "ident": raw["ident"],
                "type": raw["type"],
                "name": raw["name"],
                "latitude": float(raw["latitude_deg"]),
                "longitude": float(raw["longitude_deg"]),
                "elevation_ft": float(raw["elevation_ft"]) if raw["elevation_ft"] else None,
                "municipality": raw["municipality"],
                "icao_code": raw["icao_code"],
                "iata_code": raw["iata_code"].upper(),
                "iso_country": "PK",
                "scheduled_service": raw["scheduled_service"],
                "wikipedia_link": raw["wikipedia_link"],
            }
        )
    return rows


@lru_cache
def airport_index() -> dict[str, dict]:
    return {row["iata_code"]: row for row in load_airports()}


@lru_cache
def load_fares() -> list[dict]:
    """Base 20 Dec 2026 snapshot plus any immutable collected snapshots under data/snapshots/."""
    from app.services.freshness import load_collected_snapshots

    offers = []
    rows = list(_read_csv("pk_domestic_fares_live_2026_12_20.csv"))
    for extra in load_collected_snapshots():
        rows.append({k: str(v) for k, v in extra.items()})
    for idx, raw in enumerate(rows, start=1):
        price = int(raw["price_pkr"])
        duration = int(raw["duration_minutes"])
        stops = int(raw["stops"])
        offer_id = (
            f"snap-{raw['route']}-{raw['days_to_departure']}-"
            f"{raw['airline'].replace(' ', '')}-{raw['dep_time'].replace(':', '')}-{idx}"
        )
        offers.append(
            {
                "offer_id": offer_id,
                "origin": raw["origin"].upper(),
                "destination": raw["destination"].upper(),
                "route": raw["route"],
                "departure_date": raw["departure_date"],
                "days_to_departure": int(raw["days_to_departure"]),
                "airline": raw["airline"],
                "airline_short": AIRLINE_DISPLAY.get(raw["airline"], raw["airline"]),
                "dep_time": raw["dep_time"],
                "arr_time": raw["arr_time"],
                "stops": stops,
                "layover_info": raw["layover_info"] or None,
                "duration_minutes": duration,
                "duration_text": raw["duration_text"],
                "price_pkr": price,
                "currency": raw["currency"],
                "cabin": raw["cabin"],
                "source": raw["source"],
                "source_label": f"{raw['source']} snapshot collected {raw['collected_at_pkt'][:10]} PKT" if raw.get("snapshot_file") else "Live airline and booking partner fare search snapshot (2026-12-20 PKT)",
                "retrieved_at": raw["collected_at_pkt"],
                "fetched_at": raw["collected_at_pkt"],
                "freshness_state": "SNAPSHOT",
                "provider": "snapshot_collected" if raw.get("snapshot_file") else "snapshot_2026_12_20",
                "snapshot_file": raw.get("snapshot_file") or "data/pk_domestic_fares_live_2026_12_20.csv",
                "journey_scope": "ONE_WAY",
                "passenger_count": 1,
                "amount_scope": "PER_TRAVELER",
            }
        )
    return offers


@lru_cache
def snapshot_routes() -> list[str]:
    return sorted({row["route"] for row in load_fares()})


@lru_cache
def load_airline_traffic() -> list[dict]:
    rows = []
    for raw in _read_csv("pk_domestic_airline_traffic_caa_2006_2024.csv"):
        def num(key: str):
            value = (raw.get(key) or "").strip()
            return float(value) if value else None

        rows.append(
            {
                "year": raw["YEAR"],
                "airline_code": raw["AIRLINE_CODE"],
                "airline_name": raw["AIRLINE_NAME"],
                "airline_display": CAA_AIRLINE_NAMES.get(raw["AIRLINE_NAME"], raw["AIRLINE_NAME"]),
                "services_dep": num("SERVICES_DEP"),
                "services_arr": num("SERVICES_ARR"),
                "passenger_total": num("PASSENGER_TOTAL"),
                "cargo_total": num("CARGO_TOTAL"),
            }
        )
    return rows


@lru_cache
def load_airport_traffic() -> list[dict]:
    rows = []
    for raw in _read_csv("pk_airport_traffic_caa_2006_2024.csv"):
        name = (raw["AIRPORT"] or "").strip()
        def num(key: str):
            value = (raw.get(key) or "").strip()
            return float(value) if value else 0.0

        domestic = num("PASSENGER_Domestic")
        # Drop the empty duplicate Islamabad row recorded for FY2023-24.
        if name == "ISLAMABAD" and raw["YEAR"] == "2023-2024" and domestic == 0 and num("PASSENGER_total") == 0:
            continue
        rows.append(
            {
                "year": raw["YEAR"],
                "airport": name,
                "iata": AIRPORT_TRAFFIC_IATA.get(name),
                "passenger_domestic": domestic,
                "passenger_international": num("PASSENGER_International"),
                "passenger_total": num("PASSENGER_total"),
                "aircraft_domestic": num("AIRCRAFT_COMM_DOM"),
            }
        )
    return rows


@lru_cache
def load_openflights_routes() -> list[dict]:
    rows = []
    for raw in _read_csv("pk_domestic_routes_openflights.csv"):
        rows.append(
            {
                "airline": raw["airline"],
                "airline_name": raw["airline_name"],
                "src": raw["src"],
                "dst": raw["dst"],
                "stops": int(float(raw["stops"] or 0)),
                "src_city": raw["src_city"],
                "dst_city": raw["dst_city"],
            }
        )
    return rows


@lru_cache
def load_movements_summary() -> dict:
    path = DATA_DIR / "pk_domestic_flight_movements_summary.json"
    return json.loads(path.read_text(encoding="utf-8"))


def data_inventory() -> dict:
    fares = load_fares()
    return {
        "airports": len(load_airports()),
        "fare_rows": len(fares),
        "fare_routes": snapshot_routes(),
        "fare_airlines": sorted({row["airline"] for row in fares}),
        "booking_windows": sorted({row["days_to_departure"] for row in fares}),
        "snapshot_collected_at": fares[0]["retrieved_at"] if fares else None,
        "latest_snapshot_date": max((str(row.get("fetched_at") or row["retrieved_at"])[:10] for row in fares), default=None),
        "airline_traffic_rows": len(load_airline_traffic()),
        "airport_traffic_rows": len(load_airport_traffic()),
        "openflights_rows": len(load_openflights_routes()),
        "movements_records": load_movements_summary()["record_count"],
    }
