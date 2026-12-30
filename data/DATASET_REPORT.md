# FareRadar Pakistan: dataset report

Prepared 20 Dec 2026 (PKT). Every file here was downloaded from the source named below. No fare, route or schedule values were generated or filled in. Derived files only filter rows, rename or add label columns (for example airline name from the flight-number prefix, or quality flags). Original downloads are kept unchanged in `raw/`.

## Bottom line

- **Airports:** complete. OurAirports gives 23 scheduled Pakistani airports with IATA codes and coordinates.
- **Routes, schedules and airlines:** good real coverage. CAA flight-movement records (Mar 2024 to Jun 2025, 26,556 domestic records), a 2026 route list, OpenFlights (historical) and CAA yearly traffic statistics.
- **Fares:** only partly covered. The only real, named Pakistan domestic fare data found is **one snapshot collected on 11 Jul 2026** (GitHub `sastishoppingstore/pakistan-flights-data`, no license stated). It has 147 domestic rows. 62 of them are non-stop offers that are not marked as estimates, covering **10 directed routes** on the trunk network (KHI, LHE, ISB, MUX, PEW, SKT). 12 more rows are small-airport fares that the uploader labels "estimated".
- **Gap:** there is no real fare history over time (prices by search date or departure date across weeks or months) with named routes and airlines. There are also no observed fares for SereneAir, and none for most secondary routes. So the Pareto, route-map, value-of-time and airline-comparison views can run on real snapshot data for the trunk routes. Price-history, nearby-date, deal-gauge-over-time and forecasting views cannot be powered by real data yet. They need fares collected over time, for example through the SerpApi/Google Flights fare watcher in the spec.

## Files

| File | Size | What it is |
|---|---|---|
| `FARERADAR_SPEC.txt` | 68,301 B | Copy of the FareRadar spec (the original international version) |
| `pk_airports.csv` | 3,646 B | OurAirports, Pakistan scheduled airports with IATA codes |
| `pk_domestic_fares_snapshot_2026-07.csv` | 33,185 B | All 147 PK-to-PK fare rows from the Jul 2026 snapshot, with flags |
| `pk_domestic_fares_nonstop_core.csv` | 12,539 B | 62 non-stop rows that are not marked as estimates (safest subset) |
| `pk_domestic_flight_movements_caa_2024_2025.csv` | 2,790,780 B | CAA flight monitor, domestic records only |
| `pk_domestic_routes_kaggle_ibrahimkhan.csv` | 18,361 B | Domestic rows of the Kaggle Pakistan Flight Routes dataset |
| `pk_domestic_routes_openflights.csv` | 12,223 B | OpenFlights PK-to-PK routes (historical, about 2014) |
| `pk_domestic_airline_traffic_caa_2006_2024.csv` | 10,139 B | CAA domestic traffic by airline, FY2006-07 to FY2023-24 |
| `pk_airport_traffic_caa_2006_2024.csv` | 40,104 B | CAA traffic by airport, FY2006-07 to FY2023-24 |
| `raw/` | ~28 MB | Unmodified original downloads (listed at the end) |

## 1. Airports: `pk_airports.csv`

- **Source:** OurAirports, https://davidmegginson.github.io/ourairports-data/airports.csv (downloaded 20 Dec 2026)
- **License:** Public Domain (ourairports.com/data: "All data is released to the Public Domain"). Credit is appreciated but not required.
- **Filter:** `iso_country == 'PK'`, `scheduled_service == 'yes'`, not closed, and a 3-letter `iata_code`.
- **Rows:** 23. Columns: ident, type, name, latitude_deg, longitude_deg, elevation_ft, municipality, icao_code, iata_code, scheduled_service, wikipedia_link. No missing values.
- **Airports:** BHV, CJL, DBA, DEA, GIL, GWD, HDD, ISB, KDD, KDU, KHI, LHE, LYP, MFG, MUX, PEW, PZH, RYK, SKT, SKZ, TUK, UET, WNS.
- **Note:** Faisalabad's IATA code is **LYP**, not FSD (FSD is Sioux Falls, USA). GWD is the New Gwadar International Airport. ISB's listed municipality is "Attock".

## 2. Fares: Jul 2026 snapshot

