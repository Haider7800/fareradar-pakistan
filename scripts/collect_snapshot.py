#!/usr/bin/env python3
"""Collect an immutable fare snapshot from SerpApi Google Flights.

Routes: KHI-LHE, KHI-ISB, LHE-ISB, both directions (6 directional routes).
Windows: 28, 14, 7 and 3 days ahead of today (Pakistan time).
That is 6 x 4 = 24 searches per collection.

Each search is written to its own JSON file:
    data/snapshots/YYYY-MM-DD/ORIGIN-DESTINATION-Dd.json
with source, fetched_at, departure_date, days_to_departure and the returned offers.
Files are never overwritten: if a file already exists it is skipped (and no search is spent).

The API key is read from the SERPAPI_API_KEY environment variable and is never printed or saved.
If the key is missing, the script exits cleanly with status 0 and collects nothing.

Usage:
    python scripts/collect_snapshot.py            # collect (needs SERPAPI_API_KEY)
    python scripts/collect_snapshot.py --dry-run  # show the plan, no searches
    python scripts/collect_snapshot.py --min-days-between 3   # skip if a collection is newer than 3 days
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

SNAPSHOT_DIR = ROOT / "data" / "snapshots"
ROUTES = [("KHI", "LHE"), ("LHE", "KHI"), ("KHI", "ISB"), ("ISB", "KHI"), ("LHE", "ISB"), ("ISB", "LHE")]
WINDOWS = [28, 14, 7, 3]
PKT = timezone(timedelta(hours=5))
SOURCE = "SerpApi Google Flights"


def last_collection_date() -> date | None:
    if not SNAPSHOT_DIR.exists():
        return None
    dates = []
    for p in SNAPSHOT_DIR.iterdir():
        if p.is_dir():
            try:
                dates.append(date.fromisoformat(p.name))
            except ValueError:
                continue
    return max(dates) if dates else None


def write_immutable(path: Path, payload: dict) -> bool:
    """Create the file only if it does not exist. Returns False if it already existed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    return True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--min-days-between", type=int, default=0)
    parser.add_argument("--date", default=None, help="Collection date (YYYY-MM-DD), default today in Pakistan")
    args = parser.parse_args()

    today = date.fromisoformat(args.date) if args.date else datetime.now(PKT).date()
    plan = [(o, d, w, (today + timedelta(days=w)).isoformat()) for w in WINDOWS for (o, d) in ROUTES]
    print(f"Collection date {today}: {len(plan)} searches planned ({len(ROUTES)} directional routes x {len(WINDOWS)} windows).")

    if args.min_days_between > 0:
        last = last_collection_date()
        if last and (today - last).days < args.min_days_between and last != today:
            print(f"Last collection was {last}, less than {args.min_days_between} days ago. Skipping to stay within the monthly budget.")
            return 0

    key = os.environ.get("SERPAPI_API_KEY", "").strip()
    if not key and not args.dry_run:
        print("SERPAPI_API_KEY is not set. Skipping snapshot collection.")
        return 0

    if args.dry_run:
        for o, d, w, dep in plan:
            print(f"  {o}-{d} {w}d -> {dep}")
        return 0

    import httpx

    from app.providers.serpapi import normalize_serpapi

    out_dir = SNAPSHOT_DIR / today.isoformat()
    spent = written = skipped = failed = 0
    for o, d, w, dep in plan:
        path = out_dir / f"{o}-{d}-{w}d.json"
        if path.exists():
            print(f"  exists, not overwritten: {path.relative_to(ROOT)}")
            skipped += 1
            continue
        params = {
            "engine": "google_flights",
            "departure_id": o,
            "arrival_id": d,
            "outbound_date": dep,
            "type": 2,
            "adults": 1,
            "travel_class": 1,
            "currency": "PKR",
            "hl": "en",
            "gl": "pk",
            "api_key": key,
        }
        fetched_at = datetime.now(PKT).isoformat(timespec="seconds")
        try:
            resp = httpx.get("https://serpapi.com/search.json", params=params, timeout=60)
            spent += 1
            payload = resp.json()
        except Exception as exc:  # network error: do not write a file
            print(f"  {o}-{d} {w}d: request failed ({type(exc).__name__})")
            failed += 1
            continue
        error = payload.get("error")
        if resp.status_code != 200 or (error and "hasn't returned any results" not in str(error)):
            message = str(error or resp.status_code).replace(key, "***")
            print(f"  {o}-{d} {w}d: provider error: {message}")
            failed += 1
            continue
        offers = normalize_serpapi(payload, o, d, dep)
        clean = []
        for offer in offers:
            offer = {k: v for k, v in offer.items() if k not in {"live_booking_options"}}
            offer["days_to_departure"] = w
            offer["fetched_at"] = fetched_at
            clean.append(offer)
        record = {
            "schema": "fareradar.snapshot.v1",
            "source": SOURCE,
            "fetched_at": fetched_at,
            "collection_date": today.isoformat(),
            "origin": o,
            "destination": d,
            "route": f"{o}-{d}",
            "departure_date": dep,
            "days_to_departure": w,
            "currency": "PKR",
            "cabin": "economy",
            "journey_scope": "ONE_WAY",
            "offer_count": len(clean),
            "provider_note": str(error) if error else None,
            "offers": clean,
        }
        if write_immutable(path, record):
            written += 1
            prices = [x["price_pkr"] for x in clean]
            print(f"  {o}-{d} {w}d {dep}: {len(clean)} offers" + (f", lowest PKR {min(prices):,}" if prices else ""))
        time.sleep(1)
    print(f"Done. searches spent {spent}, files written {written}, skipped existing {skipped}, failed {failed}.")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
