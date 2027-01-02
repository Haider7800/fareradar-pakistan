# FareRadar Pakistan

Domestic flight fare intelligence and a LangChain tool-calling agent for Pakistani scheduled airports.

**Author:** Hafiz Muhammad Haider Ali, AI Engineer and BS Artificial Intelligence student  
**Programme:** BS Artificial Intelligence, Superior University  
**Live app (Vercel):** https://fareradar-pakistan.vercel.app  
**Scope:** Pakistan domestic journeys only. Both origin and destination must be scheduled Pakistani airports.

FareRadar Pakistan compares real observed economy fares in PKR, shows advance-booking surge, ranks Best Value with an inspectable formula, and explains the recommendation from the returned records. It does not invent fares, and it does not claim a guaranteed cheapest ticket. The interface says **lowest returned fare**.

## Interface

Choose where you are flying from and to. The fare calendar shows the lowest recorded price for each date with saved data, and the results can be viewed as cards or as a full table.

![FareRadar home page](docs/ui-home.png)

![Flight results](docs/ui-results.png)

## Problem

Domestic travellers see different prices, durations, and stop patterns on the same corridor. Booking closer to departure often costs more, but the size of that increase is route-specific. This project puts the 20 December 2026 live snapshot, official CAA traffic, and a tool-calling agent into one dashboard that a viva panel can audit.

## What the app does

- Accepts only Pakistani scheduled airports (`KHI`, `LHE`, `ISB`, `PEW`, `UET`, `MUX`, `LYP`, `GIL`, `KDU`, …).
- Rejects international or unknown codes with an explicit error and **zero API credits spent**.
- Runs a LangChain tool pipeline:
  `validate_pk_route` → `check_api_budget` → `search_domestic_fares` → `compute_pareto_and_best_value` → `analyze_price_surge` → `explain_recommendation`
- Works out of the box in **Real-Snapshot / Local Agent Mode** with no API keys.
- Switches to **Live API Mode** when `SERPAPI_API_KEY` is set, with an atomic credit budget.
- Optionally uses Gemini or OpenAI through LangChain when `LLM_ENABLED=true` and a model key is set. If the model is unavailable, the same tools still run deterministically.
- Answers **"which year were fares highest and lowest?"** from official PBS air-fare data, with a chart.
- **Predicts a fare** with a machine-learning model trained on the fare dataset, and shows how accurate the model is.
- **Warns about fog and smog risk** on flight cards, from the Open-Meteo forecast.
- **Marks Eid and 2027 holidays** and the travel-rush days before Eid, with sources.
- **Understands Roman Urdu** questions, and answers in Roman Urdu, without an LLM.
- **Gives a fair price verdict** and a shareable 1080x1080 card, using the trained model.

## How the agent works

The agent is built with LangChain tools. Each question goes through tools, and every tool call is shown in the trace on the page.

1. **Route question** (for example "Best value flight from Karachi to Lahore 7 days out"):
   `validate_pk_route` → `check_api_budget` → `search_domestic_fares` → `compute_pareto_and_best_value` → `analyze_price_surge` → `explain_recommendation`
2. **Year question** (for example "Which year were fares highest and lowest?"):
   `fare_history_by_year` → `model_evaluation`
3. **Prediction question** (for example "Predict fare from Karachi to Lahore on Airblue 7 days out"):
   `validate_pk_route` → `predict_fare` → `model_evaluation`
4. **Model question** (for example "How accurate is the trained model?"):
   `model_evaluation` → `fare_history_by_year`

5. **Price alert question** (for example "tell me if KHI to LHE drops below 20000"):
   `price_alert_check`

6. **Fog question** (for example "Will fog affect my Lahore flight on Jan 3?"):
   `fog_risk`
7. **Holiday question** (for example "Is Eid coming, should I book now?"):
   `holiday_calendar`
8. **Roman Urdu question** (for example "Lahore se Karachi sab se sasta ticket"):
   the same tools as the matching English question. The answer is written in Roman Urdu.

