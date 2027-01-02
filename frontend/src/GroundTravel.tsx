import { useEffect, useState } from "react";
import "./ground.css";
import { trackClickout } from "./clickout";

type Fare = { class: string; fare_pkr: number | null; fare_max_pkr?: number };
type Service = {
  id: string;
  mode: "bus" | "train";
  operator: string;
  service_name: string;
  service_number: string | null;
  origin_terminal: string | null;
  destination_terminal: string | null;
  departure_time: string | null;
  arrival_time: string | null;
  arrival_day_offset: number | null;
  duration_text: string | null;
  stops: string[];
  fares: Fare[];
  fare_note: string | null;
  schedule_note?: string | null;
  baggage: string | null;
  refund_rule: string | null;
  amenities: { class: string; items: string[] }[];
  booking_url: string;
  booking_label: string;
  source_url: string;
  source_observed: string;
  collected_on: string;
  lowest_fare_pkr: number | null;
  lowest_fare_class: string | null;
};
type GroundResult = {
  mode: string;
  sort: string;
  origin_name: string;
  destination_name: string;
  count: number;
  with_fare: number;
  collected_on: string;
  services: Service[];
  message: string | null;
};
type CompareItem = {
  mode: string;
  operator: string;
  service_name: string;
  service_number?: string | null;
  price_pkr: number | null;
  price_max_pkr?: number | null;
  price_class?: string | null;
  departure_date?: string | null;
  departure_time?: string | null;
  arrival_time?: string | null;
  duration_text?: string | null;
  booking_url: string;
  booking_label: string;
  source_label: string;
  source_url?: string | null;
  note?: string | null;
} | null;
type CompareResult = {
  origin_name: string;
  destination_name: string;
  modes: { flight: CompareItem; bus: CompareItem; train: CompareItem };
  cheapest_mode: string | null;
  fastest_mode: string | null;
  collected_on: string;
};

const CITIES = [
  { code: "KHI", name: "Karachi" },
  { code: "LHE", name: "Lahore" },
  { code: "RWP", name: "Islamabad / Rawalpindi" },
  { code: "MUX", name: "Multan" },
  { code: "LYP", name: "Faisalabad" },
  { code: "PEW", name: "Peshawar" },
  { code: "UET", name: "Quetta" },
];

export type TravelMode = "flights" | "bus" | "train" | "compare";

const CHECK = "Check on operator site";

function pkr(value: number) {
  return "PKR " + value.toLocaleString("en-PK");
}

function fareText(f: Fare) {
  if (f.fare_pkr == null) return CHECK;
  if (f.fare_max_pkr) return pkr(f.fare_pkr) + " – " + pkr(f.fare_max_pkr);
  return pkr(f.fare_pkr);
}

function arrivalText(s: { arrival_time: string | null; arrival_day_offset?: number | null }) {
  if (!s.arrival_time) return CHECK;
  if (s.arrival_day_offset === 1) return s.arrival_time + " next day";
  if (s.arrival_day_offset === 2) return s.arrival_time + " two days later";
  return s.arrival_time;
}

function Field({ label, value }: { label: string; value: string | null | undefined }) {
  const missing = !value;
  return (
    <div className="ground-field">
      <dt>{label}</dt>
      <dd className={missing ? "ground-missing" : undefined}>{missing ? CHECK : value}</dd>
    </div>
  );
}

