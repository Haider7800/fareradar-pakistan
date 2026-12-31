import { pkr } from "../format";
import type { Distribution, Offer } from "../types";

type Props = {
  distribution: Distribution | null | undefined;
  pick: Offer | null | undefined;
  band: string | null | undefined;
};

export default function DealRadar({ distribution, pick, band }: Props) {
  if (!distribution || !pick) {
    return (
      <section className="panel p-5 md:p-6">
        <p className="text-xs tracking-[0.22em] uppercase text-[var(--amber)]">Chart 5 · Deal Radar</p>
        <h2 className="text-2xl mt-1">Price-band gauge</h2>
        <p className="muted text-sm mt-3">Run a search to place the recommended fare inside the observed distribution.</p>
      </section>
    );
  }

  const span = Math.max(1, distribution.max - distribution.min);
  const pos = ((pick.price_pkr - distribution.min) / span) * 100;
  const marks = [
    ["Min", distribution.min],
    ["25th", distribution.p25],
    ["Median", distribution.median],
    ["75th", distribution.p75],
    ["Max", distribution.max],
  ] as const;

  return (
    <section className="panel p-5 md:p-6">
      <p className="text-xs tracking-[0.22em] uppercase text-[var(--amber)]">Chart 5 · Deal Radar</p>
      <h2 className="text-2xl mt-1">Where the recommended fare sits</h2>
      <p className="muted text-sm mt-1 mb-5">
        Observed distribution of the current returned set. Band label: <strong className="text-[var(--text)]">{band ?? "—"}</strong>.
      </p>
      <div className="relative h-16 rounded-full overflow-hidden border border-[var(--line)] bg-[#071429]">
        <div className="absolute inset-y-0 left-0 w-1/4 bg-[rgba(62,224,176,0.35)]" />
        <div className="absolute inset-y-0 left-1/4 w-2/4 bg-[rgba(79,210,232,0.28)]" />
        <div className="absolute inset-y-0 right-0 w-1/4 bg-[rgba(240,180,41,0.32)]" />
        <div
          className="absolute top-0 bottom-0 w-3 rounded-full bg-white shadow-[0_0_0_2px_#061024]"
          style={{ left: `calc(${Math.min(100, Math.max(0, pos))}% - 6px)` }}
        />
      </div>
      <div className="flex justify-between text-xs muted mt-2">
        <span>Low</span>
        <span>Typical</span>
        <span>High</span>
      </div>
      <div className="grid grid-cols-2 md:grid-cols-5 gap-2 mt-4">
        {marks.map(([label, value]) => (
          <div key={label} className="kpi">
            <div className="text-xs muted">{label}</div>
            <div>{pkr(value)}</div>
          </div>
        ))}
      </div>
      <p className="text-sm mt-4">
        Recommended fare {pkr(pick.price_pkr)} on {pick.airline}, {pick.stops} stop(s), {pick.duration_text}, departing{" "}
        {pick.departure_date} {pick.dep_time}. Source: {pick.source_label}. Retrieved {pick.retrieved_at}.
      </p>
    </section>
  );
}
