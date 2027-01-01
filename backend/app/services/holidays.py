from __future__ import annotations

import csv
import json
from datetime import date, timedelta
from functools import lru_cache

from app.core.config import DATA_DIR
from app.services.booking import today_pk

FITR_MONTHS = {"2021": "2021-05", "2023": "2023-04", "2024": "2024-04"}
ADHA_MONTHS = {"2019": "2019-08", "2021": "2021-07", "2022": "2022-07", "2023": "2023-06", "2024": "2024-06"}
EID_SOURCE = "https://pakistancalendar.com/holidays/eid-ul-fitr"


@lru_cache
def load_holidays() -> dict:
    return json.loads((DATA_DIR / "pk_holidays_2027.json").read_text())


def _monthly() -> list[dict]:
    with (DATA_DIR / "pk_airfare_per_km_pbs_monthly.csv").open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def pbs_eid_comparison() -> dict:
    rows = _monthly()
    by_year: dict[str, list[float]] = {}
    by_month = {}
    for row in rows:
        by_year.setdefault(row["year"], []).append(float(row["airfare_pkr_per_km"]))
        by_month[row["month"]] = float(row["airfare_pkr_per_km"])

    def compare(mapping: dict[str, str], label: str) -> dict:
        items = []
        for year, month in mapping.items():
            if month not in by_month or year not in by_year:
                continue
            avg = sum(by_year[year]) / len(by_year[year])
            value = by_month[month]
            items.append({
                "month": month,
                "fare_per_km": value,
                "year_average": round(avg, 2),
                "difference_pct": round((value - avg) / avg * 100, 1),
            })
        higher = sum(1 for i in items if i["difference_pct"] > 2)
        lower = sum(1 for i in items if i["difference_pct"] < -2)
        return {"label": label, "months": items, "higher_than_year_average": higher, "lower_than_year_average": lower}

    fitr = compare(FITR_MONTHS, "Eid al-Fitr month")
    adha = compare(ADHA_MONTHS, "Eid al-Adha month")
    return {
        "measure": "PBS monthly average economy air fare per km, PKR per person per km. This is not a ticket price.",
        "eid_al_fitr": fitr,
        "eid_al_adha": adha,
        "conclusion": (
            "The PBS monthly series does not show a clear Eid surge. "
            f"In the Eid al-Fitr months available, the fare per km was lower than that year's average in {fitr['lower_than_year_average']} of {len(fitr['months'])} months. "
            f"In the Eid al-Adha months available, it was higher than that year's average in {adha['higher_than_year_average']} of {len(adha['months'])} months. "
            "Several months are missing, and the series is a national average per km, so this does not prove or disprove higher ticket prices before Eid."
        ),
        "eid_dates_source": "https://pakistancalendar.com/holidays/eid-ul-fitr and https://pakistancalendar.com/holidays/eid-ul-adha",
    }


def holiday_calendar(today: date | None = None) -> dict:
    today = today or today_pk()
    data = load_holidays()
    items = []
    for h in data["holidays"]:
        day = date.fromisoformat(h["date"])
        rush_start = day - timedelta(days=h.get("rush_days_before") or 0)
        items.append({
            **h,
            "days_away": (day - today).days,
            "travel_rush_from": rush_start.isoformat() if h.get("rush_days_before") else None,
            "travel_rush_to": (day - timedelta(days=1)).isoformat() if h.get("rush_days_before") else None,
        })
    upcoming = [h for h in items if h["days_away"] >= 0]
    next_eid = next((h for h in upcoming if h["id"] in {"eid_fitr", "eid_adha"}), None)
    return {
        "year": data["year"],
        "today": today.isoformat(),
        "note": data["note"],
        "sources": data["sources"],
        "holidays": items,
        "next_holiday": upcoming[0] if upcoming else None,
        "next_eid": next_eid,
        "pbs_comparison": pbs_eid_comparison(),
    }