function ServiceCard({ s, route }: { s: Service; route: string }) {
  const title = s.mode === "train" ? s.service_name + (s.service_number ? " " + s.service_number : "") : s.operator;
  return (
    <article className="ground-card" data-service={s.id}>
      <header className="ground-card-head">
        <div>
          <p className="ground-operator">{s.mode === "train" ? s.operator : "Bus operator"}</p>
          <h3>{title}</h3>
        </div>
        <div className="ground-price">
          {s.lowest_fare_pkr != null ? (
            <>
              <small>From</small>
              <strong>{pkr(s.lowest_fare_pkr)}</strong>
              <small>{s.lowest_fare_class}</small>
            </>
          ) : (
            <span className="ground-missing">{CHECK}</span>
          )}
        </div>
      </header>

      <div className="ground-times">
        <div><span>Departs</span><strong className={s.departure_time ? "" : "ground-missing"}>{s.departure_time ?? CHECK}</strong></div>
        <div className="ground-duration"><span>Travel time</span><strong className={s.duration_text ? "" : "ground-missing"}>{s.duration_text ?? CHECK}</strong></div>
        <div><span>Arrives</span><strong className={s.arrival_time ? "" : "ground-missing"}>{arrivalText(s)}</strong></div>
      </div>

      <div className="ground-fares">
        <p className="ground-label">Fare by class</p>
        {s.fares.length ? (
          <ul>
            {s.fares.map((f) => (
              <li key={f.class}><span>{f.class}</span><strong>{fareText(f)}</strong></li>
            ))}
          </ul>
        ) : (
          <p className="ground-missing">{CHECK}</p>
        )}
        {s.fare_note && <p className="ground-note">{s.fare_note}</p>}
      </div>

      <dl className="ground-details">
        <Field label="From terminal / station" value={s.origin_terminal} />
        <Field label="To terminal / station" value={s.destination_terminal} />
        <Field label="Main stops" value={s.stops.length ? s.stops.join(" · ") : null} />
        <Field label="Baggage" value={s.baggage} />
        <Field label="Refund and cancellation" value={s.refund_rule} />
        <div className="ground-field">
          <dt>Amenities</dt>
          <dd>
            {s.amenities.length ? (
              s.amenities.map((a) => (
                <span className="ground-amenity" key={a.class}><b>{a.class}:</b> {a.items.join(", ")}</span>
              ))
            ) : (
              <span className="ground-missing">{CHECK}</span>
            )}
          </dd>
        </div>
      </dl>
      {s.schedule_note && <p className="ground-note">{s.schedule_note}</p>}

      <footer className="ground-card-foot">
        <a className="ground-book" href={s.booking_url} target="_blank" rel="noopener noreferrer" onClick={() => trackClickout({ route, operator: s.operator, price_pkr: s.lowest_fare_pkr, mode: s.mode, target_url: s.booking_url, placement: "ground-card" })}>
          Book on {s.booking_label} <span aria-hidden="true">↗</span>
        </a>
        <a className="ground-source" href={s.source_url} target="_blank" rel="noopener noreferrer">
          Source · collected {s.collected_on}
        </a>
      </footer>
      <p className="ground-observed">{s.source_observed}</p>
    </article>
  );
}

function CompareCard({ label, item, cheapest, fastest, route }: { label: string; item: CompareItem; cheapest: boolean; fastest: boolean; route: string }) {
  return (
    <article className={"compare-card" + (cheapest ? " is-cheapest" : "")} data-mode={label.toLowerCase()}>
      <div className="compare-badges">
        {cheapest && <span className="lime-badge">Cheapest</span>}
        {fastest && <span className="compare-fast">Fastest</span>}
      </div>
      <p className="ground-operator">{label}</p>
      {item ? (
        <>
          <h3>{item.service_name}{item.service_number ? " " + item.service_number : ""}</h3>
          {item.mode !== "flight" && item.operator !== item.service_name && <p className="ground-note">{item.operator}</p>}
          <p className="compare-price">
            {item.price_pkr != null
              ? pkr(item.price_pkr) + (item.price_max_pkr ? " – " + pkr(item.price_max_pkr) : "")
              : <span className="ground-missing">{CHECK}</span>}
          </p>
          {item.price_class && item.price_pkr != null && <p className="ground-note">{item.price_class}</p>}
          <dl className="ground-details compare-details">
            <Field label="Travel time" value={item.duration_text} />
            <Field
              label={item.mode === "flight" ? "Departure date" : "Departs"}
              value={item.mode === "flight" ? item.departure_date : item.departure_time}
            />
          </dl>
          {item.note && <p className="ground-note">{item.note}</p>}
          <a className="ground-book" href={item.booking_url} target="_blank" rel="noopener noreferrer" onClick={() => trackClickout({ route, operator: item.operator, price_pkr: item.price_pkr, mode: "compare", target_url: item.booking_url, placement: "compare-card" })}>
            Book · {item.booking_label} <span aria-hidden="true">↗</span>
          </a>
          {item.source_url ? (
            <a className="ground-source" href={item.source_url} target="_blank" rel="noopener noreferrer">{item.source_label}</a>
          ) : (
            <span className="ground-source">{item.source_label}</span>
          )}
        </>
      ) : (
        <>
          <h3>No saved option</h3>
          <p className="ground-missing">{CHECK}</p>
        </>
      )}
    </article>
  );
}

