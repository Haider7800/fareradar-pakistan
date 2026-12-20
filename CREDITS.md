# Credits and dataset provenance

FareRadar Pakistan displays only observed values from the files below. Derived files filter, rename, or summarise; they do not invent fares.

## Airports — `data/pk_airports.csv`

- Source: OurAirports, https://ourairports.com/data/ and https://davidmegginson.github.io/ourairports-data/airports.csv
- License: Public Domain
- Filter used by the source extract: `iso_country == PK`, scheduled service, not closed, 3-letter IATA
- 23 airports: BHV, CJL, DBA, DEA, GIL, GWD, HDD, ISB, KDD, KDU, KHI, LHE, LYP, MFG, MUX, PEW, PZH, RYK, SKT, SKZ, TUK, UET, WNS
- Note: Faisalabad is **LYP**, not FSD

## Live domestic fares — `data/pk_domestic_fares_live_2026_12_20.csv`

- 258 real economy one-way observations in PKR
- Collected 2026-12-20 04:30 PKT
- Corridors: KHI↔LHE, KHI↔ISB, LHE→ISB, KHI→PEW, KHI→UET, KHI→MUX, ISB→KDU, ISB→GIL
- Booking windows: 3, 7, 14, 28 days before departure (departure dates 2026-12-23, 2026-12-27, 2027-01-03, 2027-01-17)
- Airlines: PIA, Airblue, Air Sial, Fly Jinnah
- Source label on every row: `Live airline and booking partner fare search snapshot (2026-12-20 PKT)`
- ISB→GIL has no 3-day window in this snapshot
- Connecting itineraries are retained and labelled with stops and layover text; they are not treated as nonstop products

## CAA airline traffic — `data/pk_domestic_airline_traffic_caa_2006_2024.csv`

- Source: Pakistan Civil Aviation Authority, via Open Data Pakistan (Gallup Pakistan), Pakistan Aviation Statistics
- License: Creative Commons Attribution
- FY2006-07 to FY2023-24 domestic traffic by airline
- FY2023-24 domestic passenger totals used in the dashboard: Fly Jinnah 1,865,998; PIA 1,651,284; Air Sial 813,630; Air Blue 764,208; Serene Air 584,710

## CAA airport traffic — `data/pk_airport_traffic_caa_2006_2024.csv`

- Same CAA / Open Data Pakistan source and CC BY license
- Airport names are stripped of trailing spaces
- The empty duplicate Islamabad FY2023-24 row (all zeros) is dropped; the populated Islamabad row is kept

## CAA flight movements — `data/pk_domestic_flight_movements_caa_2024_2025.csv`

- Source: Pakistan CAA flight monitor, domestic subset, via Open Data Pakistan
- License: Creative Commons Attribution
- 26,556 records, 2024-03-31 to 2025-06-29
- Sheets: KHI, ISB, LHE, PEW, MUX
- Lightweight summary for the API: `data/pk_domestic_flight_movements_summary.json` (rebuild with `python scripts/build_movements_summary.py`)
- No fare fields exist in this file

## OpenFlights routes — `data/pk_domestic_routes_openflights.csv`

- Source: OpenFlights, https://github.com/jpatokal/openflights
- License: Open Database License (ODbL)
- Historical PK-to-PK connectivity, about 2014
- Airline code `I6` is unreliable in this extract and is not used as a current carrier label

## Earlier dataset report

`data/DATASET_REPORT.md` documents an earlier July 2026 fare snapshot and the CAA / OpenFlights extracts. The application fare engine uses the later **20 Dec 2026** live snapshot, not the July file.

## Map outline

Pakistan outline coordinates are a simplified public boundary polygon used only for display. Airport markers use OurAirports latitude and longitude.
