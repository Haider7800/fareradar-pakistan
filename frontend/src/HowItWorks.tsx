import { useEffect, useState } from "react";
import CaaAnalytics from "./charts/CaaAnalytics";
import FareHistoryPanel from "./charts/FareHistoryPanel";
import ParetoChart from "./charts/ParetoChart";
import { fetchCaa } from "./api";
import type { Offer } from "./types";

type TraceStep = { step: number; tool: string; status: string; input?: unknown; output?: unknown };

export default function HowItWorks() {
  const [caa, setCaa] = useState<any>(null);
  const [trace, setTrace] = useState<TraceStep[]>([]);
  const [offers, setOffers] = useState<Offer[]>([]);
  const [weights, setWeights] = useState({ price: 0.6, duration: 0.25, stops: 0.15 });
  const [hourlyRate, setHourlyRate] = useState(1500);

  useEffect(() => {
    document.title = "How FareRadar works · FareRadar Pakistan";
    fetchCaa().then(setCaa).catch(() => setCaa(null));
    try {
      const saved = JSON.parse(sessionStorage.getItem("fareradar-last-run") || "null");
      if (saved?.trace) setTrace(saved.trace);
      if (saved?.offers) setOffers(saved.offers);
    } catch {
      /* nothing saved */
    }
  }, []);

  return (
    <main className="container main-content how-page">
      <section className="panel p-5 md:p-6">
        <p className="eyebrow">How it works</p>
        <h1 className="text-3xl mt-1">How FareRadar finds and explains fares</h1>
        <ul className="mt-3 space-y-2 text-sm">
          <li>Fares come from saved snapshots of real economy fares, or from a live Google Flights search when live search is turned on.</li>
          <li>If we have no saved fare for your route and date, we say so. We never guess a price.</li>
          <li>Each fare shows where it came from and when it was collected, in Pakistan time (PKT).</li>
          <li>The experimental estimate is a model guess. Where the model did not beat a simple median of saved fares for the same route and booking window in testing, we show that median instead.</li>
          <li>FareRadar does not sell tickets. You pay the airline or booking site on its own website.</li>
        </ul>
        <p className="mt-3 text-sm"><a className="underline text-[var(--cyan)]" href="/">← Back to fare search</a></p>
      </section>

      <section className="panel p-5 md:p-6" id="agent-trace">
        <p className="eyebrow">Technical details</p>
        <h2 className="text-2xl mt-1">Agent steps from your last search</h2>
        <div className="mt-4 space-y-2">
          {trace.map((step) => (
            <details key={step.step} className="kpi">
              <summary className="cursor-pointer">{step.step}. {step.tool} · {step.status}</summary>
              <pre className="text-xs mt-2 overflow-auto muted">{JSON.stringify({ input: step.input, output: step.output }, null, 2)}</pre>
            </details>
          ))}
          {!trace.length && <p className="muted text-sm">Run a search on the home page, then come back to see each agent step.</p>}
        </div>
      </section>

      {offers.length > 0 && (
        <ParetoChart offers={offers} pickId={undefined} weights={weights} hourlyRate={hourlyRate} onWeights={setWeights} onHourlyRate={setHourlyRate} />
      )}

      <FareHistoryPanel />
      {caa && <CaaAnalytics data={caa} />}
    </main>
  );
}
