import { useEffect, useMemo, useState } from "react";
import { askAgent, fetchAirports, fetchCaa, fetchCorridors, fetchMeta, fetchSurge, rerank, searchFares } from "./api";
import AirlineSpread from "./charts/AirlineSpread";
import CaaAnalytics from "./charts/CaaAnalytics";
import DealRadar from "./charts/DealRadar";
import FareHistoryPanel from "./charts/FareHistoryPanel";
import PakistanMap from "./charts/PakistanMap";
import ParetoChart from "./charts/ParetoChart";
import SurgeChart from "./charts/SurgeChart";
import { pkr } from "./format";
import { BuyTicket, LowestFareCard, FareCard, PlaneIcon, cheapestOffer, initialBookingWindow, pakistanDate } from "./Booking";
import { FareCalendar, HistoryPreview, SNAPSHOT_DATES, shortDate } from "./HomeSections";
import PriceAlerts, { AgentAlertAnswer, SAVE_AGENT_ALERT } from "./PriceAlerts";
import GroundTravel, { ModeSwitch } from "./GroundTravel";
import HolidayCalendar from "./HolidayCalendar";
import FairPrice from "./FairPrice";
import VerdictPanel, { StaleBanner } from "./VerdictPanel";
import type { TravelMode } from "./GroundTravel";
import type { AlertResult } from "./PriceAlerts";
import type { Airport, CorridorKpi, Meta, Offer, SearchResponse, SurgeCurve } from "./types";


