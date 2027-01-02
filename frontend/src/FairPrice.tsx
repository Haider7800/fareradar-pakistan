import { useEffect, useRef, useState } from "react";
import type { Airport, Offer } from "./types";

type Verdict = {
  route: string;
  origin: string;
  destination: string;
  airline: string;
  departure_date: string;
  price_paid_pkr: number;
  fair_price_pkr: number;
  difference_pkr: number;
  verdict: "good_deal" | "fair" | "overpriced";
  label: string;
  fair_low_pkr: number;
  fair_high_pkr: number;
  percentile: number;
  interval_coverage_pct?: number | null;
  estimate_note: string;
  notes: string[];
  site_url: string;
};

const SITE = "https://fareradar-pakistan.vercel.app";
const AIRLINES = ["Air Sial", "Airblue", "Fly Jinnah", "Pakistan International Airlines"];

function money(value: number) {
  return "PKR " + Math.round(value).toLocaleString("en-PK");
}

function drawCard(canvas: HTMLCanvasElement, v: Verdict) {
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  canvas.width = 1080;
  canvas.height = 1080;
  ctx.fillStyle = "#061024";
  ctx.fillRect(0, 0, 1080, 1080);
  ctx.fillStyle = "#ccff4d";
  ctx.fillRect(0, 0, 1080, 18);
  ctx.fillStyle = "#ccff4d";
  ctx.font = "700 42px Outfit, sans-serif";
  ctx.fillText("FareRadar Pakistan", 80, 120);
  ctx.fillStyle = "#9fb0cc";
  ctx.font = "500 28px Outfit, sans-serif";
  ctx.fillText("Experimental estimate", 80, 170);

  ctx.fillStyle = "#f4f7fb";
  ctx.font = "700 64px Outfit, sans-serif";
  ctx.fillText(v.origin + "  →  " + v.destination, 80, 290);
  ctx.fillStyle = "#c5d0e4";
  ctx.font = "500 32px Outfit, sans-serif";
  ctx.fillText(v.airline + "  ·  " + v.departure_date, 80, 345);

  ctx.fillStyle = "#0d1d3a";
  ctx.fillRect(80, 400, 920, 150);
  ctx.fillRect(80, 570, 920, 150);
  ctx.fillStyle = "#9fb0cc";
  ctx.font = "500 28px Outfit, sans-serif";
  ctx.fillText("Price paid", 120, 455);
  ctx.fillText("Experimental estimate range", 120, 625);
  ctx.fillStyle = "#f4f7fb";
  ctx.font = "700 52px Outfit, sans-serif";
  ctx.fillText(money(v.price_paid_pkr), 120, 520);
  ctx.fillText(money(v.fair_low_pkr) + " – " + money(v.fair_high_pkr), 120, 690);

  const color = v.verdict === "good_deal" ? "#ccff4d" : v.verdict === "overpriced" ? "#ff8d8d" : "#f0c36a";
  ctx.fillStyle = color;
  ctx.font = "600 30px Outfit, sans-serif";
  wrap(ctx, v.label, 80, 780, 920, 40);

  ctx.fillStyle = "#9fb0cc";
  ctx.font = "500 26px Outfit, sans-serif";
  ctx.fillText("Experimental estimate · measured coverage on later fares: " + (v.interval_coverage_pct ?? "n/a") + "%", 80, 960);
  ctx.fillStyle = "#ccff4d";
  ctx.font = "600 28px Outfit, sans-serif";
  ctx.fillText(SITE.replace("https://", ""), 80, 1010);
}

function wrap(ctx: CanvasRenderingContext2D, text: string, x: number, y: number, maxWidth: number, lineHeight: number) {
  const words = text.split(" ");
  let line = "";
  let top = y;
  for (const word of words) {
    const next = line ? line + " " + word : word;
    if (ctx.measureText(next).width > maxWidth && line) {
      ctx.fillText(line, x, top);
      line = word;
      top += lineHeight;
    } else {
      line = next;
    }
  }
  if (line) ctx.fillText(line, x, top);
}

async function requestVerdict(body: Record<string, unknown>): Promise<Verdict> {
  const response = await fetch("/api/fair-price", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) {
    const detail = data?.detail;
    throw new Error(typeof detail === "string" ? detail : detail?.message || "Could not check this fare.");
  }
  return data as Verdict;
}

