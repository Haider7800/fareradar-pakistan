export const AIRLINE_COLORS: Record<string, string> = {
  "Pakistan International Airlines": "#3ee0b0",
  PIA: "#3ee0b0",
  Airblue: "#4fd2e8",
  "Air Sial": "#f0b429",
  AirSial: "#f0b429",
  "Fly Jinnah": "#f071a5",
  SereneAir: "#a78bfa",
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
