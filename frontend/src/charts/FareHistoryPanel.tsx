import { useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Legend,
  Line,
  ReferenceDot,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";
import { fetchFareHistory, fetchModelMetrics, predictFare } from "../api";
import { pkr } from "../format";

type YearRow = {
  period: string;
  months_observed: number;
  months_list: string;
  mean_airfare_pkr_per_km: number;
  min_airfare_pkr_per_km: number;
  max_airfare_pkr_per_km: number;
};

type History = {
  period_type: string;
  unit: string;
  years: YearRow[];
  monthly: { month: string; airfare_pkr_per_km: number; note: string }[];
  highest_year: YearRow;
  lowest_year: YearRow;
  highest_month: { month: string; airfare_pkr_per_km: number };
  lowest_month: { month: string; airfare_pkr_per_km: number };
  ranking_rule: string;
  coverage_note: string;
  finding: string;
  source: { publisher: string; publication: string; item: string; unit: string; measure: string; license: string };
};

type Metrics = {
  selected_model: string;
  model_type: string;
  rows_total: number;
  rows_train: number;
  rows_test: number;
  split: string;
  features: string[];
  test: Record<string, { mae_pkr: number; rmse_pkr: number; r2: number; mape_pct: number }>;
  cv: Record<string, { mean_mae_pkr: number }>;
  feature_importance: Record<string, number>;
  heldout_predictions: { route: string; airline: string; actual_pkr: number; predicted_pkr: number }[];
  known_routes: string[];
  known_airlines: string[];
  evaluation_note?: string;
  test_median_fare_pkr?: number;
  per_route?: Record<string, any>[];
  prediction_interval?: Record<string, any>;
  forward_chaining?: Record<string, any>[];
  route_grouped?: Record<string, any>;
  previous_random_split?: Record<string, any>;
  split_details?: { split_key: string };
};

const HIGH = "#ffc27d";
const LOW = "#ccff4d";
const MID = "#a9c7ff";

const MODEL_LABELS: Record<string, string> = {
  baseline_global_median: "Baseline: overall median",
  baseline_route_median: "Baseline: route median",
  baseline_route_window_median: "Baseline: route + booking-window median",
  ridge_regression: "Ridge regression",
  random_forest: "Random forest",
  gradient_boosting: "Gradient boosting",
};

export default function FareHistoryPanel() {
  const [period, setPeriod] = useState<"calendar" | "fiscal">("calendar");
  const [history, setHistory] = useState<History | null>(null);
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [route, setRoute] = useState("KHI-LHE");
  const [airline, setAirline] = useState("Airblue");
  const [days, setDays] = useState(7);
  const [stops, setStops] = useState(0);
  const [prediction, setPrediction] = useState<any>(null);

  useEffect(() => {
    fetchFareHistory(period).then(setHistory).catch((e) => setError(e.message));
  }, [period]);

  useEffect(() => {
    fetchModelMetrics().then(setMetrics).catch((e) => setError(e.message));
  }, []);

  async function runPredict() {
    const [origin, destination] = route.split("-");
    try {
      setPrediction(await predictFare({ origin, destination, airline, days_to_departure: days, stops }));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Prediction failed");
    }
  }

  const yearData = useMemo(
    () =>
      (history?.years ?? []).map((y) => ({
        ...y,
        kind:
          y.months_observed < 4
            ? "few"
            : y.period === history?.highest_year.period
              ? "high"
              : y.period === history?.lowest_year.period
                ? "low"
                : "mid",
      })),
    [history],
  );

  const metricRows = metrics
    ? ["baseline_global_median", "baseline_route_median", "baseline_route_window_median", "ridge_regression", "random_forest", "gradient_boosting"]
        .filter((k) => metrics.test[k])
        .map((k) => ({ name: MODEL_LABELS[k] ?? k, key: k, ...metrics.test[k] }))
    : [];

  const importance = metrics
    ? Object.entries(metrics.feature_importance).map(([feature, value]) => ({ feature, value: Math.round(value * 1000) / 10 }))
    : [];

  const scatter = metrics?.heldout_predictions ?? [];
  const maxFare = scatter.length ? Math.max(...scatter.map((p) => Math.max(p.actual_pkr, p.predicted_pkr))) * 1.05 : 100000;

  return (
    <section className="space-y-5" id="fare-history">
      {error && <div className="text-sm text-[var(--amber)]">{error}</div>}

      <div className="panel p-5 md:p-6" id="fare-by-year-chart">
        <div className="flex flex-wrap justify-between gap-3">
          <div>
            <p className="text-xs tracking-[0.22em] uppercase text-[var(--rose)]">Agent tool · fare_history_by_year</p>
            <h2 className="text-2xl mt-1">Which year were air fares high, and which year low?</h2>
          </div>
          <div className="flex gap-2">
            <button className={`px-3 py-1.5 rounded-full border text-sm ${period === "calendar" ? "border-[var(--emerald)]" : "border-[var(--line)]"}`} onClick={() => setPeriod("calendar")}>
              Calendar year
            </button>
            <button className={`px-3 py-1.5 rounded-full border text-sm ${period === "fiscal" ? "border-[var(--emerald)]" : "border-[var(--line)]"}`} onClick={() => setPeriod("fiscal")}>
              Fiscal year
            </button>
          </div>
        </div>
        {history && (
          <>
            <p className="mt-3 text-sm">{history.finding}</p>
            <p className="muted text-xs mt-1">
              Measure: {history.source.item}, in {history.unit}. Source: {history.source.publisher}, {history.source.publication}.
            </p>
            <div className="grid md:grid-cols-4 gap-3 mt-4">
              <div className="kpi">
                <div className="text-xs muted">Highest year</div>
                <div className="text-xl" style={{ color: HIGH }}>{history.highest_year.period}</div>
                <div className="text-sm">{history.highest_year.mean_airfare_pkr_per_km.toFixed(2)} PKR/km</div>
              </div>
              <div className="kpi">
                <div className="text-xs muted">Lowest year</div>
                <div className="text-xl" style={{ color: LOW }}>{history.lowest_year.period}</div>
                <div className="text-sm">{history.lowest_year.mean_airfare_pkr_per_km.toFixed(2)} PKR/km</div>
              </div>
              <div className="kpi">
                <div className="text-xs muted">Highest observed month</div>
                <div className="text-xl">{history.highest_month.month}</div>
                <div className="text-sm">{history.highest_month.airfare_pkr_per_km.toFixed(2)} PKR/km</div>
              </div>
              <div className="kpi">
                <div className="text-xs muted">Lowest observed month</div>
                <div className="text-xl">{history.lowest_month.month}</div>
                <div className="text-sm">{history.lowest_month.airfare_pkr_per_km.toFixed(2)} PKR/km</div>
              </div>
            </div>

            <div className="h-[340px] mt-5">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={yearData} margin={{ top: 20, right: 10, left: 0, bottom: 5 }}>
                  <CartesianGrid stroke="rgba(143,196,214,0.12)" vertical={false} />
                  <XAxis dataKey="period" stroke="#b0bed6" />
                  <YAxis stroke="#b0bed6" label={{ value: "PKR per km", angle: -90, position: "insideLeft", fill: "#b0bed6" }} />
                  <Tooltip
                    contentStyle={{ background: "#0b1933", border: "1px solid rgba(143,196,214,0.2)" }}
                    formatter={(value: any, _n: any, item: any) => [`${Number(value).toFixed(2)} PKR/km · ${item?.payload?.months_observed} months`, "Average"]}
                  />
                  <Bar dataKey="mean_airfare_pkr_per_km" name="Average air fare per km" radius={[8, 8, 0, 0]} label={{ position: "top", fill: "#e7f2f5", fontSize: 12, formatter: (v: any) => Number(v).toFixed(2) }}>
                    {yearData.map((y) => (
                      <Cell key={y.period} fill={y.kind === "high" ? HIGH : y.kind === "low" ? LOW : y.kind === "few" ? "#475569" : MID} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
            <div className="flex flex-wrap gap-4 text-xs muted mt-2">
              <span><span className="inline-block w-3 h-3 rounded-sm mr-1" style={{ background: HIGH }} />Highest year</span>
              <span><span className="inline-block w-3 h-3 rounded-sm mr-1" style={{ background: LOW }} />Lowest year</span>
              <span><span className="inline-block w-3 h-3 rounded-sm mr-1" style={{ background: "#475569" }} />Fewer than 4 observed months (not ranked)</span>
            </div>

            <h3 className="text-lg mt-6">Month by month</h3>
            <div className="h-[260px] mt-2">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={history.monthly} margin={{ top: 10, right: 10, left: 0, bottom: 5 }}>
                  <CartesianGrid stroke="rgba(143,196,214,0.12)" vertical={false} />
                  <XAxis dataKey="month" stroke="#b0bed6" minTickGap={20} />
                  <YAxis stroke="#b0bed6" domain={[0, 40]} />
                  <Tooltip contentStyle={{ background: "#0b1933", border: "1px solid rgba(143,196,214,0.2)" }} formatter={(v: any) => [`${Number(v).toFixed(2)} PKR/km`, "Air fare per km"]} />
                  <Line type="monotone" dataKey="airfare_pkr_per_km" stroke={MID} strokeWidth={2} dot={{ r: 3 }} connectNulls={false} />
                  <ReferenceDot x={history.highest_month.month} y={history.highest_month.airfare_pkr_per_km} r={6} fill={HIGH} stroke="#fff" />
                  <ReferenceDot x={history.lowest_month.month} y={history.lowest_month.airfare_pkr_per_km} r={6} fill={LOW} stroke="#fff" />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
            <p className="muted text-xs mt-2">{history.coverage_note} {history.ranking_rule}</p>
            <p className="muted text-xs mt-1">{history.source.measure}</p>
          </>
        )}
      </div>

      <div className="panel p-5 md:p-6" id="model-results">
        <p className="text-xs tracking-[0.22em] uppercase text-[var(--cyan)]">Agent tools · predict_fare and model_evaluation</p>
        <h2 className="text-2xl mt-1">Trained fare model</h2>
        {metrics && (
          <>
            <p className="muted text-sm mt-2">
              Trained on {metrics.rows_total} real fare observations. {metrics.split}. Selected model: {metrics.model_type}, chosen by lowest 5-fold cross-validation error on the training data. Served models are refitted on all rows after evaluation.
            </p>
            {metrics.evaluation_note && <p className="notice-text text-sm mt-2" data-testid="evaluation-note">{metrics.evaluation_note}</p>}
            <div className="summary-grid mt-3">
              <div className="kpi"><div className="text-xs muted">Training fares</div><div className="text-xl">{metrics.rows_train}</div></div>
              <div className="kpi"><div className="text-xs muted">Test fares</div><div className="text-xl">{metrics.rows_test}</div></div>
              <div className="kpi"><div className="text-xs muted">Median fare in test set</div><div className="text-xl">{metrics.test_median_fare_pkr ? pkr(metrics.test_median_fare_pkr) : "n/a"}</div></div>
              <div className="kpi"><div className="text-xs muted">80% interval coverage on test</div><div className="text-xl">{metrics.prediction_interval?.empirical_coverage_pct ?? "n/a"}%</div></div>
            </div>
            <div className="grid lg:grid-cols-2 gap-5 mt-4">
              <div className="h-[300px]">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={metricRows} layout="vertical" margin={{ top: 5, right: 30, left: 60, bottom: 5 }}>
                    <CartesianGrid stroke="rgba(143,196,214,0.12)" horizontal={false} />
                    <XAxis type="number" stroke="#b0bed6" />
                    <YAxis type="category" dataKey="name" stroke="#b0bed6" width={150} tick={{ fontSize: 12 }} />
                    <Tooltip contentStyle={{ background: "#0b1933", border: "1px solid rgba(143,196,214,0.2)" }} formatter={(v: any) => [pkr(Number(v)), "Test MAE"]} />
                    <Bar dataKey="mae_pkr" name="Test MAE (PKR)" radius={[0, 8, 8, 0]}>
                      {metricRows.map((m) => (
                        <Cell key={m.key} fill={m.key === metrics.selected_model ? LOW : m.key.startsWith("baseline") ? "#8291ad" : MID} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <div className="overflow-auto">
                <table className="w-full text-sm">
                  <thead className="muted text-left">
                    <tr>
                      <th className="py-2">Model</th>
                      <th>MAE</th>
                      <th>RMSE</th>
                      <th>R²</th>
                      <th>MAPE</th>
                    </tr>
                  </thead>
                  <tbody>
                    {metricRows.map((m) => (
                      <tr key={m.key} className={m.key === metrics.selected_model ? "text-[var(--emerald)]" : ""}>
                        <td className="py-1.5">{m.name}{m.key === metrics.selected_model ? " (selected)" : ""}</td>
                        <td>{pkr(m.mae_pkr)}</td>
                        <td>{pkr(m.rmse_pkr)}</td>
                        <td>{m.r2.toFixed(3)}</td>
                        <td>{m.mape_pct.toFixed(1)}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p className="muted text-xs mt-2">All numbers are on the held-out test set ({metrics.rows_test} fares the model never saw during training). MAE = average absolute error in PKR. Lower is better.</p>
              </div>
            </div>

            {metrics.per_route && metrics.per_route.length > 0 && (
              <div className="mt-5 overflow-auto" data-testid="per-route-table">
                <h3 className="text-lg">Error by route on the test set</h3>
                <table className="w-full text-sm mt-2">
                  <thead className="muted text-left">
                    <tr>
                      <th className="py-2">Route</th>
                      <th>Test fares</th>
                      <th>Median fare</th>
                      <th>Model MAE</th>
                      <th>Route median MAE</th>
                      <th>Route + window median MAE</th>
                    </tr>
                  </thead>
                  <tbody>
                    {metrics.per_route.map((r) => (
                      <tr key={r.route}>
                        <td className="py-1.5">{r.route}</td>
                        <td>{r.n_test}</td>
                        <td>{pkr(r.median_fare_pkr)}</td>
                        <td>{pkr(r["mae_" + metrics.selected_model + "_pkr"])}</td>
                        <td>{pkr(r.mae_baseline_route_median_pkr)}</td>
                        <td>{pkr(r.mae_baseline_route_window_median_pkr)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {metrics.prediction_interval && (
              <div className="mt-5" data-testid="interval-coverage">
                <h3 className="text-lg">Prediction interval (10th to 90th percentile)</h3>
                <p className="muted text-sm mt-1">
                  Quantile gradient boosting gives a fair range. On the {metrics.prediction_interval.n_test} held-out test fares, {metrics.prediction_interval.empirical_coverage_pct}% fell inside the 80% range
                  ({metrics.prediction_interval.below_interval_pct}% below it, {metrics.prediction_interval.above_interval_pct}% above it). Median range width: {pkr(metrics.prediction_interval.median_interval_width_pkr)}.
                  {metrics.prediction_interval.empirical_coverage_pct < 70 ? " Coverage is well below 80%, so the range is a rough guide, not a guarantee." : ""}
                </p>
              </div>
            )}
            {metrics.previous_random_split?.test && (
              <details className="mt-4">
                <summary className="cursor-pointer text-sm">Old random-split result (kept for comparison only)</summary>
                <p className="muted text-sm mt-2">
                  {metrics.previous_random_split.split}. Gradient boosting MAE {pkr(metrics.previous_random_split.test.gradient_boosting.mae_pkr)}, random forest MAE {pkr(metrics.previous_random_split.test.random_forest.mae_pkr)}. {metrics.previous_random_split.note}
                </p>
              </details>
            )}
            {metrics.route_grouped && (
              <p className="muted text-xs mt-3">
                Route-grouped check ({metrics.route_grouped.method}): gradient boosting MAE {pkr(metrics.route_grouped.gradient_boosting_mae_pkr)}, random forest MAE {pkr(metrics.route_grouped.random_forest_mae_pkr)}, overall-median baseline {pkr(metrics.route_grouped.baseline_global_median_mae_pkr)}.
              </p>
            )}

            <div className="grid lg:grid-cols-2 gap-5 mt-5">
              <div>
                <h3 className="text-lg">Held-out fares: real vs predicted</h3>
                <div className="h-[300px] mt-2">
                  <ResponsiveContainer width="100%" height="100%">
                    <ScatterChart margin={{ top: 10, right: 10, left: 10, bottom: 10 }}>
                      <CartesianGrid stroke="rgba(143,196,214,0.12)" />
                      <XAxis type="number" dataKey="actual_pkr" name="Real fare" stroke="#b0bed6" domain={[0, maxFare]} tickFormatter={(v) => `${Math.round(v / 1000)}k`} />
                      <YAxis type="number" dataKey="predicted_pkr" name="Predicted" stroke="#b0bed6" domain={[0, maxFare]} tickFormatter={(v) => `${Math.round(v / 1000)}k`} />
                      <ZAxis range={[50, 50]} />
                      <Tooltip contentStyle={{ background: "#0b1933", border: "1px solid rgba(143,196,214,0.2)" }} formatter={(v: any) => pkr(Number(v))} />
                      <Scatter data={[{ actual_pkr: 0, predicted_pkr: 0 }, { actual_pkr: maxFare, predicted_pkr: maxFare }]} line={{ stroke: "#8291ad", strokeDasharray: "4 4" }} shape={() => <g />} legendType="none" />
                      <Scatter data={scatter} fill={MID} fillOpacity={0.8} />
                    </ScatterChart>
                  </ResponsiveContainer>
                </div>
                <p className="muted text-xs">Points close to the dashed line are accurate predictions.</p>
              </div>
              <div>
                <h3 className="text-lg">What the model uses most</h3>
                <div className="h-[300px] mt-2">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={importance} layout="vertical" margin={{ top: 5, right: 30, left: 60, bottom: 5 }}>
                      <CartesianGrid stroke="rgba(143,196,214,0.12)" horizontal={false} />
                      <XAxis type="number" stroke="#b0bed6" unit="%" />
                      <YAxis type="category" dataKey="feature" stroke="#b0bed6" width={140} tick={{ fontSize: 12 }} />
                      <Tooltip contentStyle={{ background: "#0b1933", border: "1px solid rgba(143,196,214,0.2)" }} formatter={(v: any) => [`${v}%`, "Importance"]} />
                      <Bar dataKey="value" fill="#ffc27d" radius={[0, 8, 8, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>

            <div className="mt-6 border-t border-[var(--line)] pt-4" id="predict-form">
              <h3 className="text-lg">Try the model</h3>
              <div className="grid md:grid-cols-5 gap-3 mt-3">
                <label className="text-sm">
                  Route
                  <select className="mt-1 w-full bg-[#071429] border border-[var(--line)] rounded-xl px-3 py-2" value={route} onChange={(e) => setRoute(e.target.value)}>
                    {metrics.known_routes.map((r) => <option key={r}>{r}</option>)}
                  </select>
                </label>
                <label className="text-sm">
                  Airline
                  <select className="mt-1 w-full bg-[#071429] border border-[var(--line)] rounded-xl px-3 py-2" value={airline} onChange={(e) => setAirline(e.target.value)}>
                    {metrics.known_airlines.map((a) => <option key={a}>{a}</option>)}
                  </select>
                </label>
                <label className="text-sm">
                  Days before departure
                  <select className="mt-1 w-full bg-[#071429] border border-[var(--line)] rounded-xl px-3 py-2" value={days} onChange={(e) => setDays(Number(e.target.value))}>
                    {[28, 14, 7, 3].map((d) => <option key={d} value={d}>{d}</option>)}
                  </select>
                </label>
                <label className="text-sm">
                  Stops
                  <select className="mt-1 w-full bg-[#071429] border border-[var(--line)] rounded-xl px-3 py-2" value={stops} onChange={(e) => setStops(Number(e.target.value))}>
                    {[0, 1].map((s) => <option key={s} value={s}>{s}</option>)}
                  </select>
                </label>
                <div className="flex items-end">
                  <button className="w-full rounded-xl bg-[var(--emerald)] text-[#071326] font-semibold py-2.5" onClick={runPredict}>Predict fare</button>
                </div>
              </div>
              {prediction && (
                <div className="kpi mt-3">
                  <div className="text-xs muted">Predicted economy fare · {prediction.route} · {prediction.airline} · {prediction.days_to_departure} days out · {prediction.stops} stop(s)</div>
                  <div className="text-2xl text-[var(--emerald)]">{pkr(prediction.predicted_fare_pkr)}</div>
                  <div className="text-xs muted mt-1">{prediction.fair_low_pkr ? "Fair range " + pkr(prediction.fair_low_pkr) + " to " + pkr(prediction.fair_high_pkr) + " (80% interval). " : ""}Typical error on held-out fares: ±{pkr(prediction.typical_error_mae_pkr)}. {prediction.disclaimer}</div>
                  {(prediction.notes ?? []).map((n: string) => <div key={n} className="text-xs muted">{n}</div>)}
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </section>
  );
}
