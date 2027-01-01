from __future__ import annotations

import re
from datetime import date, timedelta

# Roman Urdu words that are not also ordinary English travel words.
MARKERS = {
    "se", "ka", "ki", "ke", "ko", "hai", "hain", "jana", "jaana", "sasta", "sasti",
    "sab", "kiraya", "kiraye", "aaj", "kal", "parson", "parsoon", "agle", "aglay",
    "hafte", "haftay", "jumma", "jummay", "juma", "jumay", "jahaz", "jahaaz",
    "mein", "kam", "pindi", "isloo", "chahiye", "chahye", "kitna", "kitne",
    "batao", "bataen", "mujhe", "mujhay", "wala", "wali", "subah", "shaam",
    "dhund", "kohra", "sasti", "jaldi",
}

ALIASES = {
    "pindi": "rawalpindi",
    "pindi.": "rawalpindi",
    "isloo": "islamabad",
    "islu": "islamabad",
    "khi": "karachi",
    "lhe": "lahore",
    "isb": "islamabad",
    "mux": "multan",
    "pew": "peshawar",
    "uet": "quetta",
    "lyp": "faisalabad",
}

PHRASES = [
    (r"\bsab se sasta\b", "cheapest"),
    (r"\bsab se sasti\b", "cheapest"),
    (r"\bsasti\b", "cheapest"),
    (r"\bsasta\b", "cheapest"),
    (r"\bjaldi\b", "fastest"),
    (r"\bjahaz\b", "flight"),
    (r"\bjahaaz\b", "flight"),
    (r"\bkiraya\b", "fare"),
    (r"\bkiraye\b", "fare"),
    (r"\b(\d[\d,]*)\s*se kam\b", r"under \1"),
    (r"\bse kam\b", "under"),
    (r"\bchuttiyan\b", "holiday"),
    (r"\bchutti\b", "holiday"),
    (r"\bramazan\b", "ramadan"),
]


def is_roman_urdu(text: str) -> bool:
    words = re.findall(r"[a-zA-Z]+", (text or "").lower())
    return any(word in MARKERS for word in words)


def _replace_aliases(text: str) -> str:
    def repl(match: re.Match) -> str:
        token = match.group(0)
        low = token.lower()
        if low == "lhr":
            # LHR is London Heathrow. Lhr and lhr are the Lahore short form used in Roman Urdu.
            return "lahore" if token != "LHR" else token
        return ALIASES.get(low, token)

    return re.sub(r"\b[A-Za-z]+\b", repl, text)


def normalize_roman_urdu(text: str) -> str:
    out = _replace_aliases(text or "")
    for pattern, replacement in PHRASES:
        out = re.sub(pattern, replacement, out, flags=re.I)
    return out


def requested_date(text: str, today: date) -> tuple[str, str] | None:
    """Return (iso date, Roman Urdu label) for a relative day word."""
    low = (text or "").lower()
    if re.search(r"\bagle\s+hafte\b|\baglay\s+haftay\b|\bagle\s+haftay\b", low):
        return (today + timedelta(days=7)).isoformat(), "agle hafte"
    if re.search(r"\bis\s+jum(?:m)?ay\b|\bis\s+jum(?:m)?a\b", low):
        # Friday is weekday 4. If today is Friday, "is jummay" means today.
        ahead = (4 - today.weekday()) % 7
        return (today + timedelta(days=ahead)).isoformat(), "is jummay"
    if re.search(r"\bparsoo?n\b", low):
        return (today + timedelta(days=2)).isoformat(), "parson"
    if re.search(r"\bkal\b", low):
        return (today + timedelta(days=1)).isoformat(), "kal"
    if re.search(r"\baaj\b", low):
        return today.isoformat(), "aaj"
    return None


NAMES = {
    "KHI": "Karachi", "LHE": "Lahore", "ISB": "Islamabad", "RWP": "Rawalpindi",
    "PEW": "Peshawar", "UET": "Quetta", "MUX": "Multan", "LYP": "Faisalabad",
    "GIL": "Gilgit", "KDU": "Skardu", "SKT": "Sialkot",
}


def _name(code: str) -> str:
    return NAMES.get((code or "").upper(), code or "")


def _money(value) -> str:
    if value is None:
        return "kiraya confirm nahi"
    return f"PKR {int(round(value)):,}"


