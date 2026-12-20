import { useMemo } from "react";
import type { Airport, CorridorKpi } from "../types";
import { pct, pkr } from "../format";

const OUTLINE: [number, number][] = [
  [75.158028, 37.133031], [75.896897, 36.666806], [76.192848, 35.898403], [77.837451, 35.49401],
  [76.871722, 34.653544], [75.757061, 34.504923], [74.240203, 34.748887], [73.749948, 34.317699],
  [74.104294, 33.441473], [74.451559, 32.7649], [75.258642, 32.271105], [74.405929, 31.692639],
  [74.42138, 30.979815], [73.450638, 29.976413], [72.823752, 28.961592], [71.777666, 27.91318],
  [70.616496, 27.989196], [69.514393, 26.940966], [70.168927, 26.491872], [70.282873, 25.722229],
  [70.844699, 25.215102], [71.04324, 24.356524], [68.842599, 24.359134], [68.176645, 23.691965],
  [67.443667, 23.944844], [67.145442, 24.663611], [66.372828, 25.425141], [64.530408, 25.237039],
  [62.905701, 25.218409], [61.497363, 25.078237], [61.874187, 26.239975], [63.316632, 26.756532],
  [63.233898, 27.217047], [62.755426, 27.378923], [62.72783, 28.259645], [61.771868, 28.699334],
  [61.369309, 29.303276], [60.874248, 29.829239], [62.549857, 29.318572], [63.550261, 29.468331],
  [64.148002, 29.340819], [64.350419, 29.560031], [65.046862, 29.472181], [66.346473, 29.887943],
  [66.381458, 30.738899], [66.938891, 31.304911], [67.683394, 31.303154], [67.792689, 31.58293],
  [68.556932, 31.71331], [68.926677, 31.620189], [69.317764, 31.901412], [69.262522, 32.501944],
  [69.687147, 33.105499], [70.323594, 33.358533], [69.930543, 34.02012], [70.881803, 33.988856],
  [71.156773, 34.348911], [71.115019, 34.733126], [71.613076, 35.153203], [71.498768, 35.650563],
  [71.262348, 36.074388], [71.846292, 36.509942], [72.920025, 36.720007], [74.067552, 36.836176],
  [74.575893, 37.020841], [75.158028, 37.133031],
];

const WIDTH = 640;
const HEIGHT = 720;
const LON0 = 60.4;
const LON1 = 78.2;
const LAT0 = 23.4;
const LAT1 = 37.4;

function project(lon: number, lat: number): [number, number] {
  const x = ((lon - LON0) / (LON1 - LON0)) * WIDTH;
  const y = ((LAT1 - lat) / (LAT1 - LAT0)) * HEIGHT;
  return [x, y];
}

function greatCircle(a: Airport, b: Airport, steps = 24): string {
  const toRad = (d: number) => (d * Math.PI) / 180;
  const toDeg = (r: number) => (r * 180) / Math.PI;
  const lat1 = toRad(a.latitude);
  const lon1 = toRad(a.longitude);
  const lat2 = toRad(b.latitude);
  const lon2 = toRad(b.longitude);
  const d =
    2 *
    Math.asin(
      Math.sqrt(
        Math.sin((lat2 - lat1) / 2) ** 2 + Math.cos(lat1) * Math.cos(lat2) * Math.sin((lon2 - lon1) / 2) ** 2,
      ),
    );
  const points: string[] = [];
  for (let i = 0; i <= steps; i += 1) {
    const f = i / steps;
    const A = Math.sin((1 - f) * d) / Math.sin(d || 1e-9);
    const B = Math.sin(f * d) / Math.sin(d || 1e-9);
    const x = A * Math.cos(lat1) * Math.cos(lon1) + B * Math.cos(lat2) * Math.cos(lon2);
    const y = A * Math.cos(lat1) * Math.sin(lon1) + B * Math.cos(lat2) * Math.sin(lon2);
    const z = A * Math.sin(lat1) + B * Math.sin(lat2);
    const lat = Math.atan2(z, Math.sqrt(x * x + y * y));
    const lon = Math.atan2(y, x);
    const [px, py] = project(toDeg(lon), toDeg(lat));
    points.push(`${px},${py}`);
  }
  return points.join(" ");
}

