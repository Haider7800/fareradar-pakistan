export const AIRLINE_COLORS: Record<string, string> = {
  "Pakistan International Airlines": "#ccff4d",
  PIA: "#ccff4d",
  Airblue: "#a9c7ff",
  "Air Sial": "#ffc27d",
  AirSial: "#ffc27d",
  "Fly Jinnah": "#f2a7c8",
  SereneAir: "#c4b5fd",
};

export function pkr(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return `PKR ${Math.round(value).toLocaleString("en-PK")}`;
}

export function pct(value: number | null | undefined): string {
  if (value === null || value === undefined) return "n/a";
  const sign = value > 0 ? "+" : "";
  return `${sign}${value.toFixed(1)}%`;
}

export function airlineColor(name: string): string {
  return AIRLINE_COLORS[name] || "#94a3b8";
}