If `LLM_ENABLED=true` and a Gemini or OpenAI key is set, a LangChain `create_agent` LLM chooses and calls the same tools. Without an LLM key, the agent picks the tools from the question with simple rules. Both ways use the same tools and the same data.

### How price-drop alerts work

- **Create an alert:** Open **My alerts**, choose a route, optionally choose one date or a date range, and enter a target price. The alert triggers when a fare is below that price.
- **Where alerts are saved:** Up to 10 alerts are saved in your browser's local storage. `POST /api/alerts/check` checks them against the snapshot, or against live fares when SerpApi is enabled.
- **Limitation:** Alerts are checked only when you open the site or click **Check now**, not while the site is closed. Optional browser notifications work only when you enable them and open the site. Until live data is enabled, the same 20 Dec 2026 snapshot prices are checked. Live results are reused for up to 30 minutes to save API credits.
- **Cheaper ways to travel:** If every saved flight is above your target, the alert and the agent show **Cheaper ways within your budget**. This lists saved bus and train fares for the same route and direction, cheapest first. If none fit, it shows the closest option and how much it is above your budget. Fares that are blank are never suggested. If you enable browser notifications, they also mention a bus or train that fits your budget.
- **Future upgrade:** Once a persistent database and an email service key are available, a server-side cron job could check alerts regularly and send emails, even when the site is closed.

![Price-drop alerts on FareRadar](docs/price-alerts.png)

## Fog and smog flight-risk warning

Flight cards show a **Low / Medium / High** fog and smog risk badge for the departure hour, using the free Open-Meteo forecast (visibility, fog weather codes 45 and 48, humidity) and the Open-Meteo air-quality forecast (PM2.5). The worse of the departure airport and the arrival airport is used.

This is a weather risk indicator, not a cancellation or delay prediction.

Thresholds, checked in this order:

- **High:** visibility below 1,000 m, or weather code 45 or 48 (fog), or PM2.5 of 150 µg/m³ or more.
- **Medium:** visibility below 3,000 m, or PM2.5 of 75 µg/m³ or more.
- **Low:** none of the above.

The weather forecast covers about 16 days. A later date shows **Forecast not available yet**. The PM2.5 forecast covers about 7 days; after that, the badge uses visibility and fog codes only. If Open-Meteo fails, the card says the weather data is unavailable. Responses are cached for 30 minutes.

When the risk is High, the card suggests a later flight the same day with a lower risk, and the cheapest saved train for that route with its fare, when those exist.

Ask the agent: "Will fog affect my Lahore flight on Jan 3?"

- `GET /api/weather/fog-risk?origin=LHE&destination=KHI&date=2027-01-03&dep_time=07:00`


## Eid and holiday calendar

The fare radar page shows a **2027 holiday calendar** under the search results. It marks:

- Start of Ramadan, expected 8 or 9 February 2027
- Eid al-Fitr, expected 10 or 11 March 2027
- Pakistan Day, 23 March 2027
- Labour Day, 1 May 2027
- Eid al-Adha, expected 17 or 18 May 2027
- Muharram / Ashura, expected 15 or 16 June 2027
- Independence Day, 14 August 2027
- Iqbal Day, 9 November 2027
- Quaid-e-Azam Day / Christmas, 25 December 2027

Islamic dates are marked **expected, subject to moon sighting**. The 2027 government holiday circular was not issued when these dates were collected on 1 January 2027. Fixed dates repeat every year.

The 5 days before each Eid are marked **Travel rush**, with the tip: "Book early: travel demand usually rises before Eid."

The PBS monthly series is the national average economy air fare per km, not a ticket price. Comparing the months that contained Eid with that year's average does **not** show a clear Eid surge: in the available Eid al-Fitr months the fare per km was lower than the yearly average in 2 of 3 months, and in the available Eid al-Adha months it was higher in 3 of 5 months. Several months are missing. This does not prove or disprove higher ticket prices before Eid.

Ask the agent: "Is Eid coming, should I book now?"

- GET /api/holidays

![Eid and holiday calendar](docs/eid-calendar.png)


## Ask in Roman Urdu

