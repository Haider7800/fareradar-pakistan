from __future__ import annotations

from app.services.data_store import airport_index, load_airports

CITY_ALIASES = {
    "karachi": "KHI",
    "lahore": "LHE",
    "islamabad": "ISB",
    "rawalpindi": "ISB",
    "peshawar": "PEW",
    "quetta": "UET",
    "multan": "MUX",
    "sialkot": "SKT",
    "faisalabad": "LYP",
    "gilgit": "GIL",
    "skardu": "KDU",
    "gwadar": "GWD",
    "turbat": "TUK",
    "sukkur": "SKZ",
    "bahawalpur": "BHV",
    "rahim yar khan": "RYK",
    "dera ghazi khan": "DEA",
    "dg khan": "DEA",
    "chitral": "CJL",
    "hyderabad": "HDD",
    "nawabshah": "WNS",
    "shaheed benazirabad": "WNS",
    "muzaffarabad": "MFG",
    "zhob": "PZH",
    "dalbandin": "DBA",
    "khuzdar": "KDD",
}

# Common international codes used only to produce a clear rejection message.
KNOWN_FOREIGN = {
    "DXB": "Dubai",
    "AUH": "Abu Dhabi",
    "DOH": "Doha",
    "JED": "Jeddah",
    "RUH": "Riyadh",
    "LHR": "London Heathrow",
    "LGW": "London Gatwick",
    "JFK": "New York JFK",
    "IST": "Istanbul",
    "KUL": "Kuala Lumpur",
    "BKK": "Bangkok",
    "DEL": "Delhi",
    "BOM": "Mumbai",
}


class RouteValidationError(Exception):
    def __init__(self, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


def resolve_airport_token(token: str) -> str | None:
    if not token:
        return None
    cleaned = token.strip()
    upper = cleaned.upper()
    if upper in airport_index():
        return upper
    alias = CITY_ALIASES.get(cleaned.lower())
    if alias:
        return alias
    return None


def lookup_airports(query: str, limit: int = 8) -> list[dict]:
    q = (query or "").strip().lower()
    rows = load_airports()
    if not q:
        return rows[:limit]
    scored = []
    for row in rows:
        hay = " ".join(
            [
                row["iata_code"],
                row["name"],
                row["municipality"],
                row["icao_code"],
            ]
        ).lower()
        if q in hay or row["iata_code"].lower().startswith(q):
            scored.append(row)
    return scored[: max(1, min(limit, 23))]


def validate_pk_route(origin: str, destination: str) -> dict:
    origin_code = (origin or "").strip().upper()
    dest_code = (destination or "").strip().upper()
    index = airport_index()

    if not origin_code or not dest_code:
        raise RouteValidationError(
            "MISSING_AIRPORT",
            "Both origin and destination Pakistani airport codes are required.",
        )
    if origin_code == dest_code:
        raise RouteValidationError(
            "SAME_AIRPORT",
            f"Origin and destination cannot both be {origin_code}.",
            {"origin": origin_code, "destination": dest_code},
        )

    origin_ok = origin_code in index
    dest_ok = dest_code in index
    if origin_ok and dest_ok:
        return {
            "ok": True,
            "scope": "PAKISTAN_DOMESTIC",
            "origin": index[origin_code],
            "destination": index[dest_code],
            "credits_spent": 0,
        }

    foreign = []
    unknown = []
    for code, present in ((origin_code, origin_ok), (dest_code, dest_ok)):
        if present:
            continue
        if code in KNOWN_FOREIGN or (len(code) == 3 and code.isalpha()):
            if code in KNOWN_FOREIGN:
                foreign.append(code)
            else:
                unknown.append(code)
        else:
            unknown.append(code)

    if foreign or (not origin_ok or not dest_ok):
        # Any non-PK or unknown endpoint is rejected before a provider call.
        if foreign and not unknown:
            raise RouteValidationError(
                "DOMESTIC_ONLY",
                "FareRadar Pakistan accepts only journeys where both airports are scheduled Pakistani airports. "
                f"Rejected non-domestic endpoint(s): {', '.join(foreign)}. Zero API credits spent.",
                {"origin": origin_code, "destination": dest_code, "foreign": foreign, "credits_spent": 0},
            )
        raise RouteValidationError(
            "UNKNOWN_AIRPORT",
            "Unknown or non-Pakistani airport code. Use a scheduled Pakistani IATA code such as KHI, LHE, ISB, PEW, UET, MUX, GIL or KDU. Zero API credits spent.",
            {
                "origin": origin_code,
                "destination": dest_code,
                "unknown": unknown or [c for c, ok in ((origin_code, origin_ok), (dest_code, dest_ok)) if not ok],
                "credits_spent": 0,
            },
        )

    raise RouteValidationError("INVALID_ROUTE", "Route validation failed.", {"credits_spent": 0})
