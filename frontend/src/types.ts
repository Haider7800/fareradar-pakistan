import type { AlertResult } from "./PriceAlerts";

export type Airport = {
  iata_code: string;
  name: string;
  municipality: string;
  latitude: number;
  longitude: number;
  iso_country: string;
};

export type BookingInfo = {
  url: string;
  kind: string;
  google_flights_url: string;
  airline: { name: string; url: string } | null;
  lookup_url: string | null;
  direct_options?: { url: string; post_data: string | null; seller: string; price_pkr: number | null }[];
  price_label: string;
  past_departure?: boolean;
  upcoming_date?: string | null;
  upcoming_url?: string | null;
};

export type Offer = {
  fog_risk?: import("./FogRisk").FogRisk | null;
  booking?: BookingInfo;
  offer_id: string;
  origin: string;
  destination: string;
  route: string;
  departure_date: string;
  days_to_departure: number | null;
  airline: string;
  airline_short?: string;
  dep_time: string;
  arr_time: string;
  stops: number;
  layover_info: string | null;
  duration_minutes: number;
  duration_text: string;
  price_pkr: number;
  currency: string;
  cabin: string;
  source_label: string;
  retrieved_at: string;
  freshness_state: string;
  fetched_at?: string;
  ttl_hours?: number;
  freshness_status?: "fresh" | "stale" | "snapshot";
  is_stale?: boolean;
  age_days?: number | null;
  last_verified_label?: string;
  freshness_line?: string;
  fare_state?: string;
  freshness_note?: string;
  cost_score?: number;
  norm_price?: number;
  norm_duration?: number;
  norm_stops?: number;
  pareto_optimal?: boolean;
  weights?: { price: number; duration: number; stops: number };
  effective_cost_pkr?: number;
  extra_hours_vs_fastest?: number;
};

export type TraceStep = {
  step: number;
  tool: string;
  status: string;
  input: Record<string, unknown>;
  output: Record<string, unknown>;
};

export type SurgePoint = {
  days_to_departure: number;
  observed: boolean;
  min_pkr?: number;
  median_pkr?: number;
  mean_pkr?: number;
  max_pkr?: number;
  departure_date?: string;
  n?: number;
};

export type SurgeCurve = {
  route: string;
  series: SurgePoint[];
  airline_series: { airline: string; points: SurgePoint[] }[];
  kpis: {
    min_surge_28_to_3_pct: number | null;
    min_surge_28_to_7_pct: number | null;
    median_surge_28_to_3_pct: number | null;
    best_booking_window_days: number | null;
    best_booking_window_min_pkr: number | null;
    best_booking_departure_date?: string;
  };
  takeaway: string | null;
  observation_count: number;
  source_label: string;
  retrieved_at: string | null;
};

export type Distribution = {
  n: number;
  min: number;
  p25: number;
  median: number;
  p75: number;
  max: number;
};

export type SearchResponse = {
  price_alert?: AlertResult | null;
  booking_answer?: { text: string; offer_id: string; booking: BookingInfo } | null;
  fare_history?: any;
  prediction?: any;
  model_evaluation?: any;
  intent?: string;
  language?: string;
  mode: string;
  pipeline?: string;
  credits_spent: number;
  error?: { code: string; message: string } | null;
  parsed?: Record<string, unknown>;
  trace?: TraceStep[];
  search?: {
    route: string;
    origin: string;
    destination: string;
    departure_date: string;
    days_to_departure: number | null;
    source_label: string;
    retrieved_at: string;
    warning?: string | null;
    alternatives?: { departure_date: string; days_to_departure: number; lowest_fare_pkr: number; fare_count: number }[];
    saved_dates?: string[];
    offers: Offer[];
    eligible_offer_count?: number;
    freshness?: import("./VerdictPanel").Freshness;
  };
  verdict?: import("./VerdictPanel").Verdict | null;
  ranking?: {
    pick: Offer | null;
    cheapest: Offer | null;
    fastest: Offer | null;
    ranked: Offer[];
    pareto_count: number;
    value_of_time: Offer[];
    weights: { price: number; duration: number; stops: number };
  };
  surge?: SurgeCurve;
  explanation?: {
    title: string;
    bullets: string[];
    formula?: string;
    weights?: { price: number; duration: number; stops: number };
    cost_score?: number;
    saved_vs_median_pkr?: number | null;
    saved_vs_max_pkr?: number | null;
    deal_band?: string | null;
    distribution?: Distribution | null;
    pick?: Offer | null;
  };
  distribution?: Distribution | null;
  deal_band?: string | null;
  airline_spread?: {
    airline: string;
    n: number;
    min_pkr: number;
    median_pkr: number;
    max_pkr: number;
    avg_duration_minutes: number;
    nonstop_count: number;
  }[];
  nonstop_premium?: {
    hours_saved_by_nonstop: number;
    fare_delta_pkr: number;
    pkr_per_hour_saved: number | null;
    cheapest_nonstop: Offer;
    cheapest_connecting: Offer;
    note: string;
  } | null;
  movements?: { route: string; movements: number; airlines: Record<string, number>; note?: string } | null;
  weights?: { price: number; duration: number; stops: number };
  llm_narrative?: string | null;
};

export type CorridorKpi = {
  route: string;
  origin: string;
  destination: string;
  observation_count: number;
  min_surge_28_to_3_pct: number | null;
  min_surge_28_to_7_pct: number | null;
  best_booking_window_days: number | null;
  best_booking_window_min_pkr: number | null;
  lowest_fare_pkr: number | null;
  min_fare_pkr?: number;
  takeaway: string | null;
};

export type Meta = {
  mode: string;
  llm_enabled: boolean;
  examples: string[];
  inventory: {
    airports: number;
    fare_rows: number;
    fare_routes: string[];
    snapshot_collected_at: string;
    latest_snapshot_date?: string;
    movements_records: number;
  };
  budget: {
    mode: string;
    month_remaining: number;
    monthly_budget: number;
  };
};