The agent understands Roman Urdu and mixed English questions without an LLM. Examples:

- Lahore se Karachi sab se sasta ticket
- kal Islamabad jana hai
- train ka kiraya Lahore se Pindi
- Lahore se Karachi 5000 se kam
- agle hafte Lahore se Karachi sasta ticket

City short forms: Pindi and Rawalpindi mean Rawalpindi, Isloo means Islamabad, Khi means Karachi, and Lhr or lhr means Lahore. The uppercase code LHR still means London Heathrow and is rejected as an international airport.

Time words: aaj (today), kal (tomorrow), parson (the day after tomorrow), agle hafte (7 days ahead), is jummay (this Friday).

Intent words: sasta or sab se sasta (cheapest), jaldi (fastest), train, bus, jahaz (flight), and "se kam" (under a price).

If you write in Roman Urdu, the answer is in Roman Urdu. Saved flight dates are limited, so if the day you asked for is not in the snapshot, the answer says which saved date was used. Use the **Roman Urdu mein poochein** chip to try an example.

![Roman Urdu agent answer](docs/roman-urdu.png)


## Fair price verdict

After a search, the lowest fare is compared with the trained model's **fair range**. You can also use **Check my fare**: choose the route, airline, date and price paid.

The fair range is the model's 10th to 90th percentile prediction (an 80% interval), from quantile gradient boosting models.

- **Good deal:** the price paid is below the fair range.
- **Inside the fair range:** the price paid is between the low and high ends of the range.
- **Overpriced:** the price paid is above the fair range.

The answer also says which percentile your price is at, for example: "Fair range PKR 23,000-47,749 (80% interval); your price is at about the 10th percentile". The verdict is a model estimate, not a live quote. On the forward-in-time test, only 22.1% of real later fares fell inside this 80% range, so treat the range as a rough guide (see Trained fare model).

The page draws a 1080x1080 PNG card with FareRadar branding, the route, the price paid, the fair price, the verdict and the site URL. You can download it, share the image where the browser supports file sharing, or share the verdict text and site link on WhatsApp.

- POST /api/fair-price with origin, destination, airline, departure_date and price_paid.

![Fair price verdict](docs/fair-price-card.png)

![Fair price share card](docs/fair-price-card-sample.png)

## Bus and train options

FareRadar now has a mode switch: **Flights / Bus / Train / Compare all**.

- **Bus** and **Train** search the same cities: Karachi, Lahore, Islamabad/Rawalpindi, Multan, Faisalabad, Peshawar and Quetta, where a saved service exists.
- Each option shows the operator, train name and number, fare for each class, departure and arrival time, travel time, main stops, terminal or station, baggage, refund rule and amenities.
- Anything the source did not confirm is left blank and the card says **Check on operator site**.
- Each card has a **Book** button to the operator's booking page and a **Source · collected date** link.
- Sort by **Cheapest** or **Fastest**.
- **Compare all** shows the cheapest saved flight, bus and train for one route, with price, time and a book button.
- The agent understands questions such as "cheapest way from Lahore to Karachi", "train from Lahore to Rawalpindi" and "bus from Lahore to Islamabad". It uses the `compare_travel_modes_tool`.

### Where the bus and train data comes from

The data is a dated snapshot in `data/ground_fares_snapshot.json`, collected on 2027-01-01. It is not live. Each row keeps its source URL and the date the source checked the booking system. The sources are Pakistan Era guides that say they copied the figures from the Pakistan Railways booking system or the operator's booking page. See `CREDITS.md`.

Coverage is limited on purpose:

- Trains: Pakistan Railways, with fares on most saved routes. Rawalpindi to Karachi, Rawalpindi–Peshawar, and the Quetta legs except Quetta to Peshawar have times but no confirmed fare.
- Buses: Faisal Movers and Niazi Express have published fares on some routes. Daewoo Express is listed only on the routes its source names (Lahore–Karachi, Lahore–Islamabad/Rawalpindi, Rawalpindi–Multan), with terminals and rules, but its fares are blank because Daewoo shows fares only in a live search.
- Bus departure times were not published in the sources, so they are blank.
- Skyways and Bilal Travels are not included.

