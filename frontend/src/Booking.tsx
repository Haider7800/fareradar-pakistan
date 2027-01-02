import { FogBadge } from "./FogRisk";
import { useState } from "react";
import { pkr } from "./format";
import type { Airport, BookingInfo, Offer } from "./types";
import { trackClickout } from "./clickout";
import { BAGGAGE_RULES, baggageFor } from "./baggage";
import type { Badge } from "./App";
import { FreshnessBadge } from "./VerdictPanel";

export function pakistanDate(offset = 0): string {
  const d = new Date(Date.now() + 5 * 60 * 60 * 1000);
  d.setUTCDate(d.getUTCDate() + offset);
  return d.toISOString().slice(0, 10);
}

const SNAPSHOT_DATES: Record<number, string> = {
  3: "2026-12-23",
  7: "2026-12-27",
  14: "2027-01-03",
  28: "2027-01-17",
};

export function initialBookingWindow(): number {
  const today = pakistanDate();
  return [7, 14, 28, 3].find((days) => SNAPSHOT_DATES[days] >= today) ?? 7;
}

function httpsOnly(value: unknown): value is string {
  if (typeof value !== "string") return false;
  try {
    return new URL(value).protocol === "https:";
  } catch {
    return false;
  }
}

export function cheapestOffer(offers: Offer[]): Offer | null {
  const valid = offers.filter((o) => typeof o.price_pkr === "number" && Number.isFinite(o.price_pkr));
  if (!valid.length) return null;
  return [...valid].sort(
    (a, b) =>
      a.price_pkr - b.price_pkr ||
      (a.duration_minutes || 1000000) - (b.duration_minutes || 1000000) ||
      (a.offer_id < b.offer_id ? -1 : a.offer_id > b.offer_id ? 1 : 0),
  )[0];
}

function bookingInfo(offer: Offer): BookingInfo {
  if (offer.booking) return offer.booking;
  const q = encodeURIComponent(`Flights from ${offer.origin} to ${offer.destination} on ${offer.departure_date}`);
  const url = `https://www.google.com/travel/flights?q=${q}`;
  return {
    url,
    kind: "google_flights",
    google_flights_url: url,
    airline: null,
    lookup_url: null,
    price_label: `Snapshot price from ${offer.retrieved_at.slice(0, 10)}, the live price may differ.`,
  };
}

function navigate(tab: Window | null, url: string, fallback: string) {
  const target = httpsOnly(url) ? url : fallback;
  if (tab && !tab.closed) tab.location.replace(target);
  else window.open(target, "_blank", "noopener,noreferrer");
}

