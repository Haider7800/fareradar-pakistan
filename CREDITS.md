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

## Air fare history by year — `data/pk_airfare_per_km_pbs_monthly.csv`, `data/pk_airfare_per_km_pbs_yearly.csv`

- Source: Pakistan Bureau of Statistics (PBS), Monthly Bulletin of Statistics, table 7.10 "Intercity Consumer Prices".
- Item: "Air Fare Economy Class Per Kilometer (National Average)", PKR per person per km.
- What it measures: the official national-average economy air fare per kilometre. It is not the ticket price of one route.
- Coverage: 36 months whose bulletin PDF was publicly downloadable (Aug–Nov 2019, and selected months from May 2021 to Jul 2024). Missing months are left out, not estimated.
- August 2022: the city tables print 27.91 in most urban cells and 29.02 in the rest. The bulletin's own average table prints 29.02, which is used.
- March and April 2024: the city tables and the urban average print 20.78, while the rural average table prints 32.48. The city-table value 20.78 is used.
- June 2021: the city tables print 16.56, while the average table prints 19.79. The city-table value 16.56 is used.
- 2019 bulletins: Open Data Pakistan mirror of the PBS Monthly Bulletin of Statistics, https://opendata.com.pk/dataset/monthly-bulletin-of-statistics-september-2019
- 2021–2024 bulletins: PBS, https://www.pbs.gov.pk/publications/ (files under https://www.pbs.gov.pk/wp-content/uploads/2020/07/)
- License: official government statistics. No separate open-data license is stated on the bulletin files. Cite PBS.
- Built with `scripts/build_airfare_history.py`.

## Trained fare model — `models/fare_model.json.gz`, `models/fare_model_metrics.json`

- Trained on `data/pk_domestic_fares_live_2026_12_20.csv` (258 real fares) plus `data/snapshots/2027-01-02/` (SerpApi Google Flights snapshot collected 2 Jan 2027) with `scripts/train_fare_model.py`. 23 connections outside Pakistan are left out; 493 fares are used.
- Random forest regressor, forward-in-time split by collection date (train 258, test 235). Test MAE PKR 11,803, RMSE PKR 15,909, R² -0.537, MAPE 39.0%.
- Baselines on the same test fares: overall median MAE PKR 12,447, route median MAE PKR 12,157, route + booking-window median MAE PKR 11,730.
- The 80% prediction interval covered 22.1% of test fares. The earlier random-split result (gradient boosting MAE PKR 4,775) was optimistic.


## Bus and train snapshot — `data/ground_fares_snapshot.json`

Collected by FareRadar on 2027-01-01 (PKT). Every row stores its `source_url`, the date the source says it checked the operator or booking system (`source_observed`), and `collected_on`.

The train and bus figures were read from Pakistan Era (pakera.pk) guides. Those guides say they copied the numbers from the official Pakistan Railways booking system (pakrailways.gov.pk) or from the operator's own booking page, and they print the date they checked. FareRadar did not read pakrailways.gov.pk directly, because that site did not load from this environment. Pakistan Era does not state an open-data license, so these pages are cited as the source and the underlying operator is named on each row.

| What | Source page | Source checked |
|---|---|---|
| Karachi–Lahore trains | https://pakera.pk/karachi-to-lahore-train-timings-fare-every-train/ | 4 Nov 2026, travel 7 Nov 2026 |
| Karachi–Rawalpindi trains | https://pakera.pk/karachi-to-rawalpindi-train-timings-fare-every-train/ | 2 Nov 2026, travel 5 Nov 2026 |
| Karachi–Multan trains | https://pakera.pk/karachi-to-multan-train-timings-fare-every-train/ | 4 Nov 2026, travel 7 Nov 2026 |
| Lahore–Multan trains | https://pakera.pk/lahore-to-multan-train-timings-fare-every-train/ | 4 Nov 2026, travel 7 Nov 2026 |
| Lahore–Peshawar trains | https://pakera.pk/lahore-to-peshawar-train-timings-fare-every-train/ | 4 Nov 2026, travel 7 Nov 2026 |
| Lahore–Rawalpindi trains | https://pakera.pk/lahore-to-rawalpindi-train-timings-fare-every-train/ | 2 Nov 2026, travel 5 Nov 2026 |
| Faisalabad trains | https://pakera.pk/faisalabad-train-timings-fare-karachi-rawalpindi/ | 15 Nov 2026, travel 18 Nov 2026 |
| Rawalpindi–Multan trains | https://pakera.pk/rawalpindi-to-multan-train-timings-fare-every-train/ | 15 Nov 2026, travel 18 Nov 2026 |
| Rawalpindi–Peshawar trains (times only) | https://pakera.pk/rawalpindi-to-peshawar-train-timings-khyber-mail-awam-jaffar/ | 2 Nov 2026, travel 5 Nov 2026 |
| Tezgam stops | https://pakera.pk/tezgam-timings-fare-stops-karachi-rawalpindi/ | 2 Nov 2026 |
| Jaffar Express, Quetta | https://pakera.pk/jaffar-express-timings-fare-stops-quetta-peshawar/ | 2 Nov 2026, travel 5 Nov 2026 |
| Pakistan Railways luggage | https://pakera.pk/pakistan-railways-luggage-allowance/ | 3 Oct 2026 |
| Pakistan Railways e-ticket refunds | https://pakera.pk/cancel-pakistan-railways-e-ticket-refund-deductions/ | as stated on the page |
| Faisal Movers fares, terminals, rules | https://pakera.pk/faisal-movers-booking-terminals/ | 29 Dec 2026, travel 5 Jan 2027 |
| Niazi Express fares and rules | https://pakera.pk/niazi-express-booking-terminals/ | 29–30 Sep 2026 |
| Daewoo Express rules | https://pakera.pk/daewoo-express-booking-online-fare/ | 17 Sep 2026 |
| Daewoo Express terminals | https://pakera.pk/daewoo-express-terminals-list/ | as stated on the page |
| Daewoo air-conditioned buses | https://www.daewoo.com.pk/ | read 2027-01-01 |