export default function App() {
  const [tab, setTab] = useState<"radar" | "caa" | "history" | "alerts">(() => window.location.hash === "#alerts" ? "alerts" : "radar");
  const [alertCount, setAlertCount] = useState(0);
  const [travelMode, setTravelMode] = useState<TravelMode>(() => {
    const hash = window.location.hash.replace("#", "");
    return hash === "bus" || hash === "train" || hash === "compare" ? hash : "flights";
  });
  const [meta, setMeta] = useState<Meta | null>(null);
  const [airports, setAirports] = useState<Airport[]>([]);
  const [corridors, setCorridors] = useState<CorridorKpi[]>([]);
  const [caa, setCaa] = useState<any>(null);
  const [origin, setOrigin] = useState("KHI");
  const [destination, setDestination] = useState("LHE");
  const [windowDays, setWindowDays] = useState(initialBookingWindow);
  const [savedWindows, setSavedWindows] = useState(SNAPSHOT_DATES);
  const [useLive, setUseLive] = useState(false);
  const [liveDate, setLiveDate] = useState(() => pakistanDate(7));
  const [query, setQuery] = useState("cheapest ticket Karachi to Lahore");
  const [weights, setWeights] = useState({ price: 0.6, duration: 0.25, stops: 0.15 });
  const [hourlyRate, setHourlyRate] = useState(1500);
  const [result, setResult] = useState<SearchResponse | null>(null);
  const [curve, setCurve] = useState<SurgeCurve | null>(null);
  const [ranked, setRanked] = useState<Offer[]>([]);
  const [pick, setPick] = useState<Offer | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [askedAgent, setAskedAgent] = useState(false);

  const selectedRoute = `${origin}-${destination}`;
  const offers = result?.search?.offers ?? [];

  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/fares/snapshot?route=" + encodeURIComponent(origin + "-" + destination), { signal: controller.signal })
      .then((r) => (r.ok ? r.json() : null))
      .then((body) => {
        if (body?.windows?.length) setSavedWindows(body.windows);
      })
      .catch(() => undefined);
    return () => controller.abort();
  }, [origin, destination]);

  useEffect(() => {
    Promise.all([fetchMeta(), fetchAirports(), fetchCorridors(), fetchCaa()])
      .then(([metaBody, airportBody, corridorBody, caaBody]) => {
        setMeta(metaBody);
        setAirports(airportBody);
        setCorridors(corridorBody.lowest_fares);
        setCaa(caaBody);
      })
      .catch((err) => setError(err.message));
  }, []);

  useEffect(() => {
    runSearch(origin, destination, windowDays);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!offers.length) return;
    rerank({
      offers,
      price_weight: weights.price,
      duration_weight: weights.duration,
      stops_weight: weights.stops,
      hourly_rate_pkr: hourlyRate,
    })
      .then((body) => {
        setWeights(body.weights);
        setRanked(body.ranked);
        setPick(body.pick);
      })
      .catch((err) => setError(err.message));
  }, [weights.price, weights.duration, weights.stops, hourlyRate, offers]);

  async function runSearch(nextOrigin = origin, nextDestination = destination, nextWindow = windowDays, snapshotOnly = false) {
    if (nextOrigin === nextDestination) {
      setError("Origin and destination are the same. Please choose two different cities. / Rawangi aur manzil ek hi hain. Do mukhtalif shehar chunein.");
      return;
    }
    setAskedAgent(false);
    setShowAll(false);
    setLoading(true);
    setError(null);
    try {
      const live = !snapshotOnly && useLive && meta?.mode === "live";
      const body = await searchFares({
        prefer_live: live,
        ...(live && liveDate ? { departure_date: liveDate } : {}),
        origin: nextOrigin,
        destination: nextDestination,
        days_to_departure: nextWindow,
        price_weight: weights.price,
        duration_weight: weights.duration,
        stops_weight: weights.stops,
        hourly_rate_pkr: hourlyRate,
      });
      setResult(body);
      setRanked(body.ranking?.ranked ?? body.search?.offers ?? []);
      setPick(body.ranking?.pick ?? null);
      const surge = await fetchSurge(`${nextOrigin}-${nextDestination}`);
      setCurve(surge);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search failed");
    } finally {
      setLoading(false);
    }
  }

  async function runAgent(prompt = query) {
    setAskedAgent(true);
    setShowAll(false);
    setLoading(true);
    setError(null);
    try {
      const live = useLive && meta?.mode === "live";
      const body = await askAgent({
        prefer_live: live,
        query: prompt,
        price_weight: weights.price,
        duration_weight: weights.duration,
        stops_weight: weights.stops,
        hourly_rate_pkr: hourlyRate,
      });
      if (body.error) {
        setError(body.error.message);
        setResult((current) =>
          current
            ? { ...current, error: body.error, trace: body.trace, credits_spent: body.credits_spent, parsed: body.parsed, explanation: body.explanation, language: body.language }
            : body,
        );
        return;
      }
      setResult(body);
      const parsedOrigin = String(body.parsed?.origin || origin);
      const parsedDest = String(body.parsed?.destination || destination);
      const parsedWindow = Number(body.search?.days_to_departure || windowDays);
      const known = new Set(airports.map((airport) => airport.iata_code));
      if (known.has(parsedOrigin)) setOrigin(parsedOrigin);
      if (known.has(parsedDest)) setDestination(parsedDest);
      if (body.search?.days_to_departure) setWindowDays(parsedWindow);
      setRanked(body.ranking?.ranked ?? body.search?.offers ?? []);
      setPick(body.ranking?.pick ?? null);
      if (body.search?.route) {
        setCurve(await fetchSurge(body.search.route));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Agent query failed");
    } finally {
      setLoading(false);
    }
  }

  function selectRoute(route: string) {
    const [nextOrigin, nextDestination] = route.split("-");
    setOrigin(nextOrigin);
    setDestination(nextDestination);
    runSearch(nextOrigin, nextDestination, windowDays);
  }

  function selectAirport(iata: string) {
    if (iata === origin) return;
    setDestination(iata);
    runSearch(origin, iata, windowDays);
  }

  const normalizedPreview = useMemo(() => {
    const total = weights.price + weights.duration + weights.stops || 1;
    return {
      price: weights.price / total,
      duration: weights.duration / total,
      stops: weights.stops / total,
    };
  }, [weights]);

  const displayOffers = ranked.length ? ranked : offers;
  const lowest = cheapestOffer(offers.length ? offers : displayOffers);

  function submitSnapshotDay(days: number) {
    setUseLive(false);
    runSearch(origin, destination, days, true);
  }

  function cityName(code: string) {
    return airports.find((a) => a.iata_code === code)?.municipality ?? code;
  }

  const [travellers, setTravellers] = useState(1);
  const [fareView, setFareView] = useState<"cards" | "table">("cards");
  const [cardSort, setCardSort] = useState<"price" | "recommended">("price");
  const [showAll, setShowAll] = useState(false);

  const cardOffers = useMemo(() => {
    const list = [...(ranked.length ? ranked : (result?.search?.offers ?? []))];
    if (cardSort === "price") list.sort((a, b) => a.price_pkr - b.price_pkr || a.duration_minutes - b.duration_minutes);
    return list;
  }, [ranked, result, cardSort]);

  function changeTab(next: "radar" | "caa" | "history" | "alerts") {
    setTab(next);
    if (next === "alerts") window.history.replaceState(null, "", window.location.pathname + window.location.search + "#alerts");
    else if (window.location.hash === "#alerts") window.history.replaceState(null, "", window.location.pathname + window.location.search);
    window.scrollTo({ top: 0, behavior: "auto" });
  }

  return (
    <div className="site-shell">
      <header className="topbar">
        <div className="container topbar-inner">
          <button type="button" className="brand" onClick={() => changeTab("radar")} aria-label="FareRadar Pakistan home">
            <span className="brand-mark" aria-hidden="true"><PlaneIcon /></span>
            <span>Fare<span className="brand-accent">Radar</span><small>Pakistan</small></span>
          </button>
          <nav className="main-nav" aria-label="Main navigation">
            <button type="button" aria-current={tab === "radar" ? "page" : undefined} onClick={() => changeTab("radar")}>Fare radar</button>
            <button type="button" aria-current={tab === "caa" ? "page" : undefined} onClick={() => changeTab("caa")}>CAA intelligence</button>
            <button type="button" aria-current={tab === "history" ? "page" : undefined} onClick={() => changeTab("history")}>Fare history &amp; trained model</button>
            <button type="button" aria-current={tab === "alerts" ? "page" : undefined} onClick={() => changeTab("alerts")}>My alerts{alertCount > 0 ? " (" + alertCount + ")" : ""}</button>
          </nav>
          <div className="mode-badge" title={"Collected " + (meta?.inventory.snapshot_collected_at ?? "2026-12-20T04:30:00+05:00")}>
            <span className="status-dot" aria-hidden="true" />
            {meta?.mode === "live" ? "Live API available" : "Real snapshot"}
          </div>
        </div>
      </header>

      <main className={"container main-content" + (travelMode !== "flights" ? " hide-flights" : "")}>
        {tab === "radar" && (
          <section className="hero">
            <div className="hero-copy">
              <p className="eyebrow"><span className="status-dot" aria-hidden="true" /> Flights across Pakistan, without the guesswork</p>
              <h1>Honest fares.<br />Calm <span>skies.</span></h1>
              <p className="hero-description">
                Compare real domestic airfares, see which days cost less, and book directly
                with the airline or booking site.
              </p>
              <div className="hero-facts">
                <span><strong>{meta?.inventory.fare_rows ?? 258}</strong> recorded fares</span>
                <span><strong>{meta?.inventory.airports ?? 23}</strong> airports</span>
                <span>No invented prices</span>
              </div>
            </div>
            <div className="hero-art" aria-hidden="true">
              <div className="radar">
                <div className="radar-ring ring-1" />
                <div className="radar-ring ring-2" />
                <div className="radar-ring ring-3" />
                <div className="radar-ring ring-4" />
                <div className="radar-cross" />
                <div className="radar-sweep" />
                <span className="radar-dot dot-a" />
                <span className="radar-dot dot-b" />
                <span className="radar-dot dot-c" />
              </div>
              <svg className="flight-trail" viewBox="0 0 560 240" fill="none">
                <path d="M10 210 C140 180 220 100 520 70" stroke="rgba(204,255,77,.45)" strokeWidth="2" strokeDasharray="3 10" strokeLinecap="round" />
              </svg>
              <div className="hero-plane">
                <svg viewBox="0 0 420 180" fill="none">
                  <defs>
                    <linearGradient id="body" x1="0" y1="50" x2="0" y2="120" gradientUnits="userSpaceOnUse">
                      <stop stopColor="#ffffff" />
                      <stop offset=".55" stopColor="#e1e9f6" />
                      <stop offset="1" stopColor="#91a5c5" />
                    </linearGradient>
                    <linearGradient id="wing" x1="150" y1="90" x2="230" y2="175" gradientUnits="userSpaceOnUse">
                      <stop stopColor="#c7d5eb" /><stop offset="1" stopColor="#7890b5" />
                    </linearGradient>
                    <linearGradient id="engine" x1="0" y1="0" x2="0" y2="1">
                      <stop stopColor="#f5f8ff" /><stop offset="1" stopColor="#8298bc" />
                    </linearGradient>
                  </defs>
                  <ellipse cx="220" cy="169" rx="125" ry="7" fill="#020817" opacity=".25" />
                  <path d="M190 72 240 18c4-4 10-6 17-6h13l-30 65Z" fill="#a9bad5" />
                  <path d="M66 75 34 22c-2-3 0-7 4-7h20c5 0 9 2 12 6l48 51Z" fill="#ccff4d" />
                  <path d="M35 83c30-2 54-13 94-15l180-8c47-2 83 12 96 29 5 7 1 14-9 18-35 13-91 15-143 15H139C91 122 62 111 35 96c-10-5-10-12 0-13Z" fill="url(#body)" />
                  <path d="M354 67c16 3 29 10 36 18l-37 1 1-19Zm-10-1-1 19h-16l2-18 15-1Z" fill="#17345e" />
                  {Array.from({ length: 17 }, (_, i) => (
                    <rect key={i} x={116 + i * 12} y={76 - i * .25} width="5.5" height="8" rx="2.7" fill="#29466f" />
                  ))}
                  <path d="M77 105c82 7 184 6 315-2-31 13-111 17-175 18H132c-23 0-41-6-55-16Z" fill="#ccff4d" opacity=".9" />
                  <path d="M45 83 12 65l-1 5 17 24Z" fill="#c2d0e5" />
                  <path d="m231 101-69 65c-3 3 0 7 5 6l145-62 11-12Z" fill="url(#wing)" />
                  <path d="M260 119h54c12 0 19 5 19 12s-9 12-21 12h-49c-10 0-16-5-16-12s4-12 13-12Z" fill="url(#engine)" />
                  <ellipse cx="329" cy="131" rx="5" ry="11" fill="#172b4e" />
                  <path d="m62 96-37 25h26l49-20" fill="#b6c6df" />
                </svg>
              </div>
              <svg className="cloud cloud-a" viewBox="0 0 240 90"><path d="M25 78h185c20 0 26-27 8-35-8-4-15-3-20 0C188 12 145 5 130 32 108 16 80 28 76 48 48 42 30 53 32 64 10 62 6 78 25 78Z" fill="currentColor" /></svg>
              <svg className="cloud cloud-b" viewBox="0 0 240 90"><path d="M25 78h185c20 0 26-27 8-35-8-4-15-3-20 0C188 12 145 5 130 32 108 16 80 28 76 48 48 42 30 53 32 64 10 62 6 78 25 78Z" fill="currentColor" /></svg>
              <div className="floating-chip chip-one"><span>✓</span> Real recorded fares</div>
              <div className="floating-chip chip-two">Pay only on the booking site</div>
            </div>
          </section>
        )}

        {tab === "radar" && (
          <ModeSwitch mode={travelMode} onChange={(m) => { setTravelMode(m); window.history.replaceState(null, "", m === "flights" ? window.location.pathname : "#" + m); }} />
        )}
        {tab === "radar" && travelMode !== "flights" && <GroundTravel mode={travelMode} />}

        {tab === "radar" && (
          <section className="search-panel flight-only" id="search">
            <form onSubmit={(event) => { event.preventDefault(); runSearch(); }}>
              <div className="search-top">
                <div className="trip-options">
                  <span className="trip-active">One way</span>
                  <span>Domestic flights</span>
                </div>
                <span className="search-source">
                  {useLive && meta?.mode === "live" ? "Live Google Flights fares" : "Saved fares · newest snapshot " + (meta?.inventory.latest_snapshot_date ?? "2026-12-20") + " PKT"}
                </span>
              </div>
              <div className="search-fields">
                <div className="route-fields">
                  <label className="search-field">
                    <span>From</span>
                    <select value={origin} onChange={(e) => setOrigin(e.target.value)} aria-label="Origin">
                      {airports.map((a) => <option key={a.iata_code} value={a.iata_code}>{a.municipality} ({a.iata_code})</option>)}
                    </select>
                    <small>Departure airport</small>
                  </label>
                  <button type="button" className="swap-button" aria-label="Swap origin and destination" onClick={() => { const old = origin; setOrigin(destination); setDestination(old); }}>⇄</button>
                  <label className="search-field">
                    <span>To</span>
                    <select value={destination} onChange={(e) => setDestination(e.target.value)} aria-label="Destination">
                      {airports.map((a) => <option key={a.iata_code} value={a.iata_code}>{a.municipality} ({a.iata_code})</option>)}
                    </select>
                    <small>Arrival airport</small>
                  </label>
                </div>
                {useLive && meta?.mode === "live" ? (
                  <label className="search-field">
                    <span>Depart</span>
                    <input type="date" min={pakistanDate()} value={liveDate} onChange={(e) => setLiveDate(e.target.value)} aria-label="Live departure date" />
                    <small>Choose your travel date</small>
                  </label>
                ) : (
                  <label className="search-field">
                    <span>Depart</span>
                    <select value={windowDays} onChange={(e) => setWindowDays(Number(e.target.value))} aria-label="Booking window">
                      {[...savedWindows].sort((a, b) => a.days - b.days).map((d) => (
                        <option key={d.days} value={d.days}>{shortDate(d.date)} · {d.days} days out{d.date < pakistanDate() ? " (past)" : ""}</option>
                      ))}
                    </select>
                    <small>{windowDays}-day booking window</small>
                  </label>
                )}
                <label className="search-field">
                  <span>Travellers</span>
                  <select value={travellers} onChange={(e) => setTravellers(Number(e.target.value))} aria-label="Travellers">
                    {[1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => <option key={n} value={n}>{n} {n === 1 ? "adult" : "adults"}</option>)}
                  </select>
                  <small>Economy · estimate only</small>
                </label>
                <button type="submit" className="search-button" disabled={loading}>
                  {loading ? "Scanning…" : "Search domestic fares"} <span aria-hidden="true">→</span>
                </button>
              </div>
              {meta?.mode === "live" && (
                <div className="live-option">
                  <label>
                    <input type="checkbox" checked={useLive} onChange={(e) => setUseLive(e.target.checked)} />
                    Search live fares (uses 1 SerpApi credit per search)
                  </label>
                </div>
              )}
            </form>
            <FareCalendar
              origin={origin}
              destination={destination}
              windowDays={windowDays}
              loading={loading}
              onSelect={(days) => {
                setWindowDays(days);
                // Calendar dates come from the saved snapshot.
                submitSnapshotDay(days);
              }}
            />
            {travellers > 1 && <p className="calendar-note traveller-note">Totals multiply the per-traveller fare. Choose {travellers} travellers on the booking site to confirm availability and the final price.</p>}
          </section>
        )}

        {tab === "radar" && travelMode === "flights" && <HolidayCalendar />}

        {tab === "radar" && (
          <section className="panel agent-panel" id="agent">
            <div className="agent-intro">
              <span className="agent-icon" aria-hidden="true">✦</span>
              <div>
                <h2>Ask the FareRadar agent</h2>
                <p className="muted text-sm">Describe your trip in plain words. The LangChain agent finds and explains fares.</p>
              </div>
            </div>
            <div className="agent-query">
              <input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                onKeyDown={(event) => { if (event.key === "Enter" && !loading && query.trim()) runAgent(); }}
                placeholder="Ask the LangChain agent"
                aria-label="Ask the LangChain agent"
              />
              <button type="button" className="secondary-button" onClick={() => runAgent()} disabled={loading}>Run agent</button>
            </div>
            <div className="agent-examples">
              <button type="button" className="roman-urdu-chip" disabled={loading} onClick={() => { const example = "Lahore se Karachi sab se sasta ticket"; setQuery(example); runAgent(example); }}>
                Roman Urdu mein poochein
              </button>
              {(meta?.examples ?? []).map((example) => (
                <button key={example} type="button" disabled={loading} onClick={() => { setQuery(example); runAgent(example); }}>
                  {example}
                </button>
              ))}
            </div>
            {result && !result.error && result.explanation && askedAgent && (
              <div className="agent-general" id="agent-answer">
                <p className="eyebrow">Agent answer</p>
                {result.llm_narrative && <p className="whitespace-pre-line break-words">{result.llm_narrative}</p>}
                <h3>{result.explanation.title}</h3>
                {result.price_alert && (
                  <AgentAlertAnswer alert={result.price_alert} onSave={() => {
                    window.dispatchEvent(new CustomEvent(SAVE_AGENT_ALERT, { detail: result.price_alert }));
                    changeTab("alerts");
                  }} />
                )}
                {pick && !result.booking_answer && <p>Recommended: {pick.airline}, {pick.origin} → {pick.destination}, {pick.departure_date}, {pkr(pick.price_pkr)}.</p>}
                <a href="#agent-trace" onClick={(e) => { e.preventDefault(); document.getElementById("agent-trace")?.scrollIntoView({ behavior: "smooth" }); }}>See the {result.trace?.length ?? 0} agent steps ↓</a>
              </div>
            )}
          </section>
        )}

        {error && <div className="alert" role="alert">{result?.language === "roman_urdu" && result?.explanation?.title ? result.explanation.title : error}</div>}
        {tab === "radar" && result?.search?.warning && <div className="panel search-warning flight-only">{result.search.warning}</div>}

        <PriceAlerts airports={airports} liveAvailable={meta?.mode === "live"} hidden={tab !== "alerts"} onCountChange={setAlertCount} />

        {tab === "alerts" ? null : tab === "caa" ? (
          <CaaAnalytics data={caa} />
        ) : tab === "history" ? (
          <FareHistoryPanel />
        ) : (
          <>
            <div id="results" className="results-stack" aria-busy={loading}>
              <div className="section-head results-heading flight-only">
                <div>
                  <p className="eyebrow">Your flights</p>
                  <h2>
                    {result?.search
                      ? cityName(result.search.origin) + " → " + cityName(result.search.destination)
                      : "Flight results"}
                  </h2>
                  {result?.search && (
                    <p className="muted text-sm mt-1">
                      {shortDate(result.search.departure_date)} {result.search.departure_date.slice(0, 4)} · {offers.length} {offers.length === 1 ? "fare" : "fares"} found · {result.mode === "live" ? "Live search" : "Saved snapshot"}
                    </p>
                  )}
                </div>
                {loading && <span className="loading-label" role="status"><span className="status-dot" /> Scanning fares…</span>}
              </div>

              {travelMode === "flights" && result?.search && offers.length === 0 && !loading && (
                <div className="panel empty-state" role="status">
                  <h3>No saved fares for this route and date</h3>
                  <p>We do not have saved fares for {cityName(result.search.origin)} to {cityName(result.search.destination)} on this date, and we will not guess a price. Try Karachi, Lahore or Islamabad, or check the airline website.</p>
                  <p className="muted">Is route aur date ke liye hamare paas saved fares nahi hain, aur hum price ka andaza nahi lagate. Karachi, Lahore ya Islamabad try karein, ya airline ki website dekhein.</p>
                </div>
              )}
              {travelMode === "flights" && result?.verdict && <VerdictPanel verdict={result.verdict} />}
              {travelMode === "flights" && !result?.verdict && <StaleBanner freshness={result?.search?.freshness} />}
              {lowest && travelMode === "flights" && <LowestFareCard offer={lowest} airports={airports} travellers={travellers} />}
              {travelMode === "flights" && <FairPrice offer={lowest ?? null} airports={airports} />}

                        {result?.pipeline && result.booking_answer && result.parsed?.intent === "cheapest" && (
            <section id="agent-booking-answer" className="panel p-4 text-sm">
              <p className="text-xs tracking-[0.22em] uppercase text-[var(--rose)] mb-2">Agent answer</p>
              <p>
                {result.booking_answer.text.split(/(https:\/\/\S+)/g).map((part, i) =>
                  part.startsWith("https://") ? (
                    <a key={i} href={part} target="_blank" rel="noopener noreferrer" className="underline text-[var(--cyan)] break-all">
                      {part}
                    </a>
                  ) : (
                    <span key={i}>{part}</span>
                  ),
                )}
              </p>
            </section>
          )}

          {(result?.fare_history || result?.prediction) && (
            <section className="panel p-5 md:p-6" id="agent-insight">
              <p className="text-xs tracking-[0.22em] uppercase text-[var(--rose)]">Agent answer</p>
              {result?.fare_history && (
                <>
                  <h2 className="text-2xl mt-1">Fare high and low by year</h2>
                  <p className="mt-2">{result.fare_history.finding}</p>
                  <p className="muted text-sm mt-1">
                    Unit: {result.fare_history.unit}. Source: {result.fare_history.source.publisher}, {result.fare_history.source.publication}.
                    Open the “Fare history &amp; trained model” tab for the chart.
                  </p>
                </>
              )}
              {result?.prediction && (
                <>
                  <h2 className="text-2xl mt-1">Predicted fare</h2>
                  <p className="mt-2 text-xl text-[var(--emerald)]">{pkr(result.prediction.predicted_fare_pkr)}</p>
                  <p className="muted text-sm">
                    {result.prediction.route} · {result.prediction.airline} · {result.prediction.days_to_departure} days out · {result.prediction.stops} stop(s) ·{" "}
                    typical error ±{pkr(result.prediction.typical_error_mae_pkr)}. {result.prediction.disclaimer}
                  </p>
                </>
              )}
            </section>
          )}



              <section className="panel p-5 md:p-6 flight-only" id="fare-results">
                <div className="section-head">
                  <div>
                    <h2>Compare fares</h2>
                    {lowest?.booking && <p className="notice-text text-sm mt-1">{lowest.booking.price_label}</p>}
                  </div>
                  <div className="view-controls">
                    {fareView === "cards" && (
                      <label className="sort-label">Sort by
                        <select value={cardSort} onChange={(e) => setCardSort(e.target.value as "price" | "recommended")}>
                          <option value="price">Lowest price</option>
                          <option value="recommended">Recommended</option>
                        </select>
                      </label>
                    )}
                    <div className="segmented" aria-label="Fare display">
                      <button type="button" aria-pressed={fareView === "cards"} onClick={() => setFareView("cards")}>Cards</button>
                      <button type="button" aria-pressed={fareView === "table"} onClick={() => setFareView("table")}>Table</button>
                    </div>
                  </div>
                </div>
                <div hidden={fareView !== "cards"}>
                  <div className="fare-grid">
                    {(showAll ? cardOffers : cardOffers.slice(0, 4)).map((offer) => (
                      <FareCard key={offer.offer_id} offer={offer} isLowest={offer.offer_id === lowest?.offer_id} travellers={travellers} />
                    ))}
                  </div>
                  {cardOffers.length > 4 && (
                    <div className="show-more">
                      <button type="button" className="secondary-button" onClick={() => setShowAll((v) => !v)}>
                        {showAll ? "Show fewer fares" : "Show all " + cardOffers.length + " fares"}
                      </button>
                    </div>
                  )}
                </div>
                <div hidden={fareView !== "table"} className="fare-table-wrap">
                  <h3 className="text-xl mb-3">Returned fares</h3>
            <table className="w-full text-sm">
              <thead className="muted text-left">
                <tr>
                  <th className="py-2">Airline</th>
                  <th>Depart</th>
                  <th>Arrive</th>
                  <th>Duration</th>
                  <th>Stops</th>
                  <th>Fare</th>
                  <th>Score</th>
                  <th>Source</th>
                  <th>Book</th>
                </tr>
              </thead>
              <tbody>
                {displayOffers.map((offer) => (
                  <tr key={offer.offer_id} className={offer.offer_id === pick?.offer_id ? "text-[var(--emerald)]" : ""}>
                    <td className="py-2">{offer.airline}</td>
                    <td>{offer.departure_date} {offer.dep_time}</td>
                    <td>{offer.arr_time}</td>
                    <td>{offer.duration_text}</td>
                    <td>{offer.stops}{offer.layover_info ? ` · ${offer.layover_info}` : ""}</td>
                    <td>{pkr(offer.price_pkr)}</td>
                    <td>{offer.cost_score?.toFixed(3) ?? "—"}</td>
                    <td className="muted">
                      {offer.last_verified_label ?? offer.freshness_state} · {offer.source_label}
                      {offer.booking && !offer.booking.price_label.startsWith("Live") && (
                        <div className="text-xs mt-1">{offer.booking.price_label}</div>
                      )}
                    </td>
                    <td><BuyTicket offer={offer} compact /></td>
                  </tr>
                ))}
              </tbody>
            </table>

                </div>
                {!displayOffers.length && <p className="muted text-sm">{loading ? "Loading fares…" : "No fare observations for this corridor and window. Prices are not invented."}</p>}
              </section>
            </div>

            <details className="why-details flight-only" id="why-details">
            <summary className="why-summary">
              <span className="eyebrow">Why</span>
              <span className="why-title">Why these fares: charts and details</span>
              <span className="muted text-sm">Advance-booking curve, price vs time, airline spread, deal radar and map</span>
            </summary>
            <div className="section-head analytics-heading flight-only">
              <div>
                <p className="eyebrow">Behind the price</p>
                <h2>Understand your fare</h2>
              </div>
            </div>
                      <section className="summary-grid flight-only">
            <div className="kpi">
              <div className="text-xs muted">Lowest returned fare</div>
              <div className="text-xl">{pkr(result?.ranking?.cheapest?.price_pkr)}</div>
            </div>
            <div className="kpi">
              <div className="text-xs muted">Agent pick</div>
              <div className="text-xl">{pick ? `${pick.airline_short || pick.airline} · ${pkr(pick.price_pkr)}` : "—"}</div>
            </div>
            <div className="kpi">
              <div className="text-xs muted">28→3 min-fare surge</div>
              <div className="text-xl text-[var(--amber)]">
                {curve?.kpis.min_surge_28_to_3_pct === null || curve?.kpis.min_surge_28_to_3_pct === undefined
                  ? "n/a"
                  : `${curve.kpis.min_surge_28_to_3_pct > 0 ? "+" : ""}${curve.kpis.min_surge_28_to_3_pct}%`}
              </div>
            </div>
            <div className="kpi">
              <div className="text-xs muted">Credits spent</div>
              <div className="text-xl">{result?.credits_spent ?? 0}</div>
            </div>
          </section>

          {pick && (
            <section className="panel p-5 md:p-6 grid lg:grid-cols-2 gap-5 flight-only">
              <div>
                <p className="text-xs tracking-[0.22em] uppercase text-[var(--emerald)]">Winning flight</p>
                <h2 className="text-3xl mt-1">{pkr(pick.price_pkr)}</h2>
                <p className="mt-2">
                  {pick.airline} · {pick.origin}→{pick.destination} · {pick.departure_date} {pick.dep_time}–{pick.arr_time}
                </p>
                <p className="muted text-sm mt-1">
                  {pick.stops} stop(s) · {pick.duration_text} · {pick.currency} · window {pick.days_to_departure ?? "live"} days · {pick.source_label} · retrieved {pick.retrieved_at}
                </p>
                {pick.layover_info && <p className="text-sm mt-1">Layover: {pick.layover_info}</p>}
              </div>
              <div>
                <p className="text-xs tracking-[0.22em] uppercase text-[var(--amber)]">Why the agent chose this for you</p>
                <h3 className="text-xl mt-1">{result?.explanation?.title ?? "Explainable recommendation"}</h3>
                <p className="text-sm muted mt-2">
                  cost_score = {normalizedPreview.price.toFixed(2)}·P + {normalizedPreview.duration.toFixed(2)}·D + {normalizedPreview.stops.toFixed(2)}·S
                  {pick.cost_score !== undefined ? ` · score ${pick.cost_score.toFixed(3)}` : ""}
                </p>
                <ul className="mt-3 space-y-2 text-sm">
                  {(result?.explanation?.bullets ?? []).map((bullet) => (
                    <li key={bullet} className="border-l border-[var(--line)] pl-3">
                      {bullet}
                    </li>
                  ))}
                </ul>
              </div>
            </section>
          )}

          <SurgeChart curve={curve} corridors={corridors} selectedRoute={selectedRoute} onSelectRoute={selectRoute} />
          <ParetoChart
            offers={displayOffers}
            pickId={pick?.offer_id}
            weights={normalizedPreview}
            hourlyRate={hourlyRate}
            onWeights={setWeights}
            onHourlyRate={setHourlyRate}
          />
          <PakistanMap airports={airports} corridors={corridors} selectedRoute={selectedRoute} onSelectRoute={selectRoute} onSelectAirport={selectAirport} />
          <div className="grid lg:grid-cols-2 gap-5 flight-only">
            <AirlineSpread spread={result?.airline_spread} premium={result?.nonstop_premium} route={selectedRoute} />
            <DealRadar distribution={result?.distribution} pick={pick} band={result?.deal_band} />
          </div>


            <HistoryPreview onOpen={() => changeTab("history")} />
            </details>

                      <section className="panel p-5 md:p-6" id="agent-trace">
            <p className="text-xs tracking-[0.22em] uppercase text-[var(--cyan)]">Visible agent reasoning trace</p>
            <h2 className="text-2xl mt-1">LangChain tool pipeline</h2>
            <div className="mt-4 space-y-2">
              {(result?.trace ?? []).map((step) => (
                <details key={step.step} className="kpi">
                  <summary className="cursor-pointer">
                    {step.step}. {step.tool} · {step.status}
                  </summary>
                  <pre className="text-xs mt-2 overflow-auto muted">{JSON.stringify({ input: step.input, output: step.output }, null, 2)}</pre>
                </details>
              ))}
              {!result?.trace?.length && <p className="muted text-sm">Run a search or agent query to inspect each tool call.</p>}
            </div>
          </section>


          </>
        )}
      </main>

      <footer className="site-footer">
        <div className="container">
          <div className="footer-top">
            <div>
              <div className="brand"><span className="brand-mark" aria-hidden="true"><PlaneIcon /></span><span>Fare<span className="brand-accent">Radar</span><small>Pakistan</small></span></div>
              <p className="muted text-sm mt-3">Honest, recorded domestic fares, explained by an AI agent.</p>
            </div>
            <div className="footer-credit">
              <p>Built by Hafiz Muhammad Haider Ali, AI Engineer</p>
              <a href="https://github.com/Haider7800/fareradar-pakistan" target="_blank" rel="noopener noreferrer">View on GitHub ↗</a>
            </div>
          </div>
          <p className="muted text-xs footer-sources">
            Snapshot mode uses real saved economy fares from 20 Dec 2026 PKT plus newer dated snapshots (newest {meta?.inventory.latest_snapshot_date ?? "2026-12-20"} PKT). No fare is invented; live prices may differ.
            Sources: OurAirports (public domain), 20 Dec 2026 PKT fare snapshot, Pakistan Bureau of Statistics Monthly Bulletin of Statistics (air fare per km), Pakistan CAA via Open Data Pakistan (CC BY), OpenFlights (ODbL).
            Lowest returned fare is not a guaranteed cheapest ticket. Verify the final price with the seller.
          </p>
        </div>
      </footer>
    </div>
  );
}
