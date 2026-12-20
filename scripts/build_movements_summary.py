"""Rebuild the lightweight CAA movements summary from the full CSV."""

from __future__ import annotations

import csv
import json
import statistics
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "pk_domestic_flight_movements_caa_2024_2025.csv"
OUT = ROOT / "data" / "pk_domestic_flight_movements_summary.json"


def parse_time(value: str):
    value = (value or "").strip()
    if not value:
        return None
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def delay_stats(values: list[float]) -> dict | None:
    if not values:
        return None
    ordered = sorted(values)
    n = len(ordered)

    def pct(p: float) -> float:
        k = (n - 1) * p
        lo = int(k)
        hi = min(lo + 1, n - 1)
        return round(ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo), 1)

    return {
        "n": n,
        "median_min": round(statistics.median(ordered), 1),
        "p90_min": pct(0.90),
        "mean_min": round(statistics.mean(ordered), 1),
    }


def main() -> None:
    rows = list(csv.DictReader(SRC.open(encoding="utf-8")))
    by_airline = Counter()
    by_status = Counter()
    by_month = Counter()
    by_route = Counter()
    by_sheet = Counter()
    airline_status = defaultdict(Counter)
    route_airline = defaultdict(Counter)
    delays: list[float] = []
    airline_delays = defaultdict(list)
    unmapped = 0
    same_city = 0

    for row in rows:
        by_airline[row["airline_name"] or "unknown"] += 1
        by_status[row["status_norm"] or "unknown"] += 1
        month = (row["date"] or "")[:7]
        if month:
            by_month[month] += 1
        sheet = row["sheet_iata"]
        other = row["other_city_iata"]
        by_sheet[sheet] += 1
        if not other:
            unmapped += 1
        elif other == sheet:
            same_city += 1
        else:
            route = f"{sheet}-{other}"
            by_route[route] += 1
            route_airline[route][row["airline_name"]] += 1
        airline_status[row["airline_name"]][row["status_norm"]] += 1
        if row["status_norm"] == "departed":
            sched = parse_time(row["scheduled_time"])
            actual = parse_time(row["actual_departure_time"])
            if sched and actual:
                delta = (actual - sched).total_seconds() / 60.0
                if delta < -12 * 60:
                    delta += 24 * 60
                delays.append(delta)
                airline_delays[row["airline_name"]].append(delta)

    summary = {
        "source_file": "pk_domestic_flight_movements_caa_2024_2025.csv",
        "provenance": (
            "Pakistan Civil Aviation Authority flight monitor records, domestic subset, "
            "via Open Data Pakistan (Gallup Pakistan). License: Creative Commons Attribution."
        ),
        "record_count": len(rows),
        "date_min": min(row["date"] for row in rows),
        "date_max": max(row["date"] for row in rows),
        "note": (
            "Records are departure-sheet observations from five CAA airport sheets "
            "(KHI, ISB, LHE, PEW, MUX). The other-city field does not independently label "
            "origin vs destination; sheets include a departure time, so rows are treated as "
            "departures from the sheet airport. No fare fields exist in this file."
        ),
        "quality": {"unmapped_other_city": unmapped, "same_city_as_sheet": same_city},
        "by_airline": dict(by_airline.most_common()),
        "by_status": dict(by_status),
        "by_month": dict(sorted(by_month.items())),
        "by_sheet_airport": dict(by_sheet.most_common()),
        "airline_status": {key: dict(val) for key, val in airline_status.items()},
        "delay_departed": delay_stats(delays),
        "delay_by_airline": {
            key: delay_stats(val)
            for key, val in airline_delays.items()
            if key
            in {
                "Pakistan International Airlines",
                "Fly Jinnah",
                "AirSial",
                "Airblue",
                "SereneAir",
            }
        },
        "top_routes": [
            {"route": route, "movements": count, "airlines": dict(route_airline[route].most_common())}
            for route, count in by_route.most_common(40)
        ],
        "route_count": len(by_route),
    }
    OUT.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"wrote {OUT} ({summary['record_count']} records)")


if __name__ == "__main__":
    main()
