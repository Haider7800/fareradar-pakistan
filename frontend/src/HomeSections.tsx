import { useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis, LabelList } from "recharts";
import { fetchFareHistory } from "./api";
import { pkr } from "./format";
import { pakistanDate } from "./Booking";
import type { Offer } from "./types";

export const SNAPSHOT_DATES: { days: number; date: string }[] = [
  { days: 3, date: "2026-12-23" },
  { days: 7, date: "2026-12-27" },
  { days: 14, date: "2027-01-03" },
  { days: 28, date: "2027-01-17" },
];

export function shortDate(value: string): string {
  return new Date(value + "T12:00:00Z").toLocaleDateString("en-GB", {
    weekday: "short", day: "numeric", month: "short", timeZone: "UTC",
  });
}

type Props = {
  origin: string;
  destination: string;
  windowDays: number;
  loading: boolean;
  onSelect: (days: number) => void;
};

export function FareCalendar({ origin, destination, windowDays, loading, onSelect }: Props) {
  const [data, setData] = useState<{ route: string; offers: Offer[]; windows?: { days: number; date: string }[] } | null>(null);
  const [failed, setFailed] = useState(false);
  const [allDays, setAllDays] = useState(false);
  const route = origin + "-" + destination;

  useEffect(() => {
    const controller = new AbortController();
    setFailed(false);
    fetch("/api/fares/snapshot?route=" + encodeURIComponent(route), { signal: controller.signal })
      .then((r) => {
        if (!r.ok) throw new Error("Snapshot unavailable");
        return r.json();
      })
      .then((body) => setData({ route, offers: body.offers ?? [], windows: body.windows ?? [] }))
      .catch((err) => {
        if (err.name !== "AbortError") {
          setFailed(true);
          setData({ route, offers: [] });
        }
      });
    return () => controller.abort();
  }, [route]);

  const ready = data?.route === route;
  const savedDates = ready && data?.windows?.length ? [...data.windows].sort((a, b) => a.date.localeCompare(b.date)) : SNAPSHOT_DATES;
  const days = useMemo(() => {
    const byDate = new Map<string, { price: number; count: number }>();
    if (ready && data) {
      for (const o of data.offers) {
        if (typeof o.price_pkr !== "number") continue;
        const old = byDate.get(o.departure_date);
        byDate.set(o.departure_date, {
          price: old ? Math.min(old.price, o.price_pkr) : o.price_pkr,
          count: old ? old.count + 1 : 1,
        });
      }
    }
    const dates: string[] = [];
    if (allDays) {
      const start = new Date(savedDates[0].date + "T00:00:00Z");
      const end = new Date(savedDates[savedDates.length - 1].date + "T00:00:00Z");
      for (const d = start; d <= end; d.setUTCDate(d.getUTCDate() + 1)) dates.push(d.toISOString().slice(0, 10));
    } else {
      dates.push(...savedDates.map((d) => d.date));
    }
    return dates.map((date) => ({
      date,
      window: savedDates.find((d) => d.date === date)?.days,
      price: byDate.get(date)?.price ?? null,
      count: byDate.get(date)?.count ?? 0,
    }));
  }, [data, ready, allDays, savedDates]);

  const prices = days.filter((d) => d.price !== null).map((d) => d.price as number);
  const min = prices.length ? Math.min(...prices) : null;
  const max = prices.length ? Math.max(...prices) : null;
  const today = pakistanDate();

  return (
    <div className="fare-calendar" id="fare-calendar">
      <div className="calendar-head">
        <div>
          <h2>Fare calendar <span>{origin} → {destination}</span></h2>
          <p>Lowest recorded fare per traveller, in PKR</p>
        </div>
        <div className="calendar-actions">
          {ready && min !== null && (
            <span className="calendar-cheapest">
              Cheapest recorded day: <strong>{days.filter((d) => d.price === min).map((d) => shortDate(d.date)).join(", ")}</strong>
            </span>
          )}
          <button type="button" className="text-button" onClick={() => setAllDays((v) => !v)} aria-expanded={allDays}>
            {allDays ? "Recorded dates only" : "Show all days"}
          </button>
        </div>
      </div>
      {failed ? (
        <p className="calendar-note">The fare calendar could not be loaded. Search fares to see results.</p>
      ) : (
        <div className={allDays ? "calendar-days expanded" : "calendar-days"} aria-busy={!ready}>
          {days.map((d) => {
            const selected = d.window === windowDays;
            const cheapest = d.price !== null && d.price === min;
            const height = d.price !== null && max ? Math.max(18, Math.round((d.price / max) * 100)) : 0;
            return (
              <button
                type="button"
                key={d.date}
                className={["calendar-day", selected ? "selected" : "", cheapest ? "cheapest" : "", d.price === null ? "empty" : ""].join(" ")}
                disabled={!ready || loading || d.price === null || d.window === undefined}
                aria-pressed={selected}
                onClick={() => d.window !== undefined && onSelect(d.window)}
                title={d.price !== null ? shortDate(d.date) + ": " + pkr(d.price) + " from " + d.count + " recorded fares" : shortDate(d.date) + ": no data"}
              >
                <span className="day-date">
                  <span>{shortDate(d.date)}</span>
                  {d.date < today && <small>Past date</small>}
                </span>
                <span className="day-track" aria-hidden="true"><span style={{ width: height + "%" }} /></span>
                <span className="day-price">
                  <strong>{!ready ? "Loading…" : d.price !== null ? pkr(d.price) : "No data"}</strong>
                  <small>{cheapest ? "Cheapest day" : selected && d.price !== null ? "Selected" : d.price !== null ? d.count + " fares" : ""}</small>
                </span>
              </button>
            );
          })}
        </div>
      )}
      {ready && !failed && prices.length === 0 && (
        <p className="calendar-note">No saved fares for this route. Try another route or check the airline's website.</p>
      )}
      <p className="calendar-note">Saved prices from the newest saved snapshot. Other dates have no data. The live price may differ.</p>
    </div>
  );
}