def roman_urdu_reply(response: dict) -> dict | None:
    parsed = response.get("parsed") or {}
    intent = parsed.get("intent")
    origin = parsed.get("origin") or ""
    destination = parsed.get("destination") or ""
    route = f"{_name(origin)} se {_name(destination)}" if origin and destination else ""
    error = response.get("error")
    if error:
        if not origin or not destination:
            title = "Shehar ka naam likhein, masalan: Lahore se Karachi sab se sasta ticket."
        else:
            title = "Yeh sawal poora nahi ho saka. Do Pakistani shehar likhein."
        bullets = []
        if error.get("message"):
            bullets.append(error["message"])
        return {"title": title, "bullets": [], "language": "roman_urdu"}

    if intent == "holiday":
        holidays = response.get("holidays") or {}
        eid = holidays.get("next_eid") or {}
        if not eid:
            return {"title": "Agli Eid ki tareekh is list mein nahi mili.", "bullets": [], "language": "roman_urdu"}
        alt = f" ya {eid['alternate_date']}" if eid.get("alternate_date") else ""
        title = (
            f"Agli Eid: {eid.get('name')} {eid.get('date')}{alt} "
            f"(expected, moon sighting par munhasir), {eid.get('days_away')} din baad."
        )
        bullets = []
        if eid.get("travel_rush_from"):
            bullets.append(
                f"Travel rush: {eid['travel_rush_from']} se {eid['travel_rush_to']}. "
                "Book early: Eid se pehle safar ki demand aksar barh jati hai."
            )
        pbs = (holidays.get("pbs_comparison") or {}).get("conclusion")
        if pbs:
            bullets.append("PBS data mein Eid ka wazeh surge nazar nahi aata. Tafseel neeche English mein hai.")
        return {"title": title, "bullets": bullets, "language": "roman_urdu"}

    if intent == "fog_risk":
        fog = response.get("fog_risk") or {}
        status = fog.get("status")
        place = _name(fog.get("origin") or origin or "") or "airport"
        day = fog.get("date") or ""
        if status == "not_available_yet":
            title = f"{place} ke liye {day} ka forecast abhi available nahi."
        elif status and status != "ok":
            title = f"{place} ka mausam data abhi nahi mil saka."
        else:
            level = fog.get("label") or ""
            title = f"{place} se flight, {day}: dhund aur smog ka risk {level}."
        bullets = ["Yeh mausam ka risk hai, cancellation ki prediction nahi."]
        return {"title": title, "bullets": bullets, "language": "roman_urdu"}

    if intent == "ground_travel":
        ground = response.get("ground_travel") or {}
        listings = ground.get("listings") or {}
        mode = parsed.get("ground_mode") or "all"
        bullets = []
        if mode in ("train", "bus") and listings.get(mode):
            first = listings[mode][0]
            fare = _money(first.get("lowest_fare_pkr"))
            name = first.get("service") or first.get("operator") or mode
            title = f"{route} {mode} ka kiraya: {name}, {fare}."
            for item in listings[mode][:4]:
                fare = _money(item.get("lowest_fare_pkr"))
                when = f", rawangi {item['departure_time']}" if item.get("departure_time") else ""
                bullets.append(f"{item.get('service')}: {fare}{when}")
        elif ground.get("cheapest_mode"):
            item = (ground.get("modes") or {}).get(ground["cheapest_mode"]) or {}
            title = f"{route} sab se sasta tareeqa: {ground['cheapest_mode']}, {_money(item.get('price_pkr'))}."
        else:
            title = f"{route} ka bus ya train kiraya confirm nahi."
        bullets.append("Yeh saved snapshot ke kiraye hain. Koi naya kiraya nahi banaya gaya.")
        return {"title": title, "bullets": bullets, "language": "roman_urdu"}

    ranking = response.get("ranking") or {}
    pick = ranking.get("pick") or {}
    search = response.get("search") or {}
    offers = search.get("offers") or []
    if intent == "cheapest" and offers:
        cheap = min(offers, key=lambda o: o["price_pkr"])
        pick = cheap
    if not pick:
        if parsed.get("max_price_pkr"):
            warning = f"{_money(parsed['max_price_pkr'])} se kam koi saved flight nahi mili. Koi naya kiraya nahi banaya gaya."
        else:
            warning = "Is route par koi saved kiraya nahi mila. Koi naya kiraya nahi banaya gaya."
        return {"title": warning, "bullets": [], "language": "roman_urdu"}

    label = "sab se sasta ticket" if intent == "cheapest" else "behtareen ticket"
    if intent == "fastest":
        label = "sab se jaldi ticket"
    title = (
        f"{_name(pick.get('origin') or origin)} se {_name(pick.get('destination') or destination)} {label}: "
        f"{pick.get('airline')}, {_money(pick.get('price_pkr'))}, "
        f"{pick.get('departure_date')} {pick.get('dep_time') or ''}."
    ).replace("  ", " ")
    bullets = []
    if parsed.get("max_price_pkr"):
        bullets.append(f"Budget: {_money(parsed['max_price_pkr'])} se kam.")
    if parsed.get("requested_date"):
        bullets.append(
            f"Aap ne {parsed.get('requested_date_label') or 'yeh din'} ({parsed['requested_date']}) poocha. "
            f"Dikhaye gaye saved flights {pick.get('departure_date')} ke hain, kyun ke snapshot mein wohi qareeb tareen din hai."
        )
    source = pick.get("source_label")
    if source:
        bullets.append(f"Source: {source}.")
    return {"title": title, "bullets": bullets, "language": "roman_urdu"}
