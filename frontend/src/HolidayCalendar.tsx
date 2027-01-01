import { useEffect, useState } from "react";

type Holiday = {
  id: string;
  name: string;
  date: string;
  alternate_date?: string;
  status: string;
  source_url: string;
  days_away: number;
  travel_rush_from: string | null;
  travel_rush_to: string | null;
  tip: string;
};

type HolidayData = {
  note: string;
  holidays: Holiday[];
  next_eid: Holiday | null;
  sources: { name: string; url: string }[];
  pbs_comparison: { conclusion: string; measure: string };
};

function nice(day: string) {
  return new Date(day + "T12:00:00Z").toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
}

export default function HolidayCalendar() {
  const [data, setData] = useState<HolidayData | null>(null);
  useEffect(() => {
    fetch("/api/holidays").then((r) => r.json()).then(setData).catch(() => setData(null));
  }, []);
  if (!data) return null;
  const eid = data.next_eid;
  return (
    <section className="holiday-calendar" id="holiday-calendar" data-testid="holiday-calendar">
      <div className="calendar-head">
        <div>
          <p className="eyebrow">2027 holidays</p>
          <h2>Eid and holiday calendar</h2>
        </div>
      </div>
      {eid && (
        <p className="holiday-lead">
          Next Eid: <strong>{eid.name}</strong>, expected {nice(eid.date)}
          {eid.alternate_date ? " or " + nice(eid.alternate_date) : ""} · {eid.days_away} days away.
          {eid.travel_rush_from && <> Travel rush: {nice(eid.travel_rush_from)} to {nice(eid.travel_rush_to!)}. {eid.tip}</>}
        </p>
      )}
      <ul className="holiday-list">
        {data.holidays.map((h) => (
          <li key={h.id} className={h.id.startsWith("eid") ? "holiday-item is-eid" : "holiday-item"}>
            <div>
              <strong>{h.name}</strong>
              <span>{nice(h.date)}{h.alternate_date ? " or " + nice(h.alternate_date) : ""}</span>
            </div>
            <small>{h.status}</small>
            {h.travel_rush_from && <em>Travel rush {nice(h.travel_rush_from)} – {nice(h.travel_rush_to!)}</em>}
          </li>
        ))}
      </ul>
      <p className="calendar-note">{data.note}</p>
      <p className="calendar-note">{data.pbs_comparison.conclusion}</p>
      <p className="calendar-note">
        Sources: {data.sources.map((s, i) => (
          <span key={s.url}>{i > 0 ? " · " : ""}<a href={s.url} target="_blank" rel="noopener noreferrer">{s.name}</a></span>
        ))}
      </p>
    </section>
  );
}
