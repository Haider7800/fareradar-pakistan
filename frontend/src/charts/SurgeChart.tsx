import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { airlineColor, pct, pkr } from "../format";
import type { CorridorKpi, SurgeCurve } from "../types";

type Props = {
  curve: SurgeCurve | null;
  corridors: CorridorKpi[];
  selectedRoute: string;
  onSelectRoute: (route: string) => void;
};

export default function SurgeChart({ curve, corridors, selectedRoute, onSelectRoute }: Props) {
  const chartData = [28, 14, 7, 3].map((window) => {
    const row: Record<string, number | string | null> = { window: `${window}d` };
    const point = curve?.series.find((item) => item.days_to_departure === window);
    row.min = point?.observed ? point.min_pkr ?? null : null;
    row.median = point?.observed ? point.median_pkr ?? null : null;
    for (const airline of curve?.airline_series ?? []) {
      const ap = airline.points.find((item) => item.days_to_departure === window);
      row[airline.airline] = ap?.observed ? ap.min_pkr ?? null : null;
    }
    return row;
  });

  const badges = [...corridors]
    .filter((item) => item.min_surge_28_to_7_pct !== null || item.min_surge_28_to_3_pct !== null)
    .sort((a, b) => (b.min_surge_28_to_7_pct ?? -999) - (a.min_surge_28_to_7_pct ?? -999))
    .slice(0, 6);

  return (
    <section className="panel p-5 md:p-6">
      <div className="flex flex-wrap items-end justify-between gap-3 mb-4">
        <div>
          <p className="text-xs tracking-[0.22em] uppercase text-[var(--amber)]">Chart 1 · Signature</p>
          <h2 className="text-2xl mt-1">Advance-booking surge curve</h2>
          <p className="muted text-sm mt-1 max-w-2xl">
            Real PKR fares collected 20 Dec 2026 PKT. Lines show the lowest observed fare as departure approaches
            (28 → 14 → 7 → 3 days). Missing windows are gaps, not interpolated prices.
          </p>
        </div>
        <div className="text-right text-sm">
          <div className="muted">Selected corridor</div>
          <div className="text-lg">{selectedRoute}</div>
        </div>
      </div>

      <div className="flex flex-wrap gap-2 mb-4">
        {badges.map((item) => (
          <button
            key={item.route}
            onClick={() => onSelectRoute(item.route)}
            className={`kpi text-left min-w-[140px] ${item.route === selectedRoute ? "ring-1 ring-[var(--amber)]" : ""}`}
          >
            <div className="text-xs muted">{item.route}</div>
            <div className="text-[var(--amber)] font-semibold">
              {item.min_surge_28_to_7_pct !== null ? `${pct(item.min_surge_28_to_7_pct)} 28→7` : pct(item.min_surge_28_to_3_pct)}
            </div>
            <div className="text-xs muted">
              28→3 {pct(item.min_surge_28_to_3_pct)}
            </div>
          </button>
        ))}
      </div>

      <div className="h-[320px]">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={chartData}>
            <CartesianGrid stroke="rgba(143,196,214,0.12)" />
            <XAxis dataKey="window" stroke="#8aa3ae" />
            <YAxis stroke="#8aa3ae" tickFormatter={(v) => `${Math.round(v / 1000)}k`} />
            <Tooltip
              contentStyle={{ background: "#0d1a24", border: "1px solid rgba(143,196,214,0.2)" }}
              formatter={(value) => pkr(Number(value))}
            />
            <Legend />
            <Line type="monotone" dataKey="min" name="Lowest fare" stroke="#f0b429" strokeWidth={3} dot connectNulls={false} />
            <Line type="monotone" dataKey="median" name="Median fare" stroke="#4fd2e8" strokeWidth={2} dot connectNulls={false} />
            {(curve?.airline_series ?? []).map((airline) => (
              <Line
                key={airline.airline}
                type="monotone"
                dataKey={airline.airline}
                name={`${airline.airline} min`}
                stroke={airlineColor(airline.airline)}
                strokeDasharray="4 4"
                dot={false}
                connectNulls={false}
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
      {curve?.takeaway && (
        <p className="mt-4 text-sm border-l-2 border-[var(--emerald)] pl-3">
          <strong>Best booking window:</strong> {curve.takeaway}
        </p>
      )}
    </section>
  );
}
