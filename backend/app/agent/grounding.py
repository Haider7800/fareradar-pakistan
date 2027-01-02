from __future__ import annotations

import json
import re

NO_DATA_EN = "I don't have saved data for that."
NO_DATA_RU = "Mere paas is ke liye saved data nahi hai."

# Numbers that are part of names, units or fixed labels, not fare claims.
_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_TIME_RE = re.compile(r"\b\d{1,2}:\d{2}\b")
_URL_RE = re.compile(r"https?://\S+")
_ORDINAL_RE = re.compile(r"\b\d+(?:st|nd|rd|th)\b")
_ISO_TS_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?(?:\+\d{2}:\d{2}|Z)?")
_NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _norm(token: str) -> str:
    token = token.replace(",", "")
    if "." in token:
        token = token.rstrip("0").rstrip(".")
    return token


def numbers_in_text(text: str) -> list[str]:
    text = _URL_RE.sub(" ", text or "")
    text = _ORDINAL_RE.sub(" ", text)
    found: list[str] = []
    for m in _ISO_TS_RE.findall(text):
        found.append(m)
    text = _ISO_TS_RE.sub(" ", text)
    for regex in (_DATE_RE, _TIME_RE):
        for m in regex.findall(text):
            found.append(m)
        text = regex.sub(" ", text)
    for m in _NUM_RE.findall(text):
        found.append(_norm(m))
    return found


def numbers_in_data(data) -> set[str]:
    text = json.dumps(data, ensure_ascii=False, default=str)
    out = set(numbers_in_text(text))
    # Also allow the integer form of floats such as 39636.0 -> 39636 and rounded forms.
    for m in re.findall(r"-?\d+\.\d+", text):
        try:
            value = float(m)
        except ValueError:
            continue
        out.add(_norm(str(int(value))))
        out.add(_norm(str(int(round(value)))))
        out.add(_norm(f"{value:.1f}"))
    return out


def answer_text(response: dict) -> str:
    parts: list[str] = []
    explanation = response.get("explanation") or {}
    if explanation.get("title"):
        parts.append(str(explanation["title"]))
    parts.extend(str(b) for b in explanation.get("bullets") or [])
    booking = response.get("booking_answer") or {}
    if booking.get("text") and booking["text"] not in parts:
        parts.append(str(booking["text"]))
    if response.get("llm_narrative"):
        parts.append(str(response["llm_narrative"]))
    return "\n".join(parts)


def evidence(response: dict) -> dict:
    """Everything the tools returned, which is the only allowed source of numbers."""
    keys = [
        "trace", "search", "compare_search", "ranking", "surge", "fare_history", "prediction",
        "model_evaluation", "price_alert", "ground_travel", "fog_risk", "holidays", "booking_answer",
        "parsed", "error", "verdict", "explanation", "distribution",
    ]
    data = {k: response.get(k) for k in keys if response.get(k) is not None}
    # Step timings are metadata, not fare data.
    data["trace"] = [{k: v for k, v in step.items() if k != "latency_ms"} for step in response.get("trace") or []]
    search = response.get("search") or {}
    if search.get("origin") and search.get("destination"):
        try:
            from app.services.analytics import route_movements

            data["movements"] = route_movements(search["origin"], search["destination"])
        except Exception:
            pass
    return data


def check_grounded(response: dict) -> dict:
    text = answer_text(response)
    allowed = numbers_in_data(evidence(response))
    # Numbers the user typed are allowed to be repeated back (for example a budget).
    allowed |= set(numbers_in_text(response.get("query") or ""))
    missing = [n for n in numbers_in_text(text) if n not in allowed]
    return {"grounded": not missing, "unsupported_numbers": missing, "checked_numbers": len(numbers_in_text(text))}