export function ModeSwitch({ mode, onChange }: { mode: TravelMode; onChange: (m: TravelMode) => void }) {
  const options: { id: TravelMode; label: string }[] = [
    { id: "flights", label: "Flights" },
    { id: "bus", label: "Bus" },
    { id: "train", label: "Train" },
    { id: "compare", label: "Compare all" },
  ];
  return (
    <div className="mode-switch" role="tablist" aria-label="Travel mode" id="travel-mode">
      {options.map((o) => (
        <button
          key={o.id}
          type="button"
          role="tab"
          aria-selected={mode === o.id}
          className={mode === o.id ? "active" : ""}
          onClick={() => onChange(o.id)}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export default function GroundTravel({ mode, initialOrigin, initialDestination }: { mode: Exclude<TravelMode, "flights">; initialOrigin?: string; initialDestination?: string }) {
  const [origin, setOrigin] = useState(initialOrigin || "LHE");
  const [destination, setDestination] = useState(initialDestination && initialDestination !== initialOrigin ? initialDestination : "KHI");
  const [sort, setSort] = useState<"cheapest" | "fastest">("cheapest");
  const [ground, setGround] = useState<GroundResult | null>(null);
  const [compare, setCompare] = useState<CompareResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setLoading(true);
      setError(null);
      const params = new URLSearchParams({ origin, destination });
      const url = mode === "compare"
        ? "/api/ground/compare?" + params
        : "/api/ground/search?" + params + "&mode=" + mode + "&sort=" + sort;
      try {
        const res = await fetch(url);
        const body = await res.json();
        if (!res.ok) throw new Error(body?.detail?.message || "Could not load this route.");
        if (cancelled) return;
        if (mode === "compare") setCompare(body);
        else setGround(body);
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Could not load this route.");
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    load();
    return () => { cancelled = true; };
  }, [mode, origin, destination, sort]);

  const heading = mode === "compare" ? "Compare all" : mode === "bus" ? "Bus" : "Train";

  return (
    <section className="panel ground-panel" id="ground-results">
      <div className="ground-toolbar">
        <div>
          <p className="eyebrow">{heading}</p>
          <h2>{mode === "compare" ? "Cheapest flight, bus and train" : mode === "bus" ? "Bus options" : "Train options"}</h2>
        </div>
        <div className="ground-controls">
          <label>
            <span>From</span>
            <select value={origin} onChange={(e) => setOrigin(e.target.value)} aria-label="Ground origin">
              {CITIES.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}
            </select>
          </label>
          <button type="button" className="ground-swap" aria-label="Swap cities" onClick={() => { setOrigin(destination); setDestination(origin); }}>⇄</button>
          <label>
            <span>To</span>
            <select value={destination} onChange={(e) => setDestination(e.target.value)} aria-label="Ground destination">
              {CITIES.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}
            </select>
          </label>
          {mode !== "compare" && (
            <div className="ground-sort" role="group" aria-label="Sort">
              <button type="button" className={sort === "cheapest" ? "active" : ""} onClick={() => setSort("cheapest")}>Cheapest</button>
              <button type="button" className={sort === "fastest" ? "active" : ""} onClick={() => setSort("fastest")}>Fastest</button>
            </div>
          )}
        </div>
      </div>

      {loading && <p className="ground-note">Loading saved fares…</p>}
      {error && <p className="ground-error" role="alert">{error}</p>}

      {mode !== "compare" && ground && !loading && (
        <>
          <p className="ground-summary">
            {ground.origin_name} → {ground.destination_name} · {ground.count} {mode === "bus" ? "bus" : "train"} option{ground.count === 1 ? "" : "s"}
            {ground.count > 0 && ground.with_fare < ground.count ? " · " + (ground.count - ground.with_fare) + " without a confirmed fare" : ""}
            {" · "}sorted by {ground.sort}
          </p>
          {ground.message && <p className="ground-empty">{ground.message}</p>}
          <div className="ground-grid">
            {ground.services.map((s) => <ServiceCard key={s.id} s={s} route={origin + "-" + destination} />)}
          </div>
          <p className="ground-disclaimer">
            Saved snapshot collected {ground.collected_on}. Fares and times come from published sources and can change. Anything not confirmed shows “{CHECK}”.
          </p>
        </>
      )}

      {mode === "compare" && compare && !loading && (
        <>
          <p className="ground-summary">{compare.origin_name} → {compare.destination_name} · cheapest saved option in each mode</p>
          <div className="compare-grid">
            <CompareCard label="Flight" item={compare.modes.flight} cheapest={compare.cheapest_mode === "flight"} fastest={compare.fastest_mode === "flight"} route={origin + "-" + destination} />
            <CompareCard label="Bus" item={compare.modes.bus} cheapest={compare.cheapest_mode === "bus"} fastest={compare.fastest_mode === "bus"} route={origin + "-" + destination} />
            <CompareCard label="Train" item={compare.modes.train} cheapest={compare.cheapest_mode === "train"} fastest={compare.fastest_mode === "train"} route={origin + "-" + destination} />
          </div>
          <p className="ground-disclaimer">
            Bus and train snapshot collected {compare.collected_on}. Flight fares are from the newest saved flight snapshot, for departures on or after today.
          </p>
        </>
      )}
    </section>
  );
}