### Bus and train API

- `GET /api/ground/search?mode=bus|train&origin=LHE&destination=KHI&sort=cheapest|fastest`
- `GET /api/ground/compare?origin=LHE&destination=KHI`
- `GET /api/ground/coverage`

## Buy the cheapest ticket

- **Find the lowest fare:** Search for a route, or ask the agent: `cheapest ticket Karachi to Lahore`. The **Lowest fare** card at the top of the results shows the cheapest ticket returned for that search.
- **Buy it:** Click **Buy ticket** on that card or on any fare in the table. The booking website opens in a new tab. There you choose the ticket, pay, and receive it from the airline or booking site. FareRadar never takes payments.
- **Other booking sites:** Each fare also links to Google Flights for the same route and date, and to the airline's official website when it is known (PIA, Airblue, SereneAir, Air Sial and Fly Jinnah). On an airline's website, enter your route and date.
- **Saved prices:** Snapshot fares are labelled with the date they were collected. The live price may differ. If the saved flight date has passed, the card also offers a link for an upcoming date. Choose the date you want on the booking site.
- **Live prices:** If a SerpApi result includes a booking token, clicking **Buy ticket** looks up the booking link through `GET /api/fares/booking`. This lookup uses one SerpApi credit, within the credit budget. If no direct booking link is available, the button opens Google Flights.

![Lowest fare and Buy ticket button](docs/buy-ticket.png)

## Live API mode

By default the app uses the saved 20 Dec 2026 fare snapshot, so no key is needed.

To use live Google Flights fares:

1. Get a key from https://serpapi.com.
2. Copy `.env.example` to `.env` and set `SERPAPI_API_KEY=your_key`.
3. Restart the backend. The header shows **Live API**. Tick **Search live fares**, choose a departure date, and search. Live searches call SerpApi within the credit budget.

The yearly chart and the trained model do not need any key.

## Fare history by year (which year was high, which was low)

There is no public dataset of Pakistani ticket prices for every year. The closest official series is from the **Pakistan Bureau of Statistics (PBS)**, Monthly Bulletin of Statistics, table 7.10: **"Air Fare Economy Class Per Kilometer (National Average)"**, in **PKR per person per km**. This is a fare level per kilometre, **not** the ticket price of one route.

Yearly average of the months that are available:

| Calendar year | Months found | Average air fare (PKR/km) |
|---|---:|---:|
| 2019 | 4 (Aug–Nov) | 23.96 |
| 2021 | 8 | **19.12 (lowest)** |
| 2022 | 9 | 26.51 |
| 2023 | 8 | 28.95 |
| 2024 | 7 | **29.50 (highest)** |

- **Highest year:** 2024, 29.50 PKR/km.
- **Lowest year:** 2021, 19.12 PKR/km.
- Highest months: May, June and July 2024, 33.33 PKR/km. Lowest month: August 2021, 13.84 PKR/km.
- By fiscal year (July–June), the highest is 2023-24 (29.10) and the lowest is 2021-22 (21.50), counting only fiscal years with at least 4 months.
- 2020, 2025 and 2026 are not included because those bulletins were not publicly downloadable. No missing month was filled in.

Files: `data/pk_airfare_per_km_pbs_monthly.csv`, `data/pk_airfare_per_km_pbs_yearly.csv`. Rebuild script: `scripts/build_airfare_history.py`.

![Fare history tab](docs/ui-history.png)

## Trained fare model

- **Data:** `data/pk_domestic_fares_live_2026_12_20.csv` (258 real economy fares collected 20 Dec 2026) plus the automated snapshot `data/snapshots/2027-01-02/` (258 fares collected 2 Jan 2027). 23 itineraries that connect outside Pakistan (for example via Dubai, Abu Dhabi or Bangkok, all on LHE-ISB and ISB-LHE) are left out, which leaves **493 fares**.
- **Target:** fare in PKR.
- **Features:** route, airline, days to departure, stops, duration, departure hour.
- **Split:** forward-in-time by collection date. Train on the 20 Dec 2026 collection (258 fares), test on the later 2 Jan 2027 collection (235 fares). Median fare in the test set: PKR 25,806.
- **Choice:** random forest had the lowest average error in 5-fold cross-validation on the training data. On the forward test, gradient boosting was slightly better (MAE PKR 11,349 vs PKR 11,803).

