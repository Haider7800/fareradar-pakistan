#!/usr/bin/env python3
"""Build the PBS air-fare history files used by FareRadar Pakistan.

Source: Pakistan Bureau of Statistics (PBS), Monthly Bulletin of Statistics,
table 7.10 "Intercity Consumer Prices", item
"Air Fare Economy Class Per Kilometer (National Average)" (PKR per person per km).

The raw bulletin PDFs (about 230 MB) are not committed. To rebuild:
  1. Download each PDF listed in BULLETINS into one folder.
  2. Convert each with:  pdftotext -layout <file>.pdf <name>.txt
  3. Run:  python scripts/build_airfare_history.py --txt-dir <folder>

Outputs:
  data/pk_airfare_per_km_pbs_monthly.csv   one row per observed month
  data/pk_airfare_per_km_pbs_yearly.csv    calendar-year and fiscal-year averages
"""
from __future__ import annotations

import argparse
import collections
import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PBS = "https://www.pbs.gov.pk/wp-content/uploads/2020/07/"
ODP = "https://opendata.com.pk/dataset/f6a8de5b-31e5-4b95-9542-42c56b19d31c/resource/"

# local name -> (bulletin issue, download URL)
BULLETINS = {
    "MBS_Sep_2019_opendata": ("September 2019", ODP + "7c31f8b2-b2e9-4038-990e-61e400a930a5/download/monthly_bulletin_of_statistics_september_2019.pdf"),
    "MBS_Oct_2019_opendata": ("October 2019", ODP + "44c504c7-4977-41b7-aa9a-bb469e923fa5/download/monthly_bulletin_of_statistics_october_2019.pdf"),
    "MBS_Nov_2019_opendata": ("November 2019", ODP + "5c335da0-e13c-4f09-acc3-e52c71be2f6f/download/monthly_mulletin_of_statistics_november_2019.pdf"),
    "MBS_Dec_opendata": ("December 2019", ODP + "fcc75c83-0e25-4b07-b715-185bb406c9a4/download/monthly-bulletin-of-statistics-december-20.pdf"),
    "Monthly_Bulletin_of_Statistics_June_2021": ("June 2021", PBS + "Monthly_Bulletin_of_Statistics_June_2021.pdf"),
    "Monthly_Bulletin_of_Statistics_July_2021": ("July 2021", PBS + "Monthly_Bulletin_of_Statistics_July_2021.pdf"),
    "Montly_Bulletin_of_Statistics_August_2021": ("August 2021", PBS + "Montly_Bulletin_of_Statistics_August_2021.pdf"),
    "Monthly_Bulletin_of_Statistics_September_2021": ("September 2021", PBS + "Monthly_Bulletin_of_Statistics_September_2021.pdf"),
    "Monthly_Bulletin_of_Statisitcs_October_2021": ("October 2021", PBS + "Monthly_Bulletin_of_Statisitcs_October_2021.pdf"),
    "Monthly_Bulletin_of_Statistics_November_2021": ("November 2021", PBS + "Monthly_Bulletin_of_Statistics_November_2021.pdf"),
    "Monthly-Bulletin-of-Statistics-December-2021": ("December 2021", PBS + "Monthly-Bulletin-of-Statistics-December-2021.pdf"),
    "Monthly_Bulletin_of_Statistics-_January_2022": ("January 2022", PBS + "Monthly_Bulletin_of_Statistics-_January_2022.pdf"),
    "Monthly_Bulletin_of_Statistics_20_Feb_2022": ("February 2022", PBS + "Monthly_Bulletin_of_Statistics_20_Feb_2022.pdf"),
    "Monthly_Bulletin_of_Statistics_March_2022": ("March 2022", PBS + "MBS_March_2022.pdf"),
    "MBS_March_2022": ("March 2022", PBS + "MBS_March_2022.pdf"),
    "MBS_Apr_2022": ("April 2022", PBS + "MBS_Apr_2022.pdf"),
    "MBS_May_2022": ("May 2022", PBS + "MBS_May_2022.pdf"),
    "Monthly_Bulletin_of_Statistics_Aug_2022": ("August 2022", PBS + "Monthly_Bulletin_of_Statistics_Aug_2022.pdf"),
    "MBS_September_2022": ("September 2022", PBS + "MBS_September_2022.pdf"),
    "MBS_October_2022": ("October 2022", PBS + "MBS_October_2022.pdf"),
    "MBS_November_2022": ("November 2022", PBS + "MBS_November_2022.pdf"),
    "MBS_Dec_2022": ("December 2022", PBS + "MBS_Dec_2022.pdf"),
    "MBS_Feb_2023": ("February 2023", PBS + "MBS_Feb_2023.pdf"),
    "MBS_Apr_2023": ("April 2023", PBS + "MBS_Apr_2023.pdf"),
    "MBS_May_2023": ("May 2023", PBS + "MBS_May_2023.pdf"),
    "MBS_Jul_2023": ("July 2023", PBS + "MBS_Jul_2023.pdf"),
    "MBS_Aug_2023": ("August 2023", PBS + "MBS_Aug_2023.pdf"),
    "MBS_Oct_2023": ("October 2023", PBS + "MBS_Oct_2023.pdf"),
    "MBS_Nov_2023": ("November 2023", PBS + "MBS_Nov_2023.pdf"),
    "MBS_Dec_2023": ("December 2023", PBS + "MBS_Dec_2023.pdf"),
    "MBS_Jan_2024": ("January 2024", PBS + "MBS_Jan_2024.pdf"),
    "MBS_Feb_2024": ("February 2024", PBS + "MBS_Feb_2024.pdf"),
    "MBS_Mar_2024": ("March 2024", PBS + "MBS_Mar_2024.pdf"),
    "MBS_Apr_2024": ("April 2024", PBS + "MBS_Apr_2024.pdf"),
    "MBS_May_2024": ("May 2024", PBS + "MBS_May_2024.pdf"),
    "MBS_Jun_2024": ("June 2024", PBS + "MBS_Jun_2024.pdf"),
    "MBS_Jul_2024": ("July 2024", PBS + "MBS_Jul_2024.pdf"),
    "MBS_Aug_2024": ("August 2024", PBS + "MBS_Aug_2024.pdf"),
    "MBS_Sep_2024": ("September 2024", PBS + "MBS_Sep_2024.pdf"),
}

MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
MONTH_RE = re.compile(
    r"(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec)\.?,?\s+(20\d\d)"
)


def parse_bulletin(path: Path) -> list[dict]:
    """Return city-level table observations of the air-fare item."""
    lines = path.read_text(errors="ignore").split("\n")
    out = []
    month = None
    section = None
    summary = False
    in_table = False
    for i, line in enumerate(lines):
        if "7.10" in line and re.search(r"(?i)consumer price", line):
            ctx = " ".join(lines[i : i + 3])
            in_table = True
            section = "rural" if re.search(r"(?i)rural", ctx) else "urban"
            summary = bool(re.search(r"(?i)intercity \((urban|rural)\) consumer price", ctx))
            m = MONTH_RE.search(ctx)
            if m:
                month = (int(m.group(2)), MONTHS[m.group(1).lower()[:3]])
        if in_table and re.search(r"(?i)air ?fare", line):
            text = line
            if not re.search(r"\d+\.\d+", line.split("Kilometer")[-1]):
                text = line + " " + lines[i + 1]
            tail = text.split("Person")[-1] if "Person" in text else text.split("Kilometer")[-1]
            values = [float(v) for v in re.findall(r"\d+\.\d+", tail)]
            if values and month:
                out.append({"month": month, "section": section, "values": values[:1] if summary else values, "summary": summary})
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--txt-dir", required=True)
    parser.add_argument("--out-dir", default=str(ROOT / "data"))
    args = parser.parse_args()
    txt_dir = Path(args.txt_dir)
    out_dir = Path(args.out_dir)

    by_month: dict[tuple[int, int], dict] = {}
    for name, (issue, url) in BULLETINS.items():
        path = txt_dir / f"{name}.txt"
        if not path.exists():
            continue
        for obs in parse_bulletin(path):
            slot = by_month.setdefault(obs["month"], {"values": [], "summary": [], "sources": set(), "notes": set()})
            if obs["summary"]:
                slot["summary"].extend(obs["values"])
                slot["sources"].add((issue, url))
                continue
            slot["values"].extend(obs["values"])
            slot["sources"].add((issue, url))

    monthly = []
    for (year, mon), slot in sorted(by_month.items()):
        counts = collections.Counter(slot["values"])
        value, n = counts.most_common(1)[0]
        note = ""
        summary_vals = sorted(set(slot["summary"]))
        if len(counts) > 1 and len(summary_vals) == 1:
            printed = ", ".join(f"{v} ({c} cells)" for v, c in counts.most_common())
            note = (
                f"City tables disagree ({printed}). The bulletin's own average table prints "
                f"{summary_vals[0]:.2f}, which is used here."
            )
            value = summary_vals[0]
        elif len(counts) > 1:
            others = ", ".join(f"{v} ({c} cells)" for v, c in counts.most_common()[1:])
            note = f"City tables mostly show {value}; other printed value(s): {others}."
        issue, url = sorted(slot["sources"])[0]
        monthly.append(
            {
                "month": f"{year}-{mon:02d}",
                "year": year,
                "airfare_pkr_per_km": f"{value:.2f}",
                "city_cells": sum(counts.values()),
                "bulletin_issue": issue,
                "source_url": url,
                "note": note,
            }
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / "pk_airfare_per_km_pbs_monthly.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(monthly[0].keys()))
        w.writeheader()
        w.writerows(monthly)

    yearly = []
    groups: dict[tuple[str, str], list[dict]] = collections.defaultdict(list)
    for row in monthly:
        y, m = int(row["month"][:4]), int(row["month"][5:])
        groups[("calendar", str(y))].append(row)
        fy_start = y if m >= 7 else y - 1
        groups[("fiscal", f"{fy_start}-{str(fy_start + 1)[2:]}")].append(row)
    for (kind, label), rows in sorted(groups.items()):
        vals = [float(r["airfare_pkr_per_km"]) for r in rows]
        lo = min(rows, key=lambda r: float(r["airfare_pkr_per_km"]))
        hi = max(rows, key=lambda r: float(r["airfare_pkr_per_km"]))
        yearly.append(
            {
                "period_type": kind,
                "period": label,
                "months_observed": len(rows),
                "months_list": " ".join(r["month"] for r in rows),
                "mean_airfare_pkr_per_km": f"{sum(vals) / len(vals):.2f}",
                "min_month": lo["month"],
                "min_airfare_pkr_per_km": lo["airfare_pkr_per_km"],
                "max_month": hi["month"],
                "max_airfare_pkr_per_km": hi["airfare_pkr_per_km"],
            }
        )
    with open(out_dir / "pk_airfare_per_km_pbs_yearly.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(yearly[0].keys()))
        w.writeheader()
        w.writerows(yearly)

    for row in monthly:
        print(row["month"], row["airfare_pkr_per_km"], row["note"])
    for row in yearly:
        print(row["period_type"], row["period"], row["months_observed"], row["mean_airfare_pkr_per_km"])


if __name__ == "__main__":
    main()
