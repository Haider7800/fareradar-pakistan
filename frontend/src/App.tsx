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
import { BuyTicket, LowestFareCard, cheapestOffer, initialBookingWindow, pakistanDate } from "./Booking";
import type { Airport, CorridorKpi, Meta, Offer, SearchResponse, SurgeCurve } from "./types";

const WINDOWS = [28, 14, 7, 3];

export default function App() {
  const [tab, setTab] = useState<"radar" | "caa" | "history">("radar");
  const [meta, setMeta] = useState<Meta | null>(null);
  const [airports, setAirports] = useState<Airport[]>([]);
  const [corridors, setCorridors] = useState<CorridorKpi[]>([]);
  const [caa, setCaa] = useState<any>(null);
  const [origin, setOrigin] = useState("KHI");
  const [destination, setDestination] = useState("LHE");
  const [windowDays, setWindowDays] = useState(initialBookingWindow);
  const [useLive, setUseLive] = useState(false);
  const [liveDate, setLiveDate] = useState(() => pakistanDate(7));
  const [query, setQuery] = useState("Best value flight from Karachi to Lahore 7 days out");
  const [weights, setWeights] = useState({ price: 0.6, duration: 0.25, stops: 0.15 });
  const [hourlyRate, setHourlyRate] = useState(1500);
  const [result, setResult] = useState<SearchResponse | null>(null);
  const [curve, setCurve] = useState<SurgeCurve | null>(null);
  const [ranked, setRanked] = useState<Offer[]>([]);
  const [pick, setPick] = useState<Offer | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const selectedRoute = `${origin}-${destination}`;
  const offers = result?.search?.offers ?? [];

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

  async function runSearch(nextOrigin = origin, nextDestination = destination, nextWindow = windowDays) {
    setLoading(true);
    setError(null);
    try {
      const live = useLive && meta?.mode === "live";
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
            ? { ...current, error: body.error, trace: body.trace, credits_spent: body.credits_spent, parsed: body.parsed }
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

  return (
    <div className="max-w-7xl mx-auto px-4 py-6 md:py-8 space-y-5">
      <header className="panel p-5 md:p-7">
        <div className="flex flex-wrap justify-between gap-4">
          <div>
            <p className="text-xs tracking-[0.28em] uppercase text-[var(--emerald)]">FareRadar Pakistan</p>
            <h1 className="text-3xl md:text-5xl mt-2 leading-tight">Domestic fare intelligence, grounded in real PKR observations.</h1>
            <p className="muted mt-3 max-w-3xl">
              LangChain tool-calling agent for Hafiz Muhammad Haider Ali, BS Artificial Intelligence, Superior University.
              Snapshot mode uses 258 live-collected economy fares from 20 Dec 2026 PKT. No fare is invented.
            </p>
          </div>
          <div className="kpi min-w-[220px]">
            <div className="text-xs muted">Operating mode</div>
            <div className="text-xl text-[var(--emerald)]">{meta?.mode === "live" ? "Live API" : "Real snapshot"}</div>
            <div className="text-sm mt-2">{meta?.inventory.fare_rows ?? 258} fare rows · {meta?.inventory.airports ?? 23} airports</div>
            <div className="text-xs muted mt-1">Collected {meta?.inventory.snapshot_collected_at ?? "2026-12-20T04:30:00+05:00"}</div>
          </div>
        </div>
      </header>

      <section className="panel p-5 md:p-6 space-y-4">
        <div className="flex flex-wrap gap-2">
          <button className={`px-3 py-2 rounded-full border ${tab === "radar" ? "border-[var(--emerald)]" : "border-[var(--line)]"}`} onClick={() => setTab("radar")}>
            Fare radar
          </button>
          <button className={`px-3 py-2 rounded-full border ${tab === "caa" ? "border-[var(--cyan)]" : "border-[var(--line)]"}`} onClick={() => setTab("caa")}>
            CAA intelligence
          </button>
          <button className={`px-3 py-2 rounded-full border ${tab === "history" ? "border-[var(--rose)]" : "border-[var(--line)]"}`} onClick={() => setTab("history")}>
            Fare history &amp; trained model
          </button>
        </div>

        <form
          className="grid md:grid-cols-5 gap-3"
          onSubmit={(event) => {
            event.preventDefault();
            runSearch();
          }}
        >
          <label className="text-sm">
            Origin
            <select className="mt-1 w-full bg-[#08141c] border border-[var(--line)] rounded-xl px-3 py-2" value={origin} onChange={(e) => setOrigin(e.target.value)}>
              {airports.map((airport) => (
                <option key={airport.iata_code} value={airport.iata_code}>
                  {airport.iata_code} · {airport.municipality}
                </option>
              ))}
            </select>
          </label>
          <label className="text-sm">
            Destination
            <select className="mt-1 w-full bg-[#08141c] border border-[var(--line)] rounded-xl px-3 py-2" value={destination} onChange={(e) => setDestination(e.target.value)}>
              {airports.map((airport) => (
                <option key={airport.iata_code} value={airport.iata_code}>
                  {airport.iata_code} · {airport.municipality}
                </option>
              ))}
            </select>
          </label>
          <label className="text-sm">
            Booking window
            <select className="mt-1 w-full bg-[#08141c] border border-[var(--line)] rounded-xl px-3 py-2" value={windowDays} onChange={(e) => setWindowDays(Number(e.target.value))}>
              {WINDOWS.map((days) => (
                <option key={days} value={days}>
                  {days} days out
                </option>
              ))}
            </select>
          </label>
          <div className="md:col-span-2 flex items-end">
            <button type="submit" className="w-full rounded-xl bg-[var(--emerald)] text-[#062018] font-semibold py-2.5" disabled={loading}>
              {loading ? "Scanning…" : "Search domestic fares"}
            </button>
          </div>
        </form>

        {meta?.mode === "live" && (
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={useLive} onChange={(e) => setUseLive(e.target.checked)} />
              Search live fares (uses 1 SerpApi credit per search)
            </label>
            {useLive && (
              <label className="flex items-center gap-2">
                Live departure date
                <input
                  type="date"
                  className="bg-[#08141c] border border-[var(--line)] rounded-xl px-3 py-1"
                  min={pakistanDate()}
                  value={liveDate}
                  onChange={(e) => setLiveDate(e.target.value)}
                />
              </label>
            )}
          </div>
        )}

        <div className="grid md:grid-cols-[1fr_auto] gap-3">
          <input
            className="w-full bg-[#08141c] border border-[var(--line)] rounded-xl px-3 py-2"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Ask the LangChain agent"
          />
          <button className="rounded-xl border border-[var(--cyan)] px-4 py-2" onClick={() => runAgent()} disabled={loading}>
            Run agent
          </button>
        </div>
        <div className="flex flex-wrap gap-2">
          {(meta?.examples ?? []).map((example) => (
            <button
              key={example}
              className="text-xs px-3 py-1.5 rounded-full border border-[var(--line)] muted hover:text-white"
              onClick={() => {
                setQuery(example);
                runAgent(example);
              }}
            >
              {example}
            </button>
          ))}
        </div>
        {error && <div className="text-sm text-[var(--amber)]">{error}</div>}
        {result?.search?.warning && <div className="text-sm text-[var(--cyan)]">{result.search.warning}</div>}
      </section>

      {tab === "caa" ? (
        <CaaAnalytics data={caa} />
      ) : tab === "history" ? (
        <FareHistoryPanel />
      ) : (
        <>
          {lowest && <LowestFareCard offer={lowest} airports={airports} />}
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

          <section className="grid md:grid-cols-4 gap-3">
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
            <section className="panel p-5 md:p-6 grid lg:grid-cols-2 gap-5">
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

          <section className="panel p-5 md:p-6">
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
          <div className="grid lg:grid-cols-2 gap-5">
            <AirlineSpread spread={result?.airline_spread} premium={result?.nonstop_premium} route={selectedRoute} />
            <DealRadar distribution={result?.distribution} pick={pick} band={result?.deal_band} />
          </div>

          <section className="panel p-5 md:p-6 overflow-auto">
            <h2 className="text-2xl mb-3">Returned fares</h2>
            {lowest?.booking && <p className="text-sm text-[var(--amber)] mb-3">{lowest.booking.price_label}</p>}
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
                      {offer.freshness_state} · {offer.retrieved_at}
                      {offer.booking && !offer.booking.price_label.startsWith("Live") && (
                        <div className="text-xs mt-1">{offer.booking.price_label}</div>
                      )}
                    </td>
                    <td><BuyTicket offer={offer} compact /></td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!displayOffers.length && <p className="muted text-sm">No fare observations for this corridor and window. Prices are not invented.</p>}
          </section>
        </>
      )}

      <footer className="muted text-xs pb-8">
        Sources: OurAirports (public domain), 20 Dec 2026 PKT fare snapshot, Pakistan Bureau of Statistics Monthly Bulletin of Statistics (air fare per km), Pakistan CAA via Open Data Pakistan (CC BY), OpenFlights (ODbL).
        Lowest returned fare is not a guaranteed cheapest ticket. Verify the final price with the seller.
      </footer>
    </div>
  );
}
