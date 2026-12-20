# FareRadar Pakistan

Domestic flight fare intelligence and a LangChain tool-calling agent for Pakistani scheduled airports.

**Student:** Hafiz Muhammad Haider Ali  
**Programme:** BS Artificial Intelligence, Superior University  
**Live app (Vercel):** https://fareradar-pakistan.vercel.app  
**Scope:** Pakistan domestic journeys only. Both origin and destination must be scheduled Pakistani airports.

FareRadar Pakistan compares real observed economy fares in PKR, shows advance-booking surge, ranks Best Value with an inspectable formula, and explains the recommendation from the returned records. It does not invent fares, and it does not claim a guaranteed cheapest ticket. The interface says **lowest returned fare**.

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

The suite covers domestic-only validation, unknown airports, Best Value math from the specification worked example, Pareto dominance, real KHI→LHE and LHE→KHI surge percentages, parser examples, and the six-step agent trace.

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
| GET | `/api/budget` | Credit ledger |

Interactive docs: `/docs`.

## Example prompts

- Best value flight from Karachi to Lahore 7 days out
- Cheapest nonstop flight from Lahore to Karachi under 30,000 PKR
- Why are flights from Karachi to Multan spiking this week?
- Compare Islamabad to Skardu vs Gilgit

## Live demo notes

The app is deployed on Vercel at https://fareradar-pakistan.vercel.app (see vercel.json and api/index.py). It runs in snapshot mode unless SERPAPI_API_KEY is set, and the LangChain agent uses its deterministic tool pipeline unless LLM_ENABLED=true plus GEMINI_API_KEY or OPENAI_API_KEY are set. On Vercel the SQLite usage log lives in /tmp, so it resets between function instances.

Default mode is the labelled snapshot. Every fare card shows PKR, stops, duration, airline, departure date, booking window, source label, and retrieval timestamp. Corridors without a snapshot row return an empty set and a coverage warning. CAA movement counts may still appear.

## Credits and license

See [CREDITS.md](CREDITS.md) for dataset provenance and licenses. Application code is MIT licensed; see [LICENSE](LICENSE). OpenFlights route data remains under ODbL.
