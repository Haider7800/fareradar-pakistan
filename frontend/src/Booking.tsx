import { useState } from "react";
import { pkr } from "./format";
import type { Airport, BookingInfo, Offer } from "./types";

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

export function BuyTicket({ offer, compact = false }: { offer: Offer; compact?: boolean }) {
  const booking = bookingInfo(offer);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const postOption = booking.direct_options?.[0]?.post_data ? booking.direct_options[0] : null;

  async function onClick(event: React.MouseEvent<HTMLAnchorElement>) {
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
          className="inline-block whitespace-nowrap rounded-xl bg-[var(--emerald)] text-[#062018] font-semibold px-4 py-2 no-underline hover:opacity-90"
        >
          {busy ? "Opening…" : "Buy ticket"}
        </a>
        <a
          href={booking.google_flights_url}
          target="_blank"
          rel="noopener noreferrer"
          data-testid="google-flights-link"
          className="whitespace-nowrap text-xs text-[var(--cyan)] underline self-center"
        >
          Google Flights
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
    </div>
  );
}

export function LowestFareCard({ offer, airports }: { offer: Offer; airports: Airport[] }) {
  const booking = bookingInfo(offer);
  const city = (code: string) => {
    const airport = airports.find((a) => a.iata_code === code);
    return airport ? `${airport.municipality} (${code})` : code;
  };
  return (
    <section
      id="lowest-fare-card"
      className="panel p-5 md:p-6"
      style={{ borderColor: "var(--emerald)", boxShadow: "0 0 0 1px var(--emerald)" }}
    >
      <div className="flex flex-wrap items-center justify-between gap-5">
        <div className="space-y-2">
          <p className="text-xs tracking-[0.22em] uppercase text-[var(--emerald)]">Lowest fare</p>
          <div className="text-4xl font-semibold">{pkr(offer.price_pkr)}</div>
          <h2 className="text-xl">{offer.airline}</h2>
          <p>{city(offer.origin)} → {city(offer.destination)}</p>
          <p className="text-sm">
            {offer.departure_date} · Departure {offer.dep_time || "—"} · Arrival {offer.arr_time || "—"} ·{" "}
            {offer.stops === 0 ? "Nonstop" : `${offer.stops} stop${offer.stops === 1 ? "" : "s"}`}
          </p>
          <p className="text-sm text-[var(--amber)]">{booking.price_label}</p>
          {booking.past_departure && booking.upcoming_url && (
            <p className="text-sm muted">
              This saved flight date has passed.{" "}
              <a className="underline text-[var(--cyan)]" href={booking.upcoming_url} target="_blank" rel="noopener noreferrer">
                Find flights on {booking.upcoming_date}
              </a>
              {" "}or choose another date on the booking site.
            </p>
          )}
        </div>
        <BuyTicket offer={offer} />
      </div>
      <p className="text-xs muted mt-4">
        Buy ticket opens the booking website in a new tab. Choose your flight, pay there, and receive your ticket from that site.
        FareRadar does not take payments.
      </p>
    </section>
  );
}
