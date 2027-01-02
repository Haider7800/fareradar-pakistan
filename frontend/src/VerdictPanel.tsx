import type { Offer } from "./types";
import { pkr } from "./format";

export type Freshness = {
  source?: string | null;
  fetched_at?: string | null;
  ttl_hours: number;
  freshness_status: "fresh" | "stale" | "snapshot";
  is_stale: boolean;
  age_days: number | null;
  last_verified_label: string;
  freshness_note?: string;
  mode?: string;
  show_stale_banner?: boolean;
  banner?: string | null;
  snapshot_count?: number;
};

type ShortOffer = {
  offer_id: string;
  airline: string;
  airline_short?: string;
  price_pkr: number;
  duration_text?: string;
  duration_minutes: number;
  stops: number;
  dep_time?: string;
  departure_date?: string;
};

export type Verdict = {
  route: string;
  window_days: number | null;
  departure_date: string;
  offer_count: number;
  cheapest: ShortOffer | null;
  fastest: ShortOffer | null;
  best_value: ShortOffer | null;
  best_value_weights?: { price: number; duration: number; stops: number } | null;
  timing: {
    decision: "book_now" | "wait" | "no_clear_signal" | "not_enough_data";
    label: string;
    reason: string;
    change_pct: number | null;
    caveat: string;
    method: string;
  };
  freshness?: Freshness | null;
};

export function FreshnessBadge({ offer }: { offer: Offer }) {
  const label = offer.last_verified_label;
  if (!label) return null;
  const status = offer.freshness_status ?? "snapshot";
  return (
    <span className={"fresh-badge is-" + status} title={offer.freshness_note ?? undefined} data-testid="freshness-badge">
      {label}
      {status === "snapshot" ? " · saved snapshot" : status === "stale" ? " · stale" : " · live"}
    </span>
  );
}

export function StaleBanner({ freshness }: { freshness?: Freshness | null }) {
  if (!freshness?.show_stale_banner || !freshness.banner) return null;
  return (
    <div className="stale-banner" role="status" data-testid="stale-banner">
      <strong>{freshness.freshness_status === "snapshot" ? "Saved data" : "Stale data"}:</strong> {freshness.banner}
    </div>
  );
}

function Card({ title, offer, note, tone }: { title: string; offer: ShortOffer | null; note: string; tone: string }) {
  return (
    <div className={"verdict-card tone-" + tone}>
      <p className="verdict-title">{title}</p>
      {offer ? (
        <>
          <p className="verdict-price">{pkr(offer.price_pkr)}</p>
          <p className="verdict-sub">{offer.airline_short || offer.airline}</p>
          <p className="verdict-sub muted">
            {offer.dep_time ? offer.dep_time + " · " : ""}{offer.duration_text} · {offer.stops === 0 ? "Nonstop" : offer.stops + " stop(s)"}
          </p>
        </>
      ) : (
        <p className="verdict-sub muted">No fare</p>
      )}
      <p className="verdict-note muted">{note}</p>
    </div>
  );
}

export default function VerdictPanel({ verdict }: { verdict?: Verdict | null }) {
  if (!verdict) return null;
  const t = verdict.timing;
  const w = verdict.best_value_weights;
  return (
    <section className="panel verdict-panel" id="verdict" aria-labelledby="verdict-heading" data-testid="verdict-panel">
      <div className="section-head">
        <div>
          <p className="eyebrow">Verdict</p>
          <h2 id="verdict-heading">Your answer at a glance</h2>
        </div>
        <span className="muted text-sm">{verdict.route} · {verdict.departure_date} · {verdict.offer_count} fares</span>
      </div>
      <StaleBanner freshness={verdict.freshness} />
      <div className="verdict-grid">
        <Card title="Cheapest" offer={verdict.cheapest} note="Lowest returned fare" tone="lime" />
        <Card title="Fastest" offer={verdict.fastest} note="Shortest flight time" tone="cyan" />
        <Card
          title="Best value"
          offer={verdict.best_value}
          note={w ? "Price " + Math.round(w.price * 100) + "% · time " + Math.round(w.duration * 100) + "% · stops " + Math.round(w.stops * 100) + "%" : "Weighted price, time and stops"}
          tone="amber"
        />
        <div className={"verdict-card timing is-" + t.decision} data-testid="book-or-wait">
          <p className="verdict-title">Book now or wait?</p>
          <p className="verdict-price timing-label">{t.label}</p>
          <p className="verdict-sub">{t.reason}</p>
          <p className="verdict-note muted">{t.caveat}</p>
        </div>
      </div>
      <p className="muted text-xs mt-3">
        <a className="underline text-[var(--cyan)]" href="#why-details">See why: charts and details below</a>
      </p>
    </section>
  );
}
