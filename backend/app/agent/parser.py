from __future__ import annotations

import re

from app.services.airports import CITY_ALIASES, KNOWN_FOREIGN, resolve_airport_token
from app.services.data_store import airport_index

IATA_RE = re.compile(r"\b([A-Za-z]{3})\b")
WINDOW_RE = re.compile(r"\b(3|7|14|28)\s*(?:d|day|days)\b", re.I)
UNDER_RE = re.compile(r"(?:under|below|less than|max(?:imum)?)\s*(?:pkr\s*)?([0-9][0-9,]*)", re.I)
NONSTOP_RE = re.compile(r"\b(non[-\s]?stop|direct)\b", re.I)
CHEAPEST_RE = re.compile(r"\b(cheapest|cheap|lowest|least expensive|low fare|low price|buy|book a ticket)\b", re.I)
FASTEST_RE = re.compile(r"\b(fastest|shortest)\b", re.I)
SPIKE_RE = re.compile(r"\b(spik(?:e|ing)|surge|why are flights|price increase)\b", re.I)
COMPARE_RE = re.compile(r"\b(compare|vs\.?|versus)\b", re.I)
YEAR_RE = re.compile(r"\b(years?|yearly|annual|history|historical|over time|trend)\b", re.I)
PREDICT_RE = re.compile(r"\b(predict|prediction|estimate|estimated fare|forecast)\b", re.I)
MODEL_RE = re.compile(r"\b(model|accuracy|trained|machine learning|mae|rmse)\b", re.I)
AIRLINE_WORDS = [
    ("pakistan international", "Pakistan International Airlines"),
    ("pia", "Pakistan International Airlines"),
    ("airblue", "Airblue"),
    ("air blue", "Airblue"),
    ("air sial", "Air Sial"),
    ("airsial", "Air Sial"),
    ("fly jinnah", "Fly Jinnah"),
    ("serene", "Serene Air"),
]


def _find_airports(text: str) -> list[str]:
    hits: list[tuple[int, str]] = []
    lowered = text.lower()
    occupied: list[tuple[int, int]] = []

    def overlaps(start: int, end: int) -> bool:
        return any(not (end <= a or start >= b) for a, b in occupied)

    for city, code in sorted(CITY_ALIASES.items(), key=lambda item: -len(item[0])):
        for match in re.finditer(rf"\b{re.escape(city)}\b", lowered):
            if overlaps(match.start(), match.end()):
                continue
            hits.append((match.start(), code))
            occupied.append((match.start(), match.end()))

    for match in re.finditer(r"\b([A-Za-z]{3})\b", text):
        code = match.group(1).upper()
        if overlaps(match.start(), match.end()):
            continue
        known = code in airport_index() or code in KNOWN_FOREIGN
        explicit_unknown = match.group(1).isupper() and code not in {"PKR", "THE", "AND", "FOR", "DAY"}
        if known or explicit_unknown:
            hits.append((match.start(), code))
            occupied.append((match.start(), match.end()))

    found: list[str] = []
    for _, code in sorted(hits, key=lambda item: item[0]):
        if code not in found:
            found.append(code)
    return found


ALERT_RE = re.compile(
    r"\b(?:price[ -]drop alerts?|price alerts?|fare alerts?|alert me|notify me|remind me|"
    r"tell me (?:if|when|once)|let me know (?:if|when|once)|set (?:an? |my )?alert)\b",
    re.I,
)
ISO_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
ALERT_PRICE = r"(?:pkr|rs\.?|₨)?\s*(\d+(?:,\d{3})*(?:\.\d+)?)\s*(k|thousand)?"
ALERT_TARGET_RE = re.compile(
    r"\b(?:below|under|less than|lower than|beneath|cheaper than|drops? to|falls? to|"
    r"goes? to|target(?: price)?(?: of| is)?)\s*" + ALERT_PRICE, re.I,
)


def _alert_fields(text: str) -> dict:
    cleaned = ISO_DATE_RE.sub(" ", text)
    match = ALERT_TARGET_RE.search(cleaned)
    if not match:
        match = re.search(r"(?:pkr|rs\.?|₨)\s*" + ALERT_PRICE, cleaned, re.I)
    if not match:
        match = re.search(r"(\d[\d,]*)\s*(k|thousand)?\s*(?:pkr|rupees)\b", cleaned, re.I)
    target = None
    if match:
        value = float(match.group(1).replace(",", ""))
        if match.group(2):
            value *= 1000
        target = int(value)
    dates = ISO_DATE_RE.findall(text)
    return {
        "alert_target_pkr": target,
        "alert_date_from": dates[0] if dates else "",
        "alert_date_to": dates[1] if len(dates) > 1 else "",
    }


GROUND_RE = re.compile(
    r"\b(bus|buses|coach|coaches|daewoo|faisal movers|niazi|train|trains|railway|railways|rail|"
    r"tezgam|green line|karakoram|khyber mail|awam|jaffar|cheapest way|best way|how (?:can|do|should) i (?:go|travel)|"
    r"ways? to (?:go|travel)|by road)\b",
    re.I,
)
BUS_RE = re.compile(r"\b(bus|buses|coach|coaches|daewoo|faisal movers|niazi)\b", re.I)
TRAIN_RE = re.compile(r"\b(train|trains|railway|railways|rail|tezgam|green line|karakoram|khyber mail|awam|jaffar)\b", re.I)


