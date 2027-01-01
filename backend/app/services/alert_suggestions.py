from __future__ import annotations

import math

from app.services.data_store import airport_index
from app.services.ground import ALIASES, load_ground


def _money(value: float) -> str:
    return f"PKR {value:,.0f}" if float(value).is_integer() else f"PKR {value:,}"


def _known(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0


def _place(code: str) -> str:
    ground = ALIASES.get(code)
    for city in load_ground()["cities"]:
        if city["code"] == ground:
            return city["name"]
    airport = airport_index().get(code)
    if airport and airport.get("municipality"):
        return airport["municipality"]
    return code


def describe_option(option: dict) -> str:
    label = "Train" if option["mode"] == "train" else "Bus"
    parts = [f"{label} {option['name']} {option['class']}", _money(option["fare_pkr"])]
    if option.get("fare_max_pkr"):
        parts[-1] += f" (some departures up to {_money(option['fare_max_pkr'])})"
    if option.get("duration_text"):
        parts.append(option["duration_text"])
    return ", ".join(parts)


def suggest_ground(origin: str, destination: str, target: int) -> dict:
    """Find saved bus and train fares for the same directed city pair."""
    o = ALIASES.get((origin or "").strip().upper())
    d = ALIASES.get((destination or "").strip().upper())
    services = [
        s for s in load_ground()["services"]
        if o and d and s["origin"] == o and s["destination"] == d and s["mode"] in ("bus", "train")
    ]
    options = []
    for s in services:
        if s["mode"] == "train":
            name = s.get("service_name") or s["operator"]
            if s.get("service_number"):
                name += f" {s['service_number']}"
        else:
            name = s["operator"]
        for index, fare in enumerate(s.get("fares") or []):
            price = fare.get("fare_pkr")
            if not _known(price):
                continue
            item = {
                "id": f"{s['id']}-{index}",
                "mode": s["mode"],
                "operator": s["operator"],
                "name": name,
                "service_number": s.get("service_number"),
                "class": fare.get("class") or "Check on operator site",
                "fare_pkr": price,
                "duration_text": s.get("duration_text") or None,
                "booking_url": s["booking_url"],
                "booking_label": s.get("booking_label") or s["operator"],
                "source_url": s["source_url"],
                "source_name": "Pakistan Era (pakera.pk)",
                "source_observed": s.get("source_observed"),
                "collected_on": s["collected_on"],
                "source_label": f"Source · collected {s['collected_on']}",
                "above_budget_pkr": max(0, price - target),
            }
            if _known(fare.get("fare_max_pkr")):
                item["fare_max_pkr"] = fare["fare_max_pkr"]
            options.append((item, s.get("duration_minutes")))

    options.sort(key=lambda pair: (
        pair[0]["fare_pkr"],
        pair[1] is None,
        pair[1] or 0,
    ))
    ordered = [item for item, _ in options]
    within = [item for item in ordered if item["fare_pkr"] <= target]
    result = {
        "title": "Cheaper ways within your budget",
        "status": "no_data",
        "origin": o,
        "destination": d,
        "target_price_pkr": target,
        "options": within,
        "closest": None,
        "message": "",
    }
    route = f"{_place(origin)} to {_place(destination)}"
    if within:
        modes = {item["mode"] for item in within}
        way = "train or bus" if len(modes) == 2 else "train" if "train" in modes else "bus"
        result["status"] = "within_budget"
        result["message"] = (
            f"We suggest you buy a {way} ticket. "
            f"Cheapest saved option within {_money(target)}: {describe_option(within[0])}."
        )
    elif ordered:
        closest = ordered[0]
        result["status"] = "closest"
        result["closest"] = closest
        label = "Train" if closest["mode"] == "train" else "Bus"
        result["message"] = (
            f"Closest: {label} {closest['name']} {closest['class']}, {_money(closest['fare_pkr'])}, "
            f"{_money(closest['above_budget_pkr'])} above your budget"
        )
    elif services:
        result["message"] = (
            f"No confirmed bus or train fares are saved for {route}. Check on the operator site."
        )
    else:
        result["message"] = f"No bus or train data is saved for {route}."
    return result