export function BuyTicket({ offer, compact = false, travellers = 1 }: { offer: Offer; compact?: boolean; travellers?: number }) {
  const booking = bookingInfo(offer);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const postOption = booking.direct_options?.[0]?.post_data ? booking.direct_options[0] : null;
  const exact = booking.kind === "serpapi_booking" && !booking.lookup_url;
  const label = exact ? "Book this flight" : "Search on Google Flights";

  async function onClick(event: React.MouseEvent<HTMLAnchorElement>) {
    trackClickout({
      route: offer.origin + "-" + offer.destination,
      operator: offer.airline,
      price_pkr: offer.price_pkr,
      mode: "flight",
      target_url: booking.url,
      placement: compact ? "fare-card" : "lowest-fare-card",
    });
    if (!booking.lookup_url && !postOption) return;
    event.preventDefault();
    if (busy) return;
    const name = `fareradar-booking-${Date.now()}-${Math.random().toString(36).slice(2)}`;
    const tab = window.open("", name);
    if (tab) tab.opener = null;
    setBusy(true);
    setMessage(null);

    const submit = (url: string, data: string) => {
      if (!httpsOnly(url)) {
        navigate(tab, booking.google_flights_url, booking.google_flights_url);
        return;
      }
      const form = document.createElement("form");
      form.method = "POST";
      form.action = url;
      form.enctype = "application/x-www-form-urlencoded";
      form.target = tab ? name : "_blank";
      form.rel = "noopener";
      for (const [key, value] of new URLSearchParams(data)) {
        const input = document.createElement("input");
        input.type = "hidden";
        input.name = key;
        input.value = value;
        form.appendChild(input);
      }
      document.body.appendChild(form);
      form.submit();
      form.remove();
    };

    try {
      if (booking.lookup_url) {
        const response = await fetch(booking.lookup_url);
        if (!response.ok) throw new Error("Booking lookup failed");
        const body = await response.json();
        if (body.warning) setMessage(body.warning);
        navigate(tab, body.url, booking.google_flights_url);
      } else if (postOption?.post_data) {
        submit(postOption.url, postOption.post_data);
      }
    } catch {
      setMessage("Could not load the live booking link. Google Flights was opened instead.");
      navigate(tab, booking.google_flights_url, booking.google_flights_url);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={compact ? "flex flex-col items-start gap-1 py-2" : "flex flex-col items-start lg:items-end gap-2"}>
      <div className={compact ? "flex flex-col items-start gap-1" : "flex flex-wrap items-center gap-x-5 gap-y-2"}>
        <a
          href={booking.url}
          target="_blank"
          rel="noopener noreferrer"
          onClick={onClick}
          aria-busy={busy}
          data-testid="buy-ticket"
          className="inline-block whitespace-nowrap rounded-xl bg-[var(--emerald)] text-[#071326] font-semibold px-4 py-2 no-underline hover:opacity-90"
        >
          {busy ? "Opening…" : label}
        </a>
        {booking.airline && (
          <a
            href={booking.airline.url}
            target="_blank"
            rel="noopener noreferrer"
            data-testid="airline-link"
            className="whitespace-nowrap text-xs text-[var(--cyan)] underline self-center"
          >
            {booking.airline.name} official site
          </a>
        )}
      </div>
      {message && <span className="text-xs text-[var(--amber)]">{message}</span>}
      <span className="text-xs muted booking-caveat">{exact ? "Opens the seller's booking page" : "Opens Google Flights, an external site,"} for {offer.origin} to {offer.destination} on {offer.departure_date}, {travellers} {travellers === 1 ? "adult" : "adults"}. Set {travellers} {travellers === 1 ? "adult" : "adults"} there. The price there may differ. / Google Flights khulega; wahan price mukhtalif ho sakti hai.</span>
    </div>
  );
}

export function BadgeList({ badges }: { badges?: Badge[] }) {
  if (!badges?.length) return null;
  return (
    <div className="badge-list">
      {badges.map((b) => (
        <span key={b.kind} className={"fare-badge is-" + b.kind.split(" ")[0].toLowerCase()} data-testid="fare-badge">
          <strong>{b.kind}</strong> · {b.reason}
        </span>
      ))}
    </div>
  );
}

export function BagLine({ offer, travellers, bagMode }: { offer: Offer; travellers: number; bagMode: "hand" | "suitcase" }) {
  if (bagMode === "hand") {
    return <div className="bag-line muted text-xs" data-testid="bag-line">Hand carry only. Total {pkr(offer.price_pkr * travellers)}.</div>;
  }
  const rule = baggageFor(offer.airline);
  return (
    <div className="bag-line muted text-xs" data-testid="bag-line">
      With a 20 kg suitcase (estimate): bag fee Not confirmed, check with seller. Estimated total: from {pkr(offer.price_pkr * travellers)} plus the bag fee.
      {rule ? <> {rule.text} <a href={rule.url} target="_blank" rel="noopener noreferrer" className="underline">{rule.name} baggage rules</a></> : null}
    </div>
  );
}

export function LowestFareCard({ offer, airports, travellers = 1, bagMode = "hand", badges }: { offer: Offer; airports: Airport[]; travellers?: number; bagMode?: "hand" | "suitcase"; badges?: Record<string, Badge[]> }) {
  const booking = bookingInfo(offer);
  const city = (code: string) => airports.find((a) => a.iata_code === code)?.municipality ?? code;
  return (
    <section id="lowest-fare-card" className="panel lowest-card">
      <div className="lowest-main">
        <div className="lowest-airline">
          <span className="lime-badge">✦ Lowest fare</span>
          <BadgeList badges={badges?.[offer.offer_id]} />
          <div className="airline-line">
            <span className="airline-avatar" aria-hidden="true">{airlineInitials(offer)}</span>
            <h2>{offer.airline}</h2>
          </div>
          <p className="muted text-sm">{offer.departure_date} · One way · Economy</p>
        </div>
        <div className="flight-path lowest-flight">
          <div><strong>{offer.dep_time || "—"}</strong><span>{city(offer.origin)} ({offer.origin})</span></div>
          <div className="flight-connector">
            <span>{offer.duration_text}</span>
            <i aria-hidden="true"><PlaneIcon /></i>
            <span>{offer.stops === 0 ? "Nonstop" : `${offer.stops} stop${offer.stops === 1 ? "" : "s"}`}</span>
          </div>
          <div><strong>{offer.arr_time || "—"}</strong><span>{city(offer.destination)} ({offer.destination})</span></div>
        </div>
        <div className="lowest-purchase">
          <div>
            <div className="lowest-price">{pkr(offer.price_pkr * travellers)}</div>
            <div className="muted text-xs">{travellers > 1 ? "total for " + travellers + " travellers · " + pkr(offer.price_pkr) + " per person" : "1 traveller · taxes included as shown by the source"}</div>
            <BagLine offer={offer} travellers={travellers} bagMode={bagMode} />
          </div>
          <BuyTicket offer={offer} travellers={travellers} />
        </div>
      </div>
      {booking.past_departure && booking.upcoming_url && (
        <p className="text-sm muted mt-4">
          This saved flight date has passed.{" "}
          <a className="underline text-[var(--cyan)]" href={booking.upcoming_url} target="_blank" rel="noopener noreferrer">
            Find flights on {booking.upcoming_date}
          </a>
          {" "}or choose another date on the booking site.
        </p>
      )}
      <div className="card-footnote">
        <span className="notice-text">{booking.price_label}</span>
        <FreshnessBadge offer={offer} />
        <span>Book and pay on the booking website, which opens in a new tab. FareRadar does not take payments.</span>
      </div>
    </section>
  );
}

export function PlaneIcon() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor" aria-hidden="true">
      <path d="M21.5 11.2 14 9.6 9.6 3.2c-.3-.4-.9-.5-1.3-.2l-.6.5c-.3.2-.4.6-.3 1l2.7 6.2-4.7.5-2.3-2.1c-.3-.2-.6-.2-.9 0l-.5.4c-.3.2-.3.6-.1.9l2.2 2.6-2.2 2.6c-.2.3-.2.7.1.9l.5.4c.3.2.6.2.9 0l2.3-2.1 4.7.5-2.7 6.2c-.1.4 0 .8.3 1l.6.5c.4.3 1 .2 1.3-.2L14 14.4l7.5-1.6c.9-.2 1.5-.4 1.5-.8s-.6-.6-1.5-.8Z" />
    </svg>
  );
}

