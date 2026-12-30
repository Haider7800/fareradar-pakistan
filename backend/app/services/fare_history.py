from __future__ import annotations

import csv
from functools import lru_cache

from app.core.config import DATA_DIR

MONTHLY = DATA_DIR / "pk_airfare_per_km_pbs_monthly.csv"
YEARLY = DATA_DIR / "pk_airfare_per_km_pbs_yearly.csv"

SOURCE = {
    "publisher": "Pakistan Bureau of Statistics (PBS)",
    "publication": "Monthly Bulletin of Statistics, table 7.10 Intercity Consumer Prices",
    "item": "Air Fare Economy Class Per Kilometer (National Average)",
    "unit": "PKR per person per km",
    "measure": (
        "Official national-average economy air fare per kilometre. It is a per-km fare level, "
        "not the ticket price of one route, and it can include domestic and international pricing "
        "as collected by PBS. It is the closest official yearly air-fare series found."
    ),
    "license": "Official statistics published by PBS. No separate open-data license is stated on the bulletin files; cite PBS.",
}


@lru_cache
def monthly_rows() -> list[dict]:
    with open(MONTHLY, newline="") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        r["year"] = int(r["year"])
        r["airfare_pkr_per_km"] = float(r["airfare_pkr_per_km"])
        r["city_cells"] = int(r["city_cells"])
    return rows


@lru_cache
def yearly_rows() -> list[dict]:
    with open(YEARLY, newline="") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        r["months_observed"] = int(r["months_observed"])
        for k in ("mean_airfare_pkr_per_km", "min_airfare_pkr_per_km", "max_airfare_pkr_per_km"):
            r[k] = float(r[k])
    return rows


def fare_history(period_type: str = "calendar") -> dict:
    period_type = period_type if period_type in {"calendar", "fiscal"} else "calendar"
    years = [r for r in yearly_rows() if r["period_type"] == period_type]
    # Rank only periods with at least 4 observed months, so a single month does not decide the answer.
    eligible = [r for r in years if r["months_observed"] >= 4]
    highest = max(eligible, key=lambda r: r["mean_airfare_pkr_per_km"])
    lowest = min(eligible, key=lambda r: r["mean_airfare_pkr_per_km"])
    months = monthly_rows()
    hi_month = max(months, key=lambda r: r["airfare_pkr_per_km"])
    lo_month = min(months, key=lambda r: r["airfare_pkr_per_km"])
    label = "calendar year" if period_type == "calendar" else "fiscal year (July-June)"
    finding = (
        f"By {label}, the average PBS economy air fare per km was highest in {highest['period']} "
        f"({highest['mean_airfare_pkr_per_km']:.2f} PKR/km, {highest['months_observed']} observed months) and lowest in "
        f"{lowest['period']} ({lowest['mean_airfare_pkr_per_km']:.2f} PKR/km, {lowest['months_observed']} observed months)."
    )
    return {
        "period_type": period_type,
        "unit": SOURCE["unit"],
        "years": years,
        "monthly": months,
        "highest_year": highest,
        "lowest_year": lowest,
        "highest_month": hi_month,
        "lowest_month": lo_month,
        "ranking_rule": "Highest and lowest are chosen among periods with at least 4 observed months.",
        "coverage_note": (
            "Only months whose PBS bulletin is publicly downloadable are included: "
            "Aug-Nov 2019 and selected months of 2021-2024. 2020, 2025 and 2026 are not covered, "
            "and no missing month was filled in."
        ),
        "finding": finding,
        "source": SOURCE,
    }
