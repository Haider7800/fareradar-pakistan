import {
  CartesianGrid,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";
import { airlineColor, pkr } from "../format";
import type { Offer } from "../types";

type Props = {
  offers: Offer[];
  pickId?: string | null;
  weights: { price: number; duration: number; stops: number };
  hourlyRate: number;
  onWeights: (next: { price: number; duration: number; stops: number }) => void;
  onHourlyRate: (value: number) => void;
};

export default function ParetoChart({ offers, pickId, weights, hourlyRate, onWeights, onHourlyRate }: Props) {
  const airlines = [...new Set(offers.map((offer) => offer.airline))];
  const frontier = offers
    .filter((offer) => offer.pareto_optimal)
    .sort((a, b) => a.duration_minutes - b.duration_minutes);

  return (
    <section className="panel p-5 md:p-6">
      <p className="text-xs tracking-[0.22em] uppercase text-[var(--cyan)]">Chart 2 · Sweet spot</p>
      <h2 className="text-2xl mt-1">Pareto frontier: price vs duration</h2>
      <p className="muted text-sm mt-1 mb-4">
        Each point is a returned flight. Colour is airline, size grows with stops. The amber path is the Pareto-optimal set.
        Sliders re-rank Best Value immediately and move the agent pick.
      </p>

      <div className="grid md:grid-cols-4 gap-3 mb-4">
        {(["price", "duration", "stops"] as const).map((key) => (
          <label key={key} className="kpi text-sm">
            <div className="flex justify-between">
              <span className="capitalize">{key}</span>
              <span>{weights[key].toFixed(2)}</span>
            </div>
            <input
              type="range"
              min={0}
              max={100}
              value={Math.round(weights[key] * 100)}
              onChange={(event) => onWeights({ ...weights, [key]: Number(event.target.value) / 100 })}
              className="w-full mt-2"
            />
          </label>
        ))}
        <label className="kpi text-sm">
          <div className="flex justify-between">
            <span>Value of time</span>
            <span>{pkr(hourlyRate)}/hr</span>
          </div>
          <input
            type="range"
            min={0}
            max={8000}
            step={100}
            value={hourlyRate}
            onChange={(event) => onHourlyRate(Number(event.target.value))}
            className="w-full mt-2"
          />
        </label>
      </div>

      <div className="h-[340px]">
        <ResponsiveContainer width="100%" height="100%">
          <ScatterChart>
            <CartesianGrid stroke="rgba(143,196,214,0.12)" />
            <XAxis type="number" dataKey="duration_minutes" name="Duration" unit=" min" stroke="#b0bed6" />
            <YAxis type="number" dataKey="price_pkr" name="Fare" stroke="#b0bed6" tickFormatter={(v) => `${Math.round(v / 1000)}k`} />
            <ZAxis type="number" dataKey="stops" range={[60, 220]} />
            <Tooltip
              cursor={{ strokeDasharray: "3 3" }}
              contentStyle={{ background: "#0b1933", border: "1px solid rgba(143,196,214,0.2)" }}
              formatter={(value, name) => (name === "price_pkr" ? pkr(Number(value)) : String(value))}
            />
            {airlines.map((airline) => (
              <Scatter
                key={airline}
                name={airline}
                data={offers.filter((offer) => offer.airline === airline)}
                fill={airlineColor(airline)}
              />
            ))}
            <Scatter name="Pareto frontier" data={frontier} fill="#ffc27d" line={{ stroke: "#ffc27d", strokeWidth: 2 }} shape="diamond" />
            <Scatter
              name="Agent pick"
              data={offers.filter((offer) => offer.offer_id === pickId)}
              fill="#ffffff"
              shape="star"
            />
          </ScatterChart>
        </ResponsiveContainer>
      </div>
    </section>
  );
}
