import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { pkr } from "../format";
import type { SearchResponse } from "../types";

type Props = {
  spread: SearchResponse["airline_spread"];
  premium: SearchResponse["nonstop_premium"];
  route: string;
};

export default function AirlineSpread({ spread, premium, route }: Props) {
  const data = (spread ?? []).map((row) => ({
    airline: row.airline.replace("Pakistan International Airlines", "PIA"),
    min: row.min_pkr,
    median: row.median_pkr,
    max: row.max_pkr,
    duration: row.avg_duration_minutes,
  }));

  return (
    <section className="panel p-5 md:p-6">
      <p className="text-xs tracking-[0.22em] uppercase text-[var(--rose)]">Chart 4 · Carriers</p>
      <h2 className="text-2xl mt-1">Airline fare spread on {route}</h2>
      <p className="muted text-sm mt-1 mb-4">
        Min, median and max PKR for each airline in the current returned set, plus average duration.
      </p>
      <div className="h-[300px]">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data}>
            <CartesianGrid stroke="rgba(143,196,214,0.12)" />
            <XAxis dataKey="airline" stroke="#8aa3ae" />
            <YAxis stroke="#8aa3ae" tickFormatter={(v) => `${Math.round(v / 1000)}k`} />
            <Tooltip
              contentStyle={{ background: "#0d1a24", border: "1px solid rgba(143,196,214,0.2)" }}
              formatter={(value, name) => (name === "duration" ? `${value} min` : pkr(Number(value)))}
            />
            <Legend />
            <Bar dataKey="min" name="Min PKR" fill="#3ee0b0" />
            <Bar dataKey="median" name="Median PKR" fill="#4fd2e8" />
            <Bar dataKey="max" name="Max PKR" fill="#f0b429" />
          </BarChart>
        </ResponsiveContainer>
      </div>
      {premium ? (
        <div className="kpi mt-4 text-sm">
          <strong>Nonstop vs connecting:</strong> cheapest nonstop {pkr(premium.cheapest_nonstop.price_pkr)} (
          {premium.cheapest_nonstop.duration_minutes} min) versus cheapest connecting {pkr(premium.cheapest_connecting.price_pkr)} (
          {premium.cheapest_connecting.duration_minutes} min). Hours saved by nonstop: {premium.hours_saved_by_nonstop}. Fare delta{" "}
          {pkr(premium.fare_delta_pkr)}. PKR per hour saved: {premium.pkr_per_hour_saved ?? "n/a"}.
          <div className="muted mt-1">{premium.note}</div>
        </div>
      ) : (
        <p className="muted text-sm mt-4">No connecting itinerary is present in the current returned set for this corridor and window.</p>
      )}
    </section>
  );
}
