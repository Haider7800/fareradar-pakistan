import { pkr } from "./format";

export type FogPoint = {
  airport: string;
  status: string;
  level?: string;
  visibility_m?: number | null;
  pm2_5?: number | null;
  reasons?: string[];
  message?: string;
  pm25_note?: string | null;
};

export type FogRisk = {
  status: string;
  level: "low" | "medium" | "high" | null;
  label: string;
  points: FogPoint[];
  disclaimer: string;
  source: string;
  source_url: string;
  alternatives?: {
    later_flights: { airline: string; departure_time: string; price_pkr: number; label: string }[];
    train: { name: string; fare_pkr: number; class: string | null; duration_text: string | null; booking_url: string; collected_on: string } | null;
  } | null;
};

export function FogBadge({ risk }: { risk?: FogRisk | null }) {
  if (!risk) return null;
  const level = risk.status === "ok" && risk.level ? risk.level : "unknown";
  const text = risk.status === "ok" ? "Fog/smog risk: " + risk.label : risk.label;
  const details = (risk.points || [])
    .filter((p) => p.status === "ok")
    .map((p) => p.airport + ": " + (p.reasons || []).join(", "))
    .join(" · ");
  return (
    <div className={"fog-risk fog-" + level} data-testid="fog-risk" data-level={level} title={details || risk.label}>
      <span className="fog-badge">{text}</span>
      {details && <span className="fog-detail">{details}</span>}
      {risk.level === "high" && risk.alternatives && (
        <div className="fog-alt">
          <strong>Safer alternative</strong>
          {(risk.alternatives.later_flights || []).map((f) => (
            <span key={f.airline + f.departure_time}>Later flight: {f.airline} at {f.departure_time}, risk {f.label}, {pkr(f.price_pkr)}</span>
          ))}
          {risk.alternatives.train && (
            <span>
              Train: {risk.alternatives.train.name}, {risk.alternatives.train.class} {pkr(risk.alternatives.train.fare_pkr)}
              {risk.alternatives.train.duration_text ? ", " + risk.alternatives.train.duration_text : ""}
              {" · "}<a href={risk.alternatives.train.booking_url} target="_blank" rel="noopener noreferrer">Book</a>
            </span>
          )}
        </div>
      )}
      <span className="fog-note">Weather risk indicator, not a cancellation prediction. <a href={risk.source_url} target="_blank" rel="noopener noreferrer">Open-Meteo</a></span>
    </div>
  );
}