- **Source:** GitHub `sastishoppingstore/pakistan-flights-data` (owner: GitHub user "sastishoppingstore"). Files: https://github.com/sastishoppingstore/pakistan-flights-data/blob/main/all_flight_data.csv and `all_flight_data.json`.
- **Collected:** the repo was created and pushed on 11 Jul 2026 (18:23 and 18:26 PKT). Its report is titled "Generated: 2026-07-11". Every dated domestic offer departs on **2026-07-18**.
- **Stated sources:** "Google Flights (SerpAPI), Sastaticket.pk, AirArabia.com, SalamAir.com, Bookme.pk, Trip.com, legacy data".
- **License:** none stated, so reuse rights are unclear. Ask the author or treat it as a demo snapshot with attribution.
- **Full file:** 1,183 rows covering 140 routes, mostly international and Gulf. **Domestic PK-to-PK rows: 147.**
- **Currency:** PKR.
- **Columns in the derived CSV:** source_row_index, origin, origin_name, destination, destination_name, route, price, currency, trip_type (one_way / round_trip / multi_city), airline, flight_numbers, duration_min, stops, departure_time, arrival_time, insight_lowest_price, insight_typical_low, insight_typical_high, insight_price_level (Google Flights price insights), source, collection_snapshot, is_nonstop_domestic_carrier_offer, quality_flags.
- **Source labels:** 124 rows have no source label. They carry Google Flights `price_insights` and flight numbers, so they are labelled `google_flights_serpapi_inferred`. 11 rows are labelled `legacy` (undated). 12 rows are labelled `web_research_manual`.
- **Trip types:** 54 one_way, 36 round_trip, 57 multi_city. Prices are not comparable across trip types, so always filter or group by `trip_type`.

### Breakdown of the 147 domestic rows

| Subset | Rows | Directed routes | Price PKR (min / median / max) |
|---|---|---|---|
| All domestic | 147 | 26 | 8,500 / 58,991 / 1,764,562 |
| Non-stop (stops = 0) | 74 | 20 | 8,500 / 28,219.5 / 67,759 |
| **Non-stop and not marked estimated (core)** | **62** | **10** | **10,299 / 29,850 / 67,759** |
| Non-stop, manual web research ("estimated") | 12 | 11 | 8,500 to 36,065 |
| Connecting (stops >= 1), often via Gulf hubs on foreign carriers | 73 | n/a | up to 1,764,562 |

- **Core routes (rows):** KHI-ISB (23), KHI-LHE (19), LHE-ISB (5), KHI-MUX (4), KHI-PEW (4), KHI-SKT (3), ISB-KHI (1), ISB-LHE (1), LHE-KHI (1), MUX-KHI (1).
- **Core airlines:** Pakistan International Airlines, Airblue, Air Sial, Fly Jinnah. **SereneAir is not present.**
- **Estimated small-airport rows:** KHI-LYP (Fly Jinnah 17,228; PIA 22,300), LYP-KHI (18,759), ISB-KDU (AirSial 36,065; PIA 9,500), KHI-SKZ 8,500, ISB-GIL 10,500, KHI-GWD 12,000, KHI-TUK 11,000, KHI-RYK 9,500, KHI-BHV 9,000, KHI-DEA 10,000. The uploader's note says: "These are estimated current prices as of July 2026." Most are round numbers, so show them as indicative only.
- **Data quality notes:**
  - 73 connecting itineraries between Pakistani cities route through foreign hubs (Etihad, Emirates, flydubai, Qatar and others). They are real offers but are not domestic-carrier products, and they distort price ranges. Exclude them from fare comparisons.
  - LHE-KHI one-way is 58,730 PKR (Fly Jinnah), against 24,170 for KHI-LHE. That is plausible for a peak date but worth flagging.
  - origin_name and destination_name are missing on the 57 multi_city rows. Flight numbers are missing on 80 rows and departure times on 23. Price insights are missing on 86.
  - There are no exact duplicate rows, but some offers repeat across trip types.
  - It is a single snapshot for one departure date, so it cannot show price trends.

## 3. Flight movements and schedules: `pk_domestic_flight_movements_caa_2024_2025.csv`

