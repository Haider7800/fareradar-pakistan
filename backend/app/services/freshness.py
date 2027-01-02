from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

PKT = timezone(timedelta(hours=5))
from pathlib import Path

from app.core.config import DATA_DIR

SNAPSHOT_DIR = DATA_DIR / "snapshots"
BASE_SNAPSHOT_FILE = "pk_domestic_fares_live_2026_12_20.csv"
BASE_COLLECTED_AT = "2026-12-20T04:30:00+05:00"
BASE_SOURCE = "Live airline and booking partner fare search snapshot (2026-12-20 PKT)"

# Live fares are treated as fresh for 6 hours. Saved snapshots never become "live";
# they keep the "snapshot" status and show their age.
LIVE_TTL_HOURS = 6
SNAPSHOT_TTL_HOURS = 6

CHECK_BEFORE_PAYING = "Saved fare: check the live price on the booking site before paying."


def _parse(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def freshness_for(offer: dict, now: datetime | None = None) -> dict:
    """Return source, fetched_at, TTL and last-verified state for one fare record."""
    now = now or datetime.now(timezone.utc)
    fetched_raw = offer.get("fetched_at") or offer.get("retrieved_at")
    fetched = _parse(fetched_raw)
    is_live = offer.get("provider") == "serpapi" or offer.get("mode") == "live"
    ttl_hours = LIVE_TTL_HOURS if is_live else SNAPSHOT_TTL_HOURS
    age_hours = max(0.0, (now - fetched).total_seconds() / 3600.0) if fetched else None
    age_days = int(age_hours // 24) if age_hours is not None else None
    stale = bool(age_hours is not None and age_hours > ttl_hours)
    if is_live:
        status = "stale" if stale else "fresh"
    else:
        status = "snapshot"
    cached = bool(offer.get("cached"))
    if is_live:
        state = "Old/Stale" if stale else ("Cached" if cached else "Live")
    else:
        state = "Old/Stale" if stale else "Saved"
    pkt = fetched.astimezone(PKT) if fetched else None
    collected_at_pkt = pkt.strftime("%Y-%m-%d %H:%M PKT") if pkt else None
    if age_hours is None:
        age_text = "age unknown"
    elif age_hours < 1:
        age_text = "less than 1 hour ago"
    elif age_hours < 24:
        h = int(age_hours)
        age_text = f"{h} hour{'s' if h != 1 else ''} ago"
    else:
        age_text = f"{age_days} day{'s' if age_days != 1 else ''} ago"
    state_label = {
        "Live": "Live",
        "Cached": "Cached live fare",
        "Saved": "Saved fare",
        "Old/Stale": "Old saved fare" if not is_live else "Old live fare",
    }[state]
    freshness_line = (
        f"{state_label} · collected {collected_at_pkt} · {age_text}" if collected_at_pkt else f"{state_label} · collection time unknown"
    )
    verified_date = fetched.date().isoformat() if fetched else None
    if verified_date is None:
        label = "Last verified: unknown"
    elif age_days == 0:
        label = f"Last verified {verified_date} · today"
    else:
        label = f"Last verified {verified_date} · {age_days} day{'s' if age_days != 1 else ''} old"
    return {
        "source": offer.get("source") or offer.get("source_label"),
        "fetched_at": fetched_raw,
        "ttl_hours": ttl_hours,
        "freshness_status": status,
        "is_stale": stale,
        "age_hours": round(age_hours, 1) if age_hours is not None else None,
        "age_days": age_days,
        "last_verified_label": label,
        "fare_state": state,
        "fare_state_label": state_label,
        "collected_at_pkt": collected_at_pkt,
        "age_text": age_text,
        "freshness_line": freshness_line,
        "freshness_note": CHECK_BEFORE_PAYING if (stale or not is_live) else "Live fare fetched within the last 6 hours. The booking site shows the final price.",
    }


def annotate_freshness(offers: list[dict], now: datetime | None = None) -> list[dict]:
    now = now or datetime.now(timezone.utc)
    return [{**offer, **freshness_for(offer, now)} for offer in offers]


def search_freshness(search: dict, now: datetime | None = None) -> dict:
    """Summary for a whole search result, used for the stale banner."""
    now = now or datetime.now(timezone.utc)
    offer_times = sorted(o.get("fetched_at") or o.get("retrieved_at") for o in search.get("offers") or [] if (o.get("fetched_at") or o.get("retrieved_at")))
    probe = {
        "retrieved_at": offer_times[-1] if offer_times else search.get("retrieved_at"),
        "provider": search.get("provider"),
        "source_label": search.get("source_label"),
    }
    info = freshness_for(probe, now)
    mode = search.get("mode") or "snapshot"
    if mode == "snapshot" and not (search.get("offers") or []):
        banner = None
    elif mode == "snapshot":
        banner = (
            f"{info['freshness_line']}. "
            "These are real recorded fares, not live prices. Check the live price before paying."
        )
    elif info["is_stale"]:
        banner = f"These live fares are older than {info['ttl_hours']} hours. {info['last_verified_label']}. Check the live price before paying."
    else:
        banner = None
    collections = sorted({o.get("fetched_at") or o.get("retrieved_at") for o in search.get("offers") or [] if (o.get("fetched_at") or o.get("retrieved_at"))})
    return {
        **info,
        "mode": mode,
        "show_stale_banner": banner is not None,
        "banner": banner,
        "collection_times": collections,
        "snapshot_count": len(list_snapshot_files()) + 1,
    }


def list_snapshot_files() -> list[Path]:
    """Immutable collected snapshots: data/snapshots/YYYY-MM-DD/*.json."""
    if not SNAPSHOT_DIR.exists():
        return []
    return sorted(p for p in SNAPSHOT_DIR.glob("*/*.json") if p.is_file())


def load_collected_snapshots() -> list[dict]:
    """Flatten collected snapshot files into fare rows in the base CSV shape."""
    rows: list[dict] = []
    for path in list_snapshot_files():
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        fetched_at = payload.get("fetched_at")
        collected = _parse(fetched_at)
        source = payload.get("source") or "SerpApi Google Flights"
        for offer in payload.get("offers") or []:
            try:
                departure = offer["departure_date"]
                days = offer.get("days_to_departure")
                if days is None and collected is not None:
                    days = (datetime.fromisoformat(departure).date() - collected.date()).days
                rows.append(
                    {
                        "collected_at_pkt": fetched_at,
                        "origin": str(offer["origin"]).upper(),
                        "destination": str(offer["destination"]).upper(),
                        "route": f"{str(offer['origin']).upper()}-{str(offer['destination']).upper()}",
                        "departure_date": departure,
                        "days_to_departure": int(days),
                        "airline": offer.get("airline") or "Unknown",
                        "dep_time": offer.get("dep_time") or "",
                        "arr_time": offer.get("arr_time") or "",
                        "stops": int(offer.get("stops") or 0),
                        "layover_info": offer.get("layover_info") or "",
                        "duration_minutes": int(offer.get("duration_minutes") or 0),
                        "duration_text": offer.get("duration_text") or "",
                        "price_pkr": int(offer["price_pkr"]),
                        "currency": "PKR",
                        "cabin": "economy",
                        "source": source,
                        "snapshot_file": str(path.relative_to(DATA_DIR.parent)),
                    }
                )
            except (KeyError, TypeError, ValueError):
                continue
    return rows
