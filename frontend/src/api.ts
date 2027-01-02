import type { Airport, CorridorKpi, Meta, Offer, SearchResponse, SurgeCurve } from "./types";

async function readJson<T>(response: Response): Promise<T> {
  const body = await response.json();
  if (!response.ok) {
    const detail = body?.detail;
    const message = typeof detail === "string"
      ? detail
      : Array.isArray(detail)
        ? "Please check the airports and date, then try again. / Airports aur date check kar ke dobara koshish karein."
        : detail?.message || "Something went wrong. Please try again. / Kuch masla ho gaya. Dobara koshish karein.";
    throw new Error(message);
  }
  return body as T;
}

export async function fetchMeta(): Promise<Meta> {
  return readJson(await fetch("/api/meta"));
}

export async function fetchAirports(): Promise<Airport[]> {
  const body = await readJson<{ airports: Airport[] }>(await fetch("/api/airports"));
  return body.airports;
}

export async function fetchCorridors(): Promise<{ surge: CorridorKpi[]; lowest_fares: CorridorKpi[]; snapshot_routes: string[] }> {
  return readJson(await fetch("/api/corridors"));
}

export async function fetchSurge(route: string): Promise<SurgeCurve> {
  return readJson(await fetch(`/api/surge?route=${encodeURIComponent(route)}`));
}

export async function fetchCaa(): Promise<any> {
  return readJson(await fetch("/api/analytics/caa"));
}

export async function searchFares(payload: Record<string, unknown>): Promise<SearchResponse> {
  return readJson(
    await fetch("/api/searches", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  );
}

export async function askAgent(payload: Record<string, unknown>): Promise<SearchResponse> {
  return readJson(
    await fetch("/api/agent/query", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  );
}

export async function rerank(payload: {
  offers: Offer[];
  price_weight: number;
  duration_weight: number;
  stops_weight: number;
  hourly_rate_pkr: number;
}): Promise<{
  weights: { price: number; duration: number; stops: number };
  ranked: Offer[];
  pick: Offer | null;
  value_of_time: Offer[];
  distribution: SearchResponse["distribution"];
}> {
  return readJson(
    await fetch("/api/rank", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  );
}

export async function fetchFareHistory(period: "calendar" | "fiscal" = "calendar"): Promise<any> {
  return readJson(await fetch(`/api/fares/history?period=${period}`));
}

export async function fetchModelMetrics(): Promise<any> {
  return readJson(await fetch("/api/model/metrics"));
}

export async function predictFare(payload: Record<string, unknown>): Promise<any> {
  return readJson(
    await fetch("/api/model/predict", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  );
}