Booking links go to the operators: Pakistan Railways e-ticketing https://www.pakrailways.gov.pk/ (Rabta app), Faisal Movers https://faisalmovers.com/booking/, Daewoo Express https://daewoo.com.pk/, Niazi Express https://niaziexpress.com.pk/.

Not used: third-party directory pages such as daewooexpress.pk that publish Daewoo fares. Pakistan Era notes that those pages are not Daewoo's own site, and Daewoo shows fares only in a live search. Daewoo fares are therefore left blank. Skyways and Bilal Travels are not included because no published fare was confirmed.


## Fog and smog forecast — Open-Meteo

- Weather forecast: https://api.open-meteo.com/v1/forecast (hourly visibility, weather code, relative humidity).
- Air quality forecast: https://air-quality-api.open-meteo.com/v1/air-quality (hourly PM2.5).
- Source: Open-Meteo, https://open-meteo.com/
- License: CC BY 4.0, https://creativecommons.org/licenses/by/4.0/. Attribution: Open-Meteo.com.
- FareRadar uses these forecasts only as a weather risk indicator.


## Holiday dates

- Pakistan Era, Public Holidays in Pakistan 2027: Expected Full List — https://pakera.pk/public-holidays-2027-pakistan-expected-list/
- Pakistan Era, Ramadan 2027 in Pakistan — https://pakera.pk/ramadan-2027-dates-deadlines-pakistan/
- Public Holiday Calendar, Pakistan 2027 — https://www.publicholidaycalendar.com/public-holidays-in-pakistan-for-2027/
- Historical Eid dates used for the PBS comparison: Pakistan Calendar, Eid ul Fitr https://pakistancalendar.com/holidays/eid-ul-fitr and Eid ul Adha https://pakistancalendar.com/holidays/eid-ul-adha
- The 2027 government holiday circular was not issued on 1 January 2027. Islamic dates are expected and subject to moon sighting.
- The PBS fare-per-km series used in the comparison is credited above under air fare history.

## Airline baggage, check-in and travel rules (v3)

Checked on 2 January 2027. These are general allowances from each airline's own page. The allowance on a ticket depends on its fare rules, and bag fees are not published as one fixed price, so FareRadar shows the bag fee as "Not confirmed, check with seller" and labels any bag total as an estimate.

- Airblue travel info (hand carry 7 kg; checked bag: Value not allowed, Flexi 1 bag 20 kg, Xtra 1 bag 30 kg; domestic check-in opens 2.5 hours before departure and counters close 45 minutes before): https://www.airblue.com/flightinfo/ticketterms/
- AirSial baggage (hand carry 7 kg, 1 piece; checked allowance listed as 20 kg, 1 piece): https://www.airsial.com/baggage
- AirSial Conditions of Carriage, 1 September 2026 (power banks: only 2 of 100 watts or less, in the cabin, not in checked bags), section 9.8.7: https://www.airsial.com/general_documents/AirSial_Conditions_of_Carriage.01092026.pdf
- PIA baggage guide (Economy hand carry 7 kg; checked allowance governed by the fare rules on the ticket): https://www.piac.com.pk/facilities/baggage-guide
- Fly Jinnah checked baggage (domestic flights: 23 kg, 30 kg or 46 kg options): https://www.flyjinnah.com/en/help/faqs/frequently-asked-questions/baggage/checked-baggage
- Fly Jinnah check-in procedures (domestic counters open 2 hours before and close 45 minutes before departure; identification document required for all passengers on domestic routes): https://www.flyjinnah.com/en/Help/FAQs/Frequently-asked-questions/At-the-Airport/Check-in-procedures
- Fly Jinnah manage booking: https://www.flyjinnah.com/en/manage