Forward-in-time test results (235 fares collected later than the training fares):

| Model | MAE (PKR) | RMSE (PKR) | R² | MAPE |
|---|---:|---:|---:|---:|
| Baseline: overall median | 12,447 | 14,801 | -0.331 | 50.1% |
| Baseline: median per route | 12,157 | 15,149 | -0.394 | 52.8% |
| Baseline: route + booking-window median | 11,730 | 17,310 | -0.820 | 52.0% |
| Ridge regression | 12,188 | 14,418 | -0.263 | 46.0% |
| **Random forest (selected)** | **11,803** | **15,909** | **-0.537** | **39.0%** |
| Gradient boosting | 11,349 | 14,612 | -0.297 | 38.4% |

The booking-window buckets for the baseline are 0-3, 4-7, 8-14, 15-30 and 31+ days. 17 of the 235 test rows had no matching route and bucket in training and fell back to the route median.

Error by route on the forward test:

| Route | Test fares | Median fare (PKR) | Model MAE (PKR) | Route median MAE | Route + window median MAE |
|---|---:|---:|---:|---:|---:|
| ISB-KHI | 55 | 28,335 | 9,214 | 10,026 | 8,313 |
| ISB-LHE | 17 | 52,477 | 18,640 | 24,038 | 24,038 |
| KHI-ISB | 58 | 23,690 | 9,759 | 8,769 | 9,234 |
| KHI-LHE | 44 | 24,269 | 10,762 | 8,708 | 8,321 |
| LHE-ISB | 18 | 46,577 | 19,944 | 26,925 | 31,077 |
| LHE-KHI | 43 | 26,525 | 12,822 | 12,100 | 9,992 |

**Honest reading:**

- The model beats the baselines overall, but only by a small margin (MAE PKR 11,803 vs PKR 11,730 for the route + booking-window median).
- On KHI-LHE, KHI-ISB and LHE-KHI, the simple route + window median is more accurate than the model.
- R² is negative, so on later fares the model is worse than always predicting the test-set mean.
- **Prediction interval:** the 80% fair range (10th to 90th percentile) covered only **22.1%** of the test fares. 76.6% were below the range and 1.3% above it. The median range width is PKR 14,998. Fares collected on 2 Jan 2027 were lower than the earlier fares the range learned from, so the range is a rough guide, not a guarantee.
- **Old numbers:** version 1 reported MAE PKR 4,775 from a random 80/20 split. A random split puts fares from the same collection and booking window in both train and test, so it looks much better than predicting later fares. On the same random-split method with the new data, gradient boosting gets MAE PKR 7,025 and the interval covers 81.8%. Those numbers are kept only for comparison.
- **Route-grouped check:** with GroupKFold by route (test routes unseen in training), gradient boosting MAE is PKR 10,829 and random forest MAE is PKR 11,641, vs PKR 12,684 for the overall-median baseline.
- With only two collection dates, this is a first forward-in-time check. More automated snapshots will make it stronger.

The model is saved as `models/fare_model.json.gz` (gzip-compressed JSON), and the app predicts with plain Python, so scikit-learn is not needed to run the app.

Train again:

```bash
pip install scikit-learn pandas
python scripts/train_fare_model.py
```

![Forward-in-time model evaluation](docs/v2-model-eval.png)

## Verdict panel and freshness

- Results start with a verdict panel: **Cheapest**, **Fastest**, **Best value**, and **Book now or wait?**. Charts are under "See why: charts and details below".
- "Book now or wait?" compares the median saved fare more than 7 days before departure (14 and 28 days) with the median inside 7 days (7 and 3 days) for the same route. If either side has fewer than 3 fares it says "Not enough data". A difference under 10% is "No clear signal". It describes saved data, not a forecast.
- Every fare has a source, fetched_at, a TTL (6 hours) and a status (fresh, stale or snapshot). Cards show "Last verified YYYY-MM-DD · N days old". Saved data always shows a banner asking you to check the live price before paying.
- The app uses the newest saved collection for each route.