export function airlineInitials(offer: Offer): string {
  const known: Record<string, string> = {
    "Pakistan International Airlines": "PIA", Airblue: "PA", "Air Sial": "AS",
    AirSial: "AS", "Fly Jinnah": "FJ", SereneAir: "SA", "Serene Air": "SA",
  };
  if (known[offer.airline]) return known[offer.airline];
  const name = offer.airline_short || offer.airline;
  if (name.length <= 4) return name.toUpperCase();
  const words = name.replace(/([a-z])([A-Z])/g, "$1 $2").split(/\s+/);
  return words.length > 1 ? (words[0][0] + words[1][0]).toUpperCase() : name.slice(0, 2).toUpperCase();
}

export function FareCard({ offer, isLowest, travellers, bagMode = "hand", badges }: { offer: Offer; isLowest: boolean; travellers: number; bagMode?: "hand" | "suitcase"; badges?: Badge[] }) {
  return (
    <article className={`fare-card ${isLowest ? "is-lowest" : ""}`}>
      <div className="fare-card-top">
        <div className="airline-line">
          <span className="airline-avatar" aria-hidden="true">{airlineInitials(offer)}</span>
          <div><h3>{offer.airline}</h3><span className="muted text-xs">{offer.departure_date}</span></div>
        </div>
      </div>
      <BadgeList badges={badges} />
      <div className="flight-path">
        <div><strong>{offer.dep_time || "—"}</strong><span>{offer.origin}</span></div>
        <div className="flight-connector">
          <span>{offer.duration_text}</span>
          <i aria-hidden="true"><PlaneIcon /></i>
          <span>{offer.stops === 0 ? "Nonstop" : `${offer.stops} stop${offer.stops === 1 ? "" : "s"}`}</span>
        </div>
        <div><strong>{offer.arr_time || "—"}</strong><span>{offer.destination}</span></div>
      </div>
      {offer.layover_info && <p className="muted text-xs">Layover: {offer.layover_info}</p>}
      <FogBadge risk={offer.fog_risk} />
      <div className="fare-card-bottom">
        <div>
          <div className="fare-card-price">{pkr(offer.price_pkr * travellers)}</div>
          <div className="muted text-xs">
            {travellers > 1 ? `Total for ${travellers} travellers · ${pkr(offer.price_pkr)} per person` : "1 traveller · Economy"}
          </div>
          <div className="card-details muted text-xs">
            Flight number: Not confirmed, check with seller<br />
            Baggage: Not confirmed, check with seller<br />
            Refund/change: Not confirmed, check with seller
          </div>
          <BagLine offer={offer} travellers={travellers} bagMode={bagMode} />
        </div>
        <BuyTicket offer={offer} compact travellers={travellers} />
      </div>
      <p className="fare-card-note">{bookingInfo(offer).price_label}</p>
      <FreshnessBadge offer={offer} />
    </article>
  );
}