- **Source:** Open Data Pakistan (Gallup Pakistan), "Pakistan Flight Monitor", https://opendata.com.pk/dataset/pakistan-flight-monitor, file `flight-monitoring-data.xlsx`. Collected from the Pakistan Civil Aviation Authority (CAA) website.
- **License:** Creative Commons Attribution (as stated on the dataset page).
- **Full file:** 83,350 records in 5 sheets (Lahore, Peshawar, Islamabad, Multan, Karachi), 31 Mar 2024 to 29 Jun 2025 (449 distinct dates).
- **Domestic subset:** 26,556 records where the other city is a Pakistani city.
- **Columns:** airport_city, sheet_iata, other_city_raw, city_norm, other_city_iata, date, scheduled_time, actual_departure_time, flight_number, airline_code, airline_name, status_raw, status_norm. There is no fare column.
- **Airlines (from the flight-number prefix):** PIA (PK) 8,753; Fly Jinnah (9P) 7,075; AirSial (PF) 4,014; Airblue (PA) 3,719; SereneAir (ER) 2,820; about 175 other, charter or foreign codes.
- **Status:** 19,674 departed, 6,863 cancelled, 19 expected. Cancellation share is high, especially on KHI-ISB and KHI-LHE (about 35 to 39%). Check how CAA records "Cancelled" before presenting this as a reliability metric.
- **Delay:** for departed flights, the median actual minus scheduled departure is 17 min (p90 = 115 min).
- **Caveats:** the `City` field does not say whether it is the destination or the origin, but the sheet has a "Departure Time" column, so records are most likely departures from the sheet airport. 44 records have the same city as the sheet airport. Sui, Islamkot and a few other small places were not mapped to IATA codes.

## 4. Route list: `pk_domestic_routes_kaggle_ibrahimkhan.csv`

- **Source:** Kaggle `callmeibrahimkhan/pakistan-flight-routes-dataset-csv` by Callmeibrahimkhan, last updated 18 Sep 2026. Downloaded without login through Kaggle's public download endpoint. https://www.kaggle.com/datasets/callmeibrahimkhan/pakistan-flight-routes-dataset-csv
- **License:** Apache 2.0 (as stated on Kaggle).
- **Rows:** 107 domestic of 597 total. No fares.
- **Columns:** serial no, airline, airline IATA code, flight no, flight type, route, departure and arrival country, city, airport and IATA code, flight duration, plus a parsed `duration_min` (60 to 140).
- **Airlines:** PIA 32, Fly Jinnah 30, South Air 21, Airblue 12, AirSial 12. SereneAir is not listed in the domestic rows.
- **Airports:** 15 (BHV, GIL, GWD, ISB, KDU, KHI, LHE, LYP, MUX, PEW, RYK, SKT, SKZ, TUK, UET), forming 44 directed routes.
- **Notes:** 9 flight numbers are reused across legs, which looks like multi-stop numbering. "South Air" (SQB) is as recorded in the source. Durations are written as text with inconsistent spelling.

## 5. OpenFlights: `pk_domestic_routes_openflights.csv`

- **Source:** https://github.com/jpatokal/openflights/tree/master/data (`routes.dat`, `airlines.dat`, `airports.dat`).
- **License:** Open Database License (ODbL), with the Database Contents License. Attribution is required, and derived public works must use a free license.
- **Rows:** 116 PK-to-PK route records, 80 directed airport pairs, 22 airports.
- **Airlines:** PK (PIA) 80; NL (Shaheen Air, defunct) 16; "I6" 20. I6 is resolved to "MexicanaLink" in airlines.dat, which is clearly a code clash, so treat that airline label as unreliable.
- **Note:** the route data dates from around 2014 and lacks Airblue, AirSial, SereneAir and Fly Jinnah. Use it only as historical connectivity.

## 6. CAA yearly traffic statistics

- **Source:** Open Data Pakistan (Gallup Pakistan), "Pakistan Aviation Statistics", https://opendata.com.pk/dataset/pakistan-aviation-statistics, file `traffic-flow.zip` (Airline Traffic Flow.xlsx, Airport Traffic Flow.xlsx). The same airline table is mirrored on Kaggle (abbas829, CC BY-SA 4.0) and Hugging Face.
- **License:** Creative Commons Attribution.
- `pk_domestic_airline_traffic_caa_2006_2024.csv`: 67 domestic rows, FY2006-07 to FY2023-24. Airlines: Air Blue, PIA, Fly Jinnah, Air Indus, Aero Asia, Shaheen Air, Serene Air, Air Sial. Columns cover departures, arrivals, passengers, cargo and mail. 17 missing cells.
- `pk_airport_traffic_caa_2006_2024.csv`: 605 rows by airport and year, with domestic and international aircraft, passenger, cargo and mail counts. Some airport names are duplicated with trailing spaces (for example "SKARDU" and "SKARDU "), and Islamabad appears twice in 2023-24.
- **FY2023-24 domestic passengers by airline:** Fly Jinnah 1,865,998; PIA 1,651,284; Air Sial 813,630; Air Blue 764,208; Serene Air 584,710.
- These files are useful for airline market-share and airport-size views. They contain no fares.