![Verdict panel](docs/v2-verdict.png)

![Verdict panel on mobile](docs/v2-verdict-mobile.png)

![Fair range](docs/v2-fair-range.png)

## Agent evaluation

The agent explains; deterministic code searches and ranks. Every price in an answer must come from tool output. If there is no saved data, the agent says "I don't have saved data for that."

`backend/tests/evals/agent_eval_set.json` has 36 questions in English and Roman Urdu. Run:

```bash
python scripts/run_agent_evals.py
```

Latest local run (2 Jan 2027, LLM off): **36/36 passed (100%)**. Tool-call accuracy 36/36, grounded answers 36/36, Roman Urdu detected 11/11, no-data refusal 7/7, refused 2/2. Latency p50 about 18 ms, p95 about 73-90 ms (it varies between runs). Each agent response includes latency with total and per-step milliseconds. LLM token cost is only logged when the LLM is on.

## Clickout tracking

Book clicks send an anonymous event to `POST /api/clickout` (route, operator, price, mode, target domain, placement, timestamp). No IP address, cookie or user agent is stored. There is no free persistent storage, so events are written as JSON lines to the Vercel function logs. To read them: Vercel dashboard, project fareradar-pakistan, Logs, then search for clickout.

## Automated fare snapshots

`scripts/collect_snapshot.py` collects SerpApi Google Flights fares for KHI-LHE, KHI-ISB and LHE-ISB, both directions, at 28, 14, 7 and 3 days out: **24 searches per collection**. Files go to `data/snapshots/YYYY-MM-DD/` and are never overwritten. Without `SERPAPI_API_KEY` the script exits cleanly.

Budget on the SerpApi Free Plan (250 searches/month): collecting every 3 days is about 10 collections x 24 = 240 searches, leaving about 10 for live searches on the site. The workflow `docs/workflows/snapshots.yml` runs daily but skips unless the last collection is at least 3 days old. It is in docs/workflows/ because the token used to push could not create files in .github/workflows/. To enable it, copy it to .github/workflows/snapshots.yml and add the `SERPAPI_API_KEY` repository secret.

## Live fares, quota and fallback

- Live fares are used only when `SERPAPI_API_KEY` is set and the user ticks "Search live fares". Without the key the app uses saved snapshots.
- Live results are cached for 6 hours per route and date, so repeated searches do not spend credits. The cache is in function memory, so it is best effort on serverless.
- The app limits its own live searches to 10 per month and 10 per hour by default. The counter is in SQLite, which resets on Vercel, so it is only a partial guard.
- If live search fails (quota, key, timeout, provider error), the app shows the last verified saved fares with their age and a note in English and Roman Urdu, never a blank screen. Price alerts do the same.

## New API endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/fares/history?period=calendar` | PBS air fare per km by year, highest and lowest years, monthly data (`period=fiscal` also works) |
| GET | `/api/model/metrics` | Held-out metrics, baselines, feature importance, held-out predictions |
| POST | `/api/model/predict` | Predict a fare: `{"origin":"KHI","destination":"LHE","airline":"Airblue","days_to_departure":7,"stops":0}` |

## Verified snapshot findings

Source: `data/pk_domestic_fares_live_2026_12_20.csv` (258 rows, collected 2026-12-20 04:30 PKT).

Surge below uses the **lowest observed fare** in each window. The formula is labelled in the UI because different windows produce different percentages.

