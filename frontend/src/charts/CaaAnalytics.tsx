import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

type Props = { data: any };

const COLORS = ["#3ee0b0", "#4fd2e8", "#f0b429", "#f071a5", "#a78bfa", "#94a3b8", "#fb7185", "#67e8f9"];

export default function CaaAnalytics({ data }: Props) {
  if (!data) {
    return <section className="panel p-6 muted">Loading CAA analytics…</section>;
  }

  const years: string[] = data.airline_traffic.years;
  const airlineChart = years.map((year) => {
    const row: Record<string, string | number | null> = { year };
    for (const series of data.airline_traffic.series) {
      const point = series.points.find((item: any) => item.year === year);
      row[series.airline] = point?.passenger_total ?? null;
    }
    return row;
  });

  const airportChart = years.map((year) => {
    const row: Record<string, string | number | null> = { year };
    for (const series of data.airport_traffic.series) {
      const point = series.points.find((item: any) => item.year === year);
      row[series.airport] = point?.passenger_domestic ?? null;
    }
    return row;
  });

  const movementBars = Object.entries(data.movements.by_airline as Record<string, number>)
    .filter(([name]) => !name.startsWith("other/"))
    .map(([airline, count]) => ({ airline: airline.replace("Pakistan International Airlines", "PIA").replace("AirSial", "Air Sial"), count }));

  return (
    <section className="space-y-5">
      <div className="panel p-5 md:p-6">
        <p className="text-xs tracking-[0.22em] uppercase text-[var(--cyan)]">Chart 6 · CAA 2006–2025</p>
        <h2 className="text-2xl mt-1">Pakistan domestic aviation intelligence</h2>
        <p className="muted text-sm mt-1">
          Official CAA passenger totals, cleaned airport names, and 26,556 domestic movement records from Mar 2024 to Jun 2025.
          These series contain no fares; they contextualise the live snapshot.
        </p>
      </div>

      <div className="panel p-5 md:p-6">
        <h3 className="text-xl mb-3">Domestic passengers by airline, FY2006-07 to FY2023-24</h3>
        <div className="h-[320px]">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={airlineChart}>
              <CartesianGrid stroke="rgba(143,196,214,0.12)" />
              <XAxis dataKey="year" stroke="#8aa3ae" interval={0} angle={-35} textAnchor="end" height={60} tick={{ fontSize: 10 }} />
              <YAxis stroke="#8aa3ae" tickFormatter={(v) => `${Math.round(v / 1_000_000)}m`} />
              <Tooltip contentStyle={{ background: "#0d1a24", border: "1px solid rgba(143,196,214,0.2)" }} />
              <Legend />
              {data.airline_traffic.series.map((series: any, index: number) => (
                <Line key={series.airline} type="monotone" dataKey={series.airline} stroke={COLORS[index % COLORS.length]} dot={false} connectNulls={false} />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
        <p className="muted text-xs mt-2">{data.airline_traffic.source}</p>
      </div>

      <div className="panel p-5 md:p-6">
        <h3 className="text-xl mb-3">Top airport domestic passenger trends</h3>
        <div className="h-[320px]">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={airportChart}>
              <CartesianGrid stroke="rgba(143,196,214,0.12)" />
              <XAxis dataKey="year" stroke="#8aa3ae" interval={0} angle={-35} textAnchor="end" height={60} tick={{ fontSize: 10 }} />
              <YAxis stroke="#8aa3ae" tickFormatter={(v) => `${Math.round(v / 1_000_000)}m`} />
              <Tooltip contentStyle={{ background: "#0d1a24", border: "1px solid rgba(143,196,214,0.2)" }} />
              <Legend />
              {data.airport_traffic.series.map((series: any, index: number) => (
                <Line key={series.airport} type="monotone" dataKey={series.airport} stroke={COLORS[index % COLORS.length]} dot={false} connectNulls={false} />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
        <p className="muted text-xs mt-2">{data.airport_traffic.source}</p>
      </div>

      <div className="panel p-5 md:p-6">
        <h3 className="text-xl mb-3">2024–2025 domestic flight movements by carrier</h3>
        <div className="h-[300px]">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={movementBars}>
              <CartesianGrid stroke="rgba(143,196,214,0.12)" />
              <XAxis dataKey="airline" stroke="#8aa3ae" />
              <YAxis stroke="#8aa3ae" />
              <Tooltip contentStyle={{ background: "#0d1a24", border: "1px solid rgba(143,196,214,0.2)" }} />
              <Bar dataKey="count" name="Movements" fill="#3ee0b0" />
            </BarChart>
          </ResponsiveContainer>
        </div>
        <p className="muted text-xs mt-2">
          {data.movements.provenance} Delay among departed flights with both timestamps: median {data.movements.delay_departed.median_min} min,
          p90 {data.movements.delay_departed.p90_min} min (n={data.movements.delay_departed.n}).
        </p>
      </div>
    </section>
  );
}