function surgeColor(value: number | null | undefined): string {
  if (value === null || value === undefined) return "#4fd2e8";
  if (value >= 50) return "#f0b429";
  if (value >= 25) return "#f071a5";
  if (value >= 0) return "#3ee0b0";
  return "#4fd2e8";
}

type Props = {
  airports: Airport[];
  corridors: CorridorKpi[];
  selectedRoute: string;
  onSelectRoute: (route: string) => void;
  onSelectAirport: (iata: string) => void;
};

export default function PakistanMap({ airports, corridors, selectedRoute, onSelectRoute, onSelectAirport }: Props) {
  const path = useMemo(() => OUTLINE.map(([lon, lat]) => project(lon, lat).join(",")).join(" "), []);
  const byIata = useMemo(() => Object.fromEntries(airports.map((airport) => [airport.iata_code, airport])), [airports]);

  return (
    <section className="panel p-5 md:p-6">
      <p className="text-xs tracking-[0.22em] uppercase text-[var(--emerald)]">Chart 3 · Network</p>
      <h2 className="text-2xl mt-1">Pakistan domestic aviation map</h2>
      <p className="muted text-sm mt-1 mb-4">
        All 23 scheduled airports from OurAirports, plotted by latitude and longitude. Arcs are the 10 live-fare corridors,
        coloured by 28→7 day lowest-fare surge. Click a route or airport to filter the dashboard.
      </p>
      <div className="grid lg:grid-cols-[1.2fr_0.8fr] gap-4 items-start">
        <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} className="w-full h-auto rounded-2xl bg-[#08141c] border border-[var(--line)]">
          <polygon points={path} fill="#123042" stroke="#3ee0b0" strokeWidth="1.5" opacity="0.95" />
          {corridors.map((corridor) => {
            const origin = byIata[corridor.origin];
            const dest = byIata[corridor.destination];
            if (!origin || !dest) return null;
            const active = corridor.route === selectedRoute;
            return (
              <polyline
                key={corridor.route}
                points={greatCircle(origin, dest)}
                fill="none"
                stroke={surgeColor(corridor.min_surge_28_to_7_pct)}
                strokeWidth={active ? 3.4 : 1.8}
                opacity={active ? 1 : 0.7}
                className="cursor-pointer"
                onClick={() => onSelectRoute(corridor.route)}
              />
            );
          })}
          {airports.map((airport) => {
            const [x, y] = project(airport.longitude, airport.latitude);
            const major = ["KHI", "LHE", "ISB", "PEW", "UET", "MUX", "GIL", "KDU"].includes(airport.iata_code);
            return (
              <g key={airport.iata_code} className="cursor-pointer" onClick={() => onSelectAirport(airport.iata_code)}>
                <circle cx={x} cy={y} r={major ? 5.5 : 3.4} fill={major ? "#f0b429" : "#e7f2f5"} />
                <text x={x + 7} y={y - 6} fill="#d7e7ec" fontSize={major ? 15 : 12}>
                  {airport.iata_code}
                </text>
              </g>
            );
          })}
        </svg>
        <div className="space-y-2">
          {corridors.map((corridor) => (
            <button
              key={corridor.route}
              onClick={() => onSelectRoute(corridor.route)}
              className={`w-full text-left kpi ${corridor.route === selectedRoute ? "ring-1 ring-[var(--emerald)]" : ""}`}
            >
              <div className="flex justify-between gap-3">
                <strong>{corridor.route}</strong>
                <span>{pkr(corridor.min_fare_pkr ?? corridor.lowest_fare_pkr)}</span>
              </div>
              <div className="text-xs muted mt-1">
                28→7 {pct(corridor.min_surge_28_to_7_pct)} · 28→3 {pct(corridor.min_surge_28_to_3_pct)} · n={corridor.observation_count}
              </div>
            </button>
          ))}
        </div>
      </div>
    </section>
  );
}