| Corridor | Lowest fare 28d | Lowest fare 7d | Lowest fare 3d | 28→7 | 28→3 |
|---|---:|---:|---:|---:|---:|
| LHE→KHI | 23,400 | 38,441 | 32,900 | **+64.3%** | +40.6% |
| KHI→ISB | 23,000 | 36,220 | 32,900 | **+57.5%** | +43.0% |
| KHI→MUX | 20,600 | 24,050 | 31,861 | +16.7% | **+54.7%** |
| KHI→LHE | 23,400 | 31,250 | 34,100 | +33.5% | **+45.7%** |
| KHI→PEW | 23,219 | 29,357 | 32,537 | +26.4% | +40.1% |
| ISB→GIL | 20,553 | 20,553 | no 3-day row | 0.0% | n/a |

Best-booking takeaway is computed per corridor from the window with the lowest observed fare. On KHI→LHE that window is 28 days out (lowest fare PKR 23,400 on 2027-01-17).

CAA FY2023-24 domestic passengers: Fly Jinnah 1,865,998; PIA 1,651,284; Air Sial 813,630; Air Blue 764,208; Serene Air 584,710.

## Architecture

```text
Browser (React + Vite + Recharts)
        │  /api/*
        ▼
FastAPI
  ├─ airport validator (PK scheduled IATA only)
  ├─ budget ledger (SQLite or Postgres)
  ├─ snapshot provider  OR  SerpApi Google Flights
  ├─ Pareto + Best Value + value-of-time
  ├─ surge analyser (28/14/7/3 day windows)
  └─ LangChain tools + optional create_agent LLM loop
        │
        ▼
data/*.csv  +  movements summary JSON
```

Best Value, from the original FareRadar specification:

```text
P = (price - min_price) / (max_price - min_price)
D = (duration - min_duration) / (max_duration - min_duration)
S = (stops - min_stops) / (max_stops - min_stops)
cost_score = 0.60·P + 0.25·D + 0.15·S
```

Weights are normalised to 1.0 when the sliders move. Lower score wins. A zero denominator contributes 0.

Value of time:

```text
effective_cost = fare + extra_hours_vs_fastest × user_hourly_rate_pkr
```

## Quick start

```bash
# backend
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# frontend, second terminal
cd frontend
npm install
npm run dev
```

Open http://127.0.0.1:5173. The Vite server proxies `/api` to port 8000.

Single-process production run:

```bash
cd frontend && npm install && npm run build
cd ../backend && uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Then open http://127.0.0.1:8000.

Docker:

```bash
docker compose up --build
```

Copy `.env.example` to `.env` only if you want live keys. Snapshot mode needs no keys.

## Tests

```bash
cd backend
pytest -q
```

The suite also covers freshness labels, the verdict panel, clickout, snapshot files, the time split and fair ranges. It covers the yearly fare history, the trained model against the baselines, fare prediction, domestic-only validation, unknown airports, Best Value math from the specification worked example, Pareto dominance, real KHI→LHE and LHE→KHI surge percentages, parser examples, and the six-step agent trace.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health/live` | Process health, no provider call |
| GET | `/api/health/ready` | Database and dataset inventory |
| GET | `/api/meta` | Mode, examples, inventory |
| GET | `/api/airports` | 23 Pakistani scheduled airports |
| GET | `/api/corridors` | Snapshot corridors and surge KPIs |
| GET | `/api/surge?route=KHI-LHE` | Advance-booking curve |
| GET | `/api/analytics/caa` | CAA airline, airport, and movement series |
| POST | `/api/searches` | Validated domestic search |
| POST | `/api/agent/query` | Natural-language agent query with tool trace |
| POST | `/api/rank` | Re-rank an already returned set; no provider call |
| POST | `/api/alerts/check` | Check saved price alerts against snapshot or live fares |
| GET | `/api/budget` | Credit ledger |
| GET | `/api/fares/history` | Air fare per km by year (PBS) |
| GET | `/api/model/metrics` | Trained model results |
| POST | `/api/model/predict` | Fare prediction from the trained model |

Interactive docs: `/docs`.

## Example prompts

- Best value flight from Karachi to Lahore 7 days out
- Cheapest nonstop flight from Lahore to Karachi under 30,000 PKR
- Why are flights from Karachi to Multan spiking this week?
- Compare Islamabad to Skardu vs Gilgit
- Which year were fares highest and lowest?
- Predict fare from Karachi to Lahore on Airblue 7 days out
- How accurate is the trained model?