export default function FairPrice({ offer, airports }: { offer: Offer | null; airports: Airport[] }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [verdict, setVerdict] = useState<Verdict | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [origin, setOrigin] = useState(offer?.origin || "LHE");
  const [destination, setDestination] = useState(offer?.destination || "KHI");
  const [airline, setAirline] = useState(offer?.airline || "Fly Jinnah");
  const [date, setDate] = useState(offer?.departure_date || "2027-01-03");
  const [price, setPrice] = useState(offer ? String(offer.price_pkr) : "");

  useEffect(() => {
    if (!offer) return;
    setOrigin(offer.origin);
    setDestination(offer.destination);
    setAirline(offer.airline);
    setDate(offer.departure_date);
    setPrice(String(offer.price_pkr));
    requestVerdict({
      origin: offer.origin,
      destination: offer.destination,
      airline: offer.airline,
      departure_date: offer.departure_date,
      price_paid: offer.price_pkr,
      stops: offer.stops,
      duration_minutes: offer.duration_minutes,
      dep_time: offer.dep_time,
    }).then(setVerdict).catch((err) => setError(err.message));
  }, [offer?.offer_id]);

  useEffect(() => {
    if (verdict && canvasRef.current) drawCard(canvasRef.current, verdict);
  }, [verdict]);

  async function onSubmit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      setVerdict(await requestVerdict({
        origin,
        destination,
        airline,
        departure_date: date,
        price_paid: Number(price),
      }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not check this fare.");
    }
  }

  function download() {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const link = document.createElement("a");
    link.download = "fareradar-fair-price.png";
    link.href = canvas.toDataURL("image/png");
    link.click();
  }

  async function shareCard() {
    const canvas = canvasRef.current;
    if (!canvas || !verdict) return;
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"));
    if (blob && navigator.canShare) {
      const file = new File([blob], "fareradar-fair-price.png", { type: "image/png" });
      if (navigator.canShare({ files: [file] })) {
        await navigator.share({ files: [file], title: "FareRadar experimental estimate", text: shareText(verdict) });
        return;
      }
    }
    download();
  }

  const whatsapp = verdict
    ? "https://wa.me/?text=" + encodeURIComponent(shareText(verdict))
    : "#";

  return (
    <section className="panel fair-price" id="fair-price" data-testid="fair-price">
      <p className="eyebrow">Experimental estimate</p>
      <h2>Compare my fare with an experimental estimate</h2>
      <p className="muted text-sm">Compare a price you paid with the model's estimated range for this route. This is an experimental estimate, not a live quote. / Yeh tajurbati andaza hai, live price nahi.</p>
      <form className="fair-form" onSubmit={onSubmit}>
        <label>Route from
          <select aria-label="Fair price origin" value={origin} onChange={(e) => setOrigin(e.target.value)}>
            {airports.map((a) => <option key={a.iata_code} value={a.iata_code}>{a.municipality} ({a.iata_code})</option>)}
          </select>
        </label>
        <label>Route to
          <select aria-label="Fair price destination" value={destination} onChange={(e) => setDestination(e.target.value)}>
            {airports.map((a) => <option key={a.iata_code} value={a.iata_code}>{a.municipality} ({a.iata_code})</option>)}
          </select>
        </label>
        <label>Airline
          <select aria-label="Fair price airline" value={airline} onChange={(e) => setAirline(e.target.value)}>
            {AIRLINES.map((name) => <option key={name}>{name}</option>)}
          </select>
        </label>
        <label>Date
          <input aria-label="Fair price date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
        <label>Price paid (PKR)
          <input aria-label="Price paid" type="number" min={1} value={price} onChange={(e) => setPrice(e.target.value)} required />
        </label>
        <button type="submit" className="secondary-button">Check my fare</button>
      </form>
      {error && <p className="alert" role="alert">{error}</p>}
      {verdict && (
        <div className="fair-result">
          <p className={"fair-verdict is-" + verdict.verdict} data-testid="fair-verdict">{verdict.label}</p>
          <p>Price paid: <strong>{money(verdict.price_paid_pkr)}</strong> · Experimental estimate range: <strong>{money(verdict.fair_low_pkr)} – {money(verdict.fair_high_pkr)}</strong></p>
          <p className="muted text-sm">{verdict.estimate_note}</p>
          {verdict.notes.map((note) => <p key={note} className="muted text-sm">{note}</p>)}
          <canvas ref={canvasRef} className="fair-canvas" width={1080} height={1080} aria-label="Experimental estimate share card" />
          <div className="fair-actions">
            <button type="button" className="secondary-button" onClick={download}>Download PNG</button>
            <button type="button" className="secondary-button" onClick={shareCard}>Share card</button>
            <a className="secondary-button" href={whatsapp} target="_blank" rel="noopener noreferrer">Share on WhatsApp</a>
          </div>
        </div>
      )}
    </section>
  );
}

function shareText(v: Verdict) {
  return "FareRadar experimental estimate: " + v.origin + " to " + v.destination + " on " + v.airline + ", " + v.departure_date + ". Paid " + money(v.price_paid_pkr) + ". Experimental estimate range " + money(v.fair_low_pkr) + " to " + money(v.fair_high_pkr) + ". " + v.label + " Experimental estimate, not a live quote. " + SITE;
}