## 7. Checked but not usable as real named fare data

- **SastaTicket.pk fare-prediction competition data** (GitHub `ArslanKAS/Sastaticket-Flight-Competition`, `MuhammadMooazam/Flight-Price-Prediction-Project` (MIT), `abdul-raheem-shahzad/Sasta-Ticket`; Kaggle `ahsannawazch/airline-fare-prediction`, `syedmuhammadmooazam/flight-price-prediction-project-data`). It has real-looking PKR prices (about 4,990 to 33,720) and purchase and departure timestamps from 2021. However, origin, destination and airline are anonymized (x/y, alpha/beta/gamma/omega), and the competition brief says: **"This synthetic dataset contains records which act as search data."** It is kept in `raw/` for reference only and must not be presented as real route-level fares.
- **Kaggle `muhammadfegu/flight-ticket`** (MIT) and **`muhammadbinimran/flight-price-prediction`**: these are Indian domestic flights (SpiceJet, IndiGo, Delhi, Mumbai and so on), not Pakistan.
- **GitHub `MuhammadMudassirRaza12345/Airline_tickets_data_scrape`**: scraper code only, no data.
- **Zenodo:** the API returned HTTP 403 to this machine, and web search found no Pakistan fare dataset there.
- **Hugging Face:** no Pakistan fare dataset. Only OurAirports mirrors and the CAA statistics mirror.

## Raw downloads (`raw/`)

ourairports_airports.csv; openflights_routes.dat, openflights_airlines.dat, openflights_airports.dat; opendata_pk_flight_monitoring_data.xlsx; opendata_pk_airline_traffic_flow.xlsx; opendata_pk_airport_traffic_flow.xlsx; kaggle_Pakistan_Flight_Routes_Dataset.csv; kaggle_Pakistan_Flight_Routes_airlines.csv; github_sastishoppingstore_all_flight_data.csv, .json, web_researched_prices.json, consolidated_report_2026-07-11.txt; github_sastaticket_competition_anonymized_synthetic_train.csv; sastaticket_competition_README_says_synthetic.md.


## 8. Air fare history by year (added 30 Dec 2026)

- **Source:** Pakistan Bureau of Statistics, Monthly Bulletin of Statistics, table 7.10 "Intercity Consumer Prices", item "Air Fare Economy Class Per Kilometer (National Average)".
- **Unit:** PKR per person per km. It is a per-km fare level, not a ticket price for one route.
- **Why this source:** no public dataset of Pakistani domestic ticket prices by year was found. Kaggle and GitHub Pakistan fare files are single snapshots, synthetic, or have no license. PBS publishes this air-fare item every month, so it is the closest official yearly series.
- **License:** official government statistics; no separate open license is stated on the files. Cite PBS.
- **Monthly file:** `pk_airfare_per_km_pbs_monthly.csv`, 36 months.
- **Yearly file:** `pk_airfare_per_km_pbs_yearly.csv`, calendar and fiscal years. Each yearly value is the average of the observed months in that year.

| Calendar year | Months | Average PKR/km |
|---|---:|---:|
| 2019 | 4 | 23.96 |
| 2021 | 8 | 19.12 |
| 2022 | 9 | 26.51 |
| 2023 | 8 | 28.95 |
| 2024 | 7 | 29.50 |

Highest calendar year: 2024 (29.50). Lowest calendar year: 2021 (19.12).

Source notes kept in the monthly file: August 2022 uses 29.02 from the bulletin average table because city cells disagree (27.91 and 29.02). March–April 2024 use 20.78 from the city tables; the rural average table prints 32.48. June 2021 uses 16.56 from the city tables; the average table prints 19.79.