## Live demo notes

The app is deployed on Vercel at https://fareradar-pakistan.vercel.app (see vercel.json and api/index.py). It runs in snapshot mode unless SERPAPI_API_KEY is set, and the LangChain agent uses its deterministic tool pipeline unless LLM_ENABLED=true plus GEMINI_API_KEY or OPENAI_API_KEY are set. On Vercel the SQLite usage log lives in /tmp, so it resets between function instances.

Default mode is the labelled snapshot. Every fare card shows PKR, stops, duration, airline, departure date, booking window, source label, and retrieval timestamp. Corridors without a snapshot row return an empty set and a coverage warning. CAA movement counts may still appear.

## Credits and license

See [CREDITS.md](CREDITS.md) for dataset provenance and licenses. Application code is MIT licensed; see [LICENSE](LICENSE). OpenFlights route data remains under ODbL.

## v3: trust fixes and easier search (January 2027)

Phase 1 and Phase 2 changes from the external audits.

**Trust and bugs**
- One search state: the results heading always shows the route and the exact date you picked. Changing the route, date or travellers, or swapping cities, marks the old results as "Your search changed" until you search again.
- If there are no saved fares for that route and date, the page names the exact route and date, lists the nearest dates that do have saved fares, and offers a fare alert button. FareRadar does not swap in another date silently.
- Every fare shows its state (Live, Cached, Saved or Old/Stale), its source, and when it was collected in Pakistan time with its age. Alerts use the same freshness line.
- Booking buttons say "Search on Google Flights" for a general Google Flights search. "Book this flight" is only used for an exact seller link. A note next to the button says it opens an external site for that route, date and number of adults, and that the price there may differ.
- The old fair-price verdict is now an "Experimental estimate". It shows measured coverage and typical error. On routes where the model did not beat the simple route and booking-window median in testing, the median is shown instead, or "Not enough evidence" if there are no saved fares.
- The agent shows one answer, including the total for all travellers (for example 2 travellers: PKR 46,000), and running it keeps the results visible.
- Agent steps, the Pareto chart, fare history, model details and CAA tables moved to [/how-it-works](https://fareradar-pakistan.vercel.app/how-it-works). API credit and budget counts are not shown and are removed from public API responses.
- Security headers (CSP, nosniff, Referrer-Policy, frame-ancestors, Permissions-Policy), CORS limited to this site and local development, JSON 404/405 for unknown API paths or methods, a 32 KB limit on POST bodies, and per-IP rate limits on search, agent, alert and clickout requests. Rate limits are kept in memory, so on serverless hosting they apply per running instance.

**Easier for ordinary people**
- On phones the header is compact (under 56 px) with a bottom navigation bar, so the search form is visible on a 360x740 screen.
- A calendar date picker with chips for Tomorrow, This weekend and Eid week (Eid al-Fitr 2027 is expected on 10 March, subject to moon sighting).
- Airport pickers can be searched by city or code. Routes with no saved fares are greyed out and marked "No saved fares".
- Three badges only: Cheapest, Fastest and Best overall, each with a short reason. Sorting options: Cheapest, Fastest, Best overall, Earliest.
- Cards show the total for all travellers as the main price, with the per-person price below, plus times, duration, stops, and flight number, baggage and refund/change as "Not confirmed, check with seller" when the data does not include them.
- A Hand carry / 20 kg suitcase toggle. The suitcase view is an estimate: the bag fee is "Not confirmed, check with seller", and the airline's official baggage allowance is shown with a link.
- Bus and train tabs start with the route you searched. The table view is hidden on phones.
- A microphone button for voice search where the browser supports the Web Speech API. It feeds the same agent, including Roman Urdu.
- Link previews for WhatsApp and social apps (OpenGraph tags and a preview image), and a "Before you fly" checklist with official sources.

**Tests**
- Backend: `cd backend && pytest -q`
- Browser flows: start the backend on port 8000 and the frontend on port 5173, then `python e2e_v3.py` (or pass the live URL).