export function HistoryPreview({ onOpen }: { onOpen: () => void }) {
  const [history, setHistory] = useState<any>(null);
  useEffect(() => {
    fetchFareHistory("calendar").then(setHistory).catch(() => setHistory(null));
  }, []);
  if (!history?.years?.length) return null;
  const years = history.years;
  const low = history.lowest_year?.period;
  const high = history.highest_year?.period;
  return (
    <section className="panel p-5 md:p-6 history-preview">
      <div className="section-head">
        <div>
          <p className="eyebrow">Over the years</p>
          <h2>Air fare history in Pakistan</h2>
          <p className="muted text-sm mt-1">PBS national-average economy air fare, PKR per person per km. Not a route ticket price.</p>
        </div>
        <button type="button" className="secondary-button" onClick={onOpen}>View history &amp; model →</button>
      </div>
      <div className="history-preview-chart">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={years} margin={{ top: 24, right: 8, left: -12, bottom: 0 }}>
            <CartesianGrid stroke="rgba(180,196,230,0.12)" vertical={false} />
            <XAxis dataKey="period" stroke="#b0bed6" tickLine={false} axisLine={false} />
            <YAxis stroke="#b0bed6" tickLine={false} axisLine={false} />
            <Tooltip
              cursor={{ fill: "rgba(255,255,255,0.04)" }}
              contentStyle={{ background: "#0b1933", border: "1px solid #304369", borderRadius: 12, color: "#f2f6ff" }}
              itemStyle={{ color: "#f2f6ff" }}
              formatter={(v: any) => [Number(v).toFixed(2) + " PKR/km", "Average"]}
            />
            <Bar dataKey="mean_airfare_pkr_per_km" radius={[10, 10, 4, 4]} maxBarSize={72} isAnimationActive={false}>
              <LabelList dataKey="mean_airfare_pkr_per_km" position="top" fill="#f2f6ff" formatter={(v: any) => Number(v).toFixed(2)} />
              {years.map((y: any) => (
                <Cell key={y.period} fill={y.period === low ? "#ccff4d" : y.period === high ? "#ffb86b" : "#6684b8"} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <div className="preview-legend">
        <span><i style={{ background: "#ccff4d" }} /> Lowest: {low}</span>
        <span><i style={{ background: "#ffb86b" }} /> Highest: {high}</span>
        <span className="muted">Averages use the months available in each year.</span>
      </div>
    </section>
  );
}