FOG_RE = re.compile(r"\b(fog|smog|foggy|dhund|kohra|visibility)\b", re.I)


HOLIDAY_RE = re.compile(r"\b(eid|ramadan|ramazan|ashura|muharram|holiday|holidays|chutti|chuttiyan)\b", re.I)


def date_from_iso(value: str):
    from datetime import date
    return date.fromisoformat(value)


def parse_query(text: str) -> dict:
    raw = (text or "").strip()
    from app.agent.roman_urdu import is_roman_urdu, normalize_roman_urdu, requested_date
    from app.services.booking import today_pk

    roman = is_roman_urdu(raw)
    work = normalize_roman_urdu(raw) if roman else raw
    airports = _find_airports(work)
    window_match = WINDOW_RE.search(work)
    under_match = UNDER_RE.search(work)
    days = int(window_match.group(1)) if window_match else 7
    max_price = int(under_match.group(1).replace(",", "")) if under_match else None
    intent = "best_value"
    if HOLIDAY_RE.search(work) and not ALERT_RE.search(work):
        intent = "holiday"
    elif FOG_RE.search(work):
        intent = "fog_risk"
    elif GROUND_RE.search(work) and not ALERT_RE.search(work):
        intent = "ground_travel"
    elif ALERT_RE.search(work) and re.search(
        r"\b(?:alert|alerts|price|prices|fare|fares|drop|drops|fall|falls|below|under|pkr|cheap|cheaper|notify)\b",
        raw, re.I,
    ):
        intent = "price_alert"
    elif YEAR_RE.search(work) and re.search(r"\b(fare|fares|price|prices|high|low|expensive|cheap)\b", raw, re.I):
        intent = "fare_history"
    elif PREDICT_RE.search(work):
        intent = "predict_fare"
    elif MODEL_RE.search(work) and not airports:
        intent = "model_results"
    elif SPIKE_RE.search(work):
        intent = "surge"
    elif COMPARE_RE.search(work) and len(airports) >= 3:
        intent = "compare"
    elif CHEAPEST_RE.search(work):
        intent = "cheapest"
    elif FASTEST_RE.search(work):
        intent = "fastest"

    origin = airports[0] if airports else None
    destination = airports[1] if len(airports) > 1 else None
    compare_destination = None
    if intent == "compare" and len(airports) >= 3:
        # "Compare Islamabad to Skardu vs Gilgit" -> origin ISB, dest KDU, compare GIL
        origin = airports[0]
        destination = airports[1]
        compare_destination = airports[2]

    if roman and not window_match and intent in {"cheapest", "best_value", "fastest"}:
        from app.providers.snapshot import route_windows as _route_windows

        SNAPSHOT_WINDOWS = _route_windows(origin or "", destination or "")
        from app.services.booking import today_pk

        today = today_pk().isoformat()
        if days in SNAPSHOT_WINDOWS and SNAPSHOT_WINDOWS[days] < today:
            future = sorted((day, window) for window, day in SNAPSHOT_WINDOWS.items() if day >= today)
            if future:
                days = future[0][1]

    if not window_match and intent == "cheapest":
        # Prefer an upcoming saved flight when the user did not name a booking window.
        from app.providers.snapshot import route_windows as _route_windows

        SNAPSHOT_WINDOWS = _route_windows(origin or "", destination or "")
        from app.services.booking import today_pk

        today = today_pk().isoformat()
        if SNAPSHOT_WINDOWS[days] < today:
            future = sorted((day, window) for window, day in SNAPSHOT_WINDOWS.items() if day >= today)
            if future:
                days = future[0][1]
            else:
                days = 7

    airline = None
    lowered = work.lower()
    for word, name in AIRLINE_WORDS:
        if re.search(rf"\b{re.escape(word)}\b", lowered):
            airline = name
            break

    missing = []
    if intent in {"fare_history", "model_results", "holiday"}:
        missing = []
    else:
        if not origin:
            missing.append("origin")
        if not destination:
            missing.append("destination")

    result = {
        "raw": raw,
        "intent": intent,
        "origin": origin,
        "destination": destination,
        "compare_destination": compare_destination,
        "days_to_departure": days,
        "max_stops": 0 if NONSTOP_RE.search(work) else None,
        "max_price_pkr": max_price,
        "missing_fields": missing,
        "airports_mentioned": airports,
        "airline": airline,
        "language": "roman_urdu" if roman else "en",
    }
    if intent == "price_alert":
        result.update(_alert_fields(raw))
    if intent == "ground_travel":
        bus, train = bool(BUS_RE.search(work)), bool(TRAIN_RE.search(work))
        result["ground_mode"] = "bus" if bus and not train else "train" if train and not bus else "all"
        result["ground_sort"] = "fastest" if FASTEST_RE.search(work) else "cheapest"
        for key in ("origin", "destination"):
            if result.get(key) == "ISB":
                result[key] = "RWP"
    if roman:
        when = requested_date(raw, today_pk())
        if when:
            result["requested_date"] = when[0]
            result["requested_date_label"] = when[1]
            result["departure_date"] = when[0]
            result["days_to_departure"] = (date_from_iso(when[0]) - today_pk()).days
    return result
