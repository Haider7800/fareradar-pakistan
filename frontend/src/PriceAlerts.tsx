import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { BuyTicket, pakistanDate } from "./Booking";
import { SNAPSHOT_DATES, shortDate } from "./HomeSections";
import { pkr } from "./format";
import type { Airport, Offer } from "./types";
import "./alerts.css";

export type SavedAlert = {
  id: string;
  origin: string;
  destination: string;
  target_price_pkr: number;
  date_from: string | null;
  date_to: string | null;
};

export type AlertAlternative = {
  id: string;
  mode: "bus" | "train";
  operator: string;
  name: string;
  service_number: string | null;
  class: string;
  fare_pkr: number;
  fare_max_pkr?: number;
  duration_text: string | null;
  booking_url: string;
  booking_label: string;
  source_url: string;
  source_label: string;
  source_observed: string | null;
  collected_on: string;
  above_budget_pkr: number;
};

export type AlertAlternatives = {
  title: string;
  status: "within_budget" | "closest" | "no_data";
  options: AlertAlternative[];
  closest: AlertAlternative | null;
  message: string;
};

export type AlertResult = {
  cheaper_alternatives?: AlertAlternatives | null;
  notification_text?: string | null;
  id: string;
  origin: string;
  destination: string;
  target_price_pkr: number;
  date_from: string | null;
  date_to: string | null;
  mode: "live" | "snapshot";
  status: "below_target" | "watching" | "no_fares" | "error";
  message: string;
  cheapest: Offer | null;
  dates_checked: string[];
  source_label: string;
  freshness_line?: string;
  note?: string;
};

type CheckResponse = { results: AlertResult[] };

const STORAGE_KEY = "fareradar.price-alerts.v1";
const NOTIFY_KEY = "fareradar.price-alerts.notifications";
const MAX_ALERTS = 10;
export const SAVE_AGENT_ALERT = "fareradar:save-agent-alert";

function validAlert(value: unknown): value is SavedAlert {
  if (!value || typeof value !== "object") return false;
  const a = value as SavedAlert;
  const validDate = (d: unknown) => d === null || (typeof d === "string" && /^\d{4}-\d{2}-\d{2}$/.test(d));
  return (
    typeof a.id === "string" &&
    typeof a.origin === "string" && /^[A-Z]{3}$/.test(a.origin) &&
    typeof a.destination === "string" && /^[A-Z]{3}$/.test(a.destination) &&
    a.origin !== a.destination &&
    Number.isInteger(a.target_price_pkr) && a.target_price_pkr > 0 &&
    validDate(a.date_from) && validDate(a.date_to) &&
    !(a.date_from && a.date_to && a.date_to < a.date_from)
  );
}

function loadAlerts(): SavedAlert[] {
  try {
    const data = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
    if (!Array.isArray(data)) return [];
    return data.filter(validAlert).filter(
      (a: SavedAlert, i: number, all: SavedAlert[]) => all.findIndex((b) => b.id === a.id) === i,
    ).slice(0, MAX_ALERTS);
  } catch {
    return [];
  }
}

function initialNotifications(): boolean {
  try {
    return localStorage.getItem(NOTIFY_KEY) === "true" && "Notification" in window && Notification.permission === "granted";
  } catch {
    return false;
  }
}

async function checkAlerts(alerts: SavedAlert[]): Promise<CheckResponse> {
  const response = await fetch("/api/alerts/check", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ alerts }),
  });
  const body = await response.json();
  if (!response.ok) {
    const detail = body?.detail;
    let message = typeof detail === "string" ? detail : detail?.message;
    if (!message && Array.isArray(detail) && detail.length) {
      message = String(detail[0].msg || "").replace(/^Value error, /, "");
    }
    throw new Error(message || "Could not check your alerts. Please try again.");
  }
  return body;
}

function describeDates(a: { date_from: string | null; date_to: string | null }): string {
  if (a.date_from && (!a.date_to || a.date_from === a.date_to)) return a.date_from;
  if (a.date_from && a.date_to) return a.date_from + " to " + a.date_to;
  if (a.date_to) return "Up to " + a.date_to;
  return "Any date";
}

function AlternativeRow({ item }: { item: AlertAlternative }) {
  return (
    <li className="alert-alternative" data-mode={item.mode}>
      <div className="alert-alternative-info">
        <strong>{item.mode === "train" ? "Train" : "Bus"} · {item.name}</strong>
        <p>{item.class} · <b className="alert-alternative-fare">{pkr(item.fare_pkr)}</b>{item.duration_text ? " · " + item.duration_text : ""}</p>
        {item.fare_max_pkr ? <p className="muted">Some departures cost up to {pkr(item.fare_max_pkr)}.</p> : null}
        <a className="alert-alternative-source" href={item.source_url} target="_blank" rel="noopener noreferrer">{item.source_label}</a>
        {item.source_observed && <p className="alert-alternative-observed muted">{item.source_observed}</p>}
      </div>
      <a className="alert-alternative-book" href={item.booking_url} target="_blank" rel="noopener noreferrer" aria-label={"Book " + item.name + ", " + item.class + ", " + pkr(item.fare_pkr)}>Book <span aria-hidden="true">↗</span></a>
    </li>
  );
}

function CheaperAlternatives({ suggestion }: { suggestion: AlertAlternatives }) {
  const first = suggestion.options.slice(0, 5);
  const rest = suggestion.options.slice(5);
  return (
    <section className="alert-alternatives" data-testid="alert-alternatives" data-suggestion={suggestion.status}>
      <h5>{suggestion.title}</h5>
      <p className="alert-alternatives-message">{suggestion.message}</p>
      {first.length > 0 && <ul>{first.map((item) => <AlternativeRow key={item.id} item={item} />)}</ul>}
      {rest.length > 0 && (
        <details className="alert-alternatives-more">
          <summary>Show {rest.length} more within your budget</summary>
          <ul>{rest.map((item) => <AlternativeRow key={item.id} item={item} />)}</ul>
        </details>
      )}
      {suggestion.closest && <ul><AlternativeRow item={suggestion.closest} /></ul>}
    </section>
  );
}

export function AgentAlertAnswer({ alert, onSave }: { alert: AlertResult; onSave: () => void }) {
  return (
    <div className="agent-alert-answer">
      <p className="muted text-sm">
        Target: below {pkr(alert.target_price_pkr)} · {alert.source_label}{alert.freshness_line ? " · " + alert.freshness_line : ""}
        {alert.dates_checked.length > 0 && <> · Dates checked: {alert.dates_checked.join(", ")}</>}
      </p>
      {alert.status === "below_target" && alert.cheapest && <BuyTicket offer={alert.cheapest} compact />}
      {alert.cheaper_alternatives && <CheaperAlternatives suggestion={alert.cheaper_alternatives} />}
      <button type="button" className="secondary-button" onClick={onSave}>Save to My alerts</button>
      <p className="muted text-xs">{alert.note}</p>
    </div>
  );
}

type Props = {
  airports: Airport[];
  liveAvailable: boolean;
  hidden: boolean;
  onCountChange: (count: number) => void;
};

export default function PriceAlerts({ airports, liveAvailable, hidden, onCountChange }: Props) {
  const [latestSaved, setLatestSaved] = useState<string | null>(null);
  const [savedDateList, setSavedDateList] = useState<string[] | null>(null);
  useEffect(() => {
    fetch("/api/fares/snapshot")
      .then((r) => (r.ok ? r.json() : null))
      .then((body) => {
        const times = ((body?.offers ?? []) as { collected_at_pkt?: string; fetched_at?: string; retrieved_at?: string }[])
          .map((o) => o.fetched_at || o.retrieved_at || "")
          .filter(Boolean)
          .sort();
        const newest = times[times.length - 1];
        if (newest) {
          const d = new Date(new Date(newest).getTime() + 5 * 3600 * 1000);
          setLatestSaved(d.toISOString().slice(0, 16).replace("T", " "));
        }
        const dates = [...new Set(((body?.offers ?? []) as { departure_date: string }[]).map((o) => o.departure_date))].sort();
        if (dates.length) setSavedDateList(dates);
      })
      .catch(() => undefined);
  }, []);
  const [alerts, setAlerts] = useState<SavedAlert[]>(loadAlerts);
  const [results, setResults] = useState<Record<string, AlertResult>>({});
  const [origin, setOrigin] = useState("KHI");
  const [destination, setDestination] = useState("LHE");
  const [when, setWhen] = useState<"any" | "single" | "range">("any");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [target, setTarget] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const [notifications, setNotifications] = useState(initialNotifications);
  const alertsRef = useRef(alerts);
  const resultsRef = useRef(results);
  const busyRef = useRef(false);
  const notifyRef = useRef(notifications);
  const notified = useRef(new Set<string>());
  const started = useRef(false);

  function store(next: SavedAlert[]): boolean {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    } catch {
      setError("Your browser could not save this change. Allow local storage for this site and try again.");
      return false;
    }
    alertsRef.current = next;
    setAlerts(next);
    return true;
  }

  function setChecked(next: Record<string, AlertResult>) {
    resultsRef.current = next;
    setResults(next);
  }

  function notify(rows: AlertResult[]) {
    if (!notifyRef.current || !("Notification" in window) || Notification.permission !== "granted") return;
    for (const row of rows) {
      const alternative = row.status === "watching" && row.cheaper_alternatives?.status === "within_budget"
        ? row.cheaper_alternatives.options[0]
        : null;
      if ((!alternative && row.status !== "below_target") || !row.cheapest) continue;
      const key = alternative
        ? [row.id, "alternative", alternative.id, alternative.fare_pkr].join(":")
        : [row.id, row.cheapest.price_pkr, row.cheapest.departure_date].join(":");
      if (notified.current.has(key)) continue;
      notified.current.add(key);
      const title = "FareRadar: " + row.origin + " → " + row.destination;
      const options: NotificationOptions = {
        body: (row.notification_text || row.message) + " " + row.source_label + ".",
        tag: "fareradar-" + row.id,
      };
      try {
        const notification = new Notification(title, options);
        notification.onclick = () => {
          window.focus();
          notification.close();
        };
      } catch {
        // Some mobile browsers only allow notifications through a service worker.
        if ("serviceWorker" in navigator) {
          navigator.serviceWorker.getRegistration()
            .then((registration) => registration?.showNotification(title, options))
            .catch(() => undefined);
        }
      }
    }
  }

  function begin(): boolean {
    if (busyRef.current) return false;
    busyRef.current = true;
    setBusy(true);
    setError(null);
    setNotice("");
    return true;
  }

  function end() {
    busyRef.current = false;
    setBusy(false);
  }

  async function refresh() {
    if (!alertsRef.current.length || !begin()) return;
    try {
      const list = alertsRef.current;
      const body = await checkAlerts(list);
      const next: Record<string, AlertResult> = {};
      list.forEach((a, i) => {
        if (body.results[i]) next[a.id] = { ...body.results[i], id: a.id };
      });
      setChecked(next);
      notify(Object.values(next));
    } catch (err) {
      setChecked({});
      setError(err instanceof Error ? err.message : "Could not check your alerts.");
    } finally {
      end();
    }
  }

  async function add(input: Omit<SavedAlert, "id">): Promise<boolean> {
    if (busyRef.current) {
      setError("Your alerts are being checked. Please try again in a moment.");
      return false;
    }
    if (!begin()) return false;
    try {
      const current = alertsRef.current;
      if (input.origin === input.destination) throw new Error("Choose different departure and arrival airports.");
      if (!Number.isInteger(input.target_price_pkr) || input.target_price_pkr <= 0 || input.target_price_pkr > 10_000_000) {
        throw new Error("Enter a target price as a positive whole number in PKR.");
      }
      if (input.date_from && input.date_to && input.date_to < input.date_from) {
        throw new Error("The end date must be on or after the start date.");
      }
      const lastDate = input.date_to || input.date_from;
      if (lastDate && lastDate < pakistanDate()) throw new Error("Choose today or a future departure date.");
      if (liveAvailable && (input.date_from || input.date_to)) {
        const start = input.date_from && input.date_from > pakistanDate() ? input.date_from : pakistanDate();
        const finish = input.date_to || input.date_from || start;
        const days = (Date.parse(finish) - Date.parse(start)) / 86400000 + 1;
        if (days > 7) throw new Error("Live alerts can check up to 7 days at a time. Choose a shorter date range.");
      }
      if (current.length >= MAX_ALERTS) {
        throw new Error("You can save up to " + MAX_ALERTS + " alerts. Delete one to add another.");
      }
      const duplicate = current.some((a) =>
        a.origin === input.origin && a.destination === input.destination &&
        a.target_price_pkr === input.target_price_pkr &&
        a.date_from === input.date_from && a.date_to === input.date_to,
      );
      if (duplicate) throw new Error("You already have this alert.");
      const id = globalThis.crypto?.randomUUID?.() ?? Date.now() + "-" + Math.random().toString(36).slice(2);
      const alert: SavedAlert = { ...input, id };
      const body = await checkAlerts([alert]);
      const checked = body.results[0];
      if (!checked) throw new Error("Could not check this alert. Please try again.");
      if (!store([alert, ...alertsRef.current])) return false;
      setChecked({ ...resultsRef.current, [alert.id]: checked });
      setNotice("Alert saved in this browser.");
      notify([checked]);
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create this alert.");
      return false;
    } finally {
      end();
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (when === "single" && !from) { setError("Choose a departure date."); return; }
    if (when === "range" && (!from || !to)) { setError("Choose both the start and end dates."); return; }
    void add({
      origin,
      destination,
      target_price_pkr: Number(target),
      date_from: when === "any" ? null : from,
      date_to: when === "any" ? null : when === "single" ? from : to,
    }).then((saved) => { if (saved) setTarget(""); });
  }

  function remove(id: string) {
    if (busyRef.current) return;
    setError(null);
    setNotice("");
    if (!store(alertsRef.current.filter((a) => a.id !== id))) return;
    const next = { ...resultsRef.current };
    delete next[id];
    setChecked(next);
    setNotice("Alert deleted.");
  }

  function savePreference(enabled: boolean) {
    notifyRef.current = enabled;
    setNotifications(enabled);
    try {
      localStorage.setItem(NOTIFY_KEY, String(enabled));
    } catch {
      // The preference still applies for this visit.
    }
  }

  async function toggleNotifications() {
    setError(null);
    if (notifyRef.current) {
      savePreference(false);
      return;
    }
    if (!("Notification" in window)) {
      setError("This browser does not support notifications. Your alerts will still appear here.");
      return;
    }
    try {
      const permission = Notification.permission === "default"
        ? await Notification.requestPermission()
        : Notification.permission;
      if (permission !== "granted") {
        savePreference(false);
        setError("Notifications are not allowed. Your alerts will still appear here. You can change this in your browser settings.");
        return;
      }
      savePreference(true);
      notify(Object.values(resultsRef.current));
    } catch {
      setError("Could not enable browser notifications. Your alerts will still appear here.");
    }
  }

  const latest = useRef({ refresh, add });
  latest.current = { refresh, add };

  useEffect(() => {
    const onPageShow = (event: PageTransitionEvent) => {
      if (event.persisted) {
        notified.current.clear();
        void latest.current.refresh();
      }
    };
    const onStorage = (event: StorageEvent) => {
      if (event.key === STORAGE_KEY && !busyRef.current) {
        const next = loadAlerts();
        alertsRef.current = next;
        setAlerts(next);
        setChecked({});
        void latest.current.refresh();
      }
      if (event.key === NOTIFY_KEY) {
        const enabled = initialNotifications();
        notifyRef.current = enabled;
        setNotifications(enabled);
      }
    };
    const onSave = async (event: Event) => {
      const a = (event as CustomEvent<AlertResult>).detail;
      for (let i = 0; i < 100 && busyRef.current; i++) {
        await new Promise((resolve) => setTimeout(resolve, 100));
      }
      setOrigin(a.origin);
      setDestination(a.destination);
      setWhen(!a.date_from && !a.date_to ? "any" : a.date_from && a.date_from !== a.date_to ? "range" : "single");
      setFrom(a.date_from || "");
      setTo(a.date_to || "");
      const saved = await latest.current.add({
        origin: a.origin,
        destination: a.destination,
        target_price_pkr: a.target_price_pkr,
        date_from: a.date_from,
        date_to: a.date_to,
      });
      if (saved) setTarget("");
    };
    if (!started.current) {
      started.current = true;
      void latest.current.refresh();
    }
    window.addEventListener("pageshow", onPageShow);
    window.addEventListener("storage", onStorage);
    window.addEventListener(SAVE_AGENT_ALERT, onSave);
    return () => {
      window.removeEventListener("pageshow", onPageShow);
      window.removeEventListener("storage", onStorage);
      window.removeEventListener(SAVE_AGENT_ALERT, onSave);
    };
  }, []);

  useEffect(() => { onCountChange(alerts.length); }, [alerts.length, onCountChange]);

  const city = (code: string) => airports.find((a) => a.iata_code === code)?.municipality ?? code;
  const upcomingSaved = (savedDateList ? savedDateList.map((date) => ({ days: 0, date })) : SNAPSHOT_DATES).filter((d) => d.date >= pakistanDate());

  return (
    <section className="panel price-alerts" id="price-alerts" hidden={hidden} aria-labelledby="price-alerts-title">
      <div className="alerts-heading">
        <div>
          <p className="eyebrow">Price-drop alerts</p>
          <h2 id="price-alerts-title">My alerts <span className="alerts-count">{alerts.length}</span></h2>
          <p className="muted">Set the price you want to pay. We'll show you when a fare is below it.</p>
        </div>
        <button type="button" className="secondary-button" onClick={toggleNotifications} aria-pressed={notifications}>
          {notifications ? "Turn off browser notifications" : "Enable browser notifications"}
        </button>
      </div>

      <div className="alerts-info">
        <p><strong>Saved only in this browser.</strong> Alerts are checked when you open or reload the site, when you create an alert, or when you click Check now. Nothing checks fares while the site is closed.</p>
        <p>
          {liveAvailable
            ? "Live data is enabled. Checks refresh fares from Google Flights and reuse recent live results for up to 30 minutes."
            : "Alerts compare against saved fares from the newest saved snapshot" + (latestSaved ? " (collected " + latestSaved + " PKT)" : "") + ". Saved fares are not live prices. / Alerts sab se naye saved snapshot ke fares se compare hote hain."}
        </p>
      </div>

      <form className="alerts-form" onSubmit={submit}>
        <h3>Create an alert</h3>
        <div className="alerts-fields">
          <label>From
            <select value={origin} onChange={(e) => setOrigin(e.target.value)} aria-label="Alert origin">
              {airports.length ? airports.map((a) => <option key={a.iata_code} value={a.iata_code}>{a.municipality} ({a.iata_code})</option>) : <option value={origin}>{origin}</option>}
            </select>
          </label>
          <label>To
            <select value={destination} onChange={(e) => setDestination(e.target.value)} aria-label="Alert destination">
              {airports.length ? airports.map((a) => <option key={a.iata_code} value={a.iata_code}>{a.municipality} ({a.iata_code})</option>) : <option value={destination}>{destination}</option>}
            </select>
          </label>
          <label>Travel dates
            <select value={when} onChange={(e) => setWhen(e.target.value as "any" | "single" | "range")} aria-label="Alert travel dates">
              <option value="any">Any date</option>
              <option value="single">One date</option>
              <option value="range">Date range</option>
            </select>
          </label>
          {when !== "any" && (
            <label>{when === "single" ? "Departure date" : "Start date"}
              <input type="date" required min={pakistanDate()} value={from} onChange={(e) => setFrom(e.target.value)} />
            </label>
          )}
          {when === "range" && (
            <label>End date
              <input type="date" required min={from || pakistanDate()} value={to} onChange={(e) => setTo(e.target.value)} />
            </label>
          )}
          <label>Target price (PKR)
            <input type="number" inputMode="numeric" required min={1} max={10000000} step={1} value={target} onChange={(e) => setTarget(e.target.value)} placeholder="e.g. 20000" />
          </label>
          <button type="submit" className="alerts-create" disabled={busy}>Create alert</button>
        </div>
        <div className="alerts-hint muted">
          {liveAvailable ? (
            <span>One-way fare per traveller. "Any date" checks the flight date 7 days from today. Live date ranges can cover up to 7 days.</span>
          ) : (
            <>
              <span>
                One-way fare per traveller. Only exact dates in the saved snapshot can be checked.
                {upcomingSaved.length === 0 && " All saved snapshot dates have passed."}
                {upcomingSaved.length > 0 && when === "any" && " Upcoming saved dates: " + upcomingSaved.map((d) => d.date).join(", ") + "."}
              </span>
              {when !== "any" && upcomingSaved.length > 0 && (
                <div className="alerts-date-chips">
                  <span>Saved dates:</span>
                  {upcomingSaved.map((d) => (
                    <button type="button" key={d.date} onClick={() => {
                      if (when === "range" && from && !to && d.date >= from) setTo(d.date);
                      else { setFrom(d.date); if (when === "range") setTo(""); }
                    }}>{shortDate(d.date)} {d.date.slice(0, 4)}</button>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      </form>

      {error && <div className="alerts-error" role="alert">{error}</div>}
      <div className="alerts-list-head">
        <h3>Saved alerts</h3>
        <div>
          <span role="status" className="muted text-sm">{busy ? "Checking fares…" : notice}</span>
          {alerts.length > 0 && <button type="button" className="secondary-button" onClick={() => void refresh()} disabled={busy}>Check now</button>}
        </div>
      </div>

      {alerts.length === 0 ? (
        <div className="alerts-empty muted">No alerts yet. Choose a route and a target price above to create your first alert.</div>
      ) : (
        <div className="alerts-list">
          {alerts.map((a) => {
            const r = results[a.id];
            return (
              <article key={a.id} className={r?.status === "below_target" ? "price-alert-card is-below" : "price-alert-card"} data-testid="price-alert" data-status={r?.status ?? "pending"}>
                <div className="price-alert-top">
                  <div>
                    <h4>{city(a.origin)} → {city(a.destination)}</h4>
                    <p className="muted text-sm">{a.origin} → {a.destination} · {describeDates(a)}</p>
                  </div>
                  <button type="button" className="alerts-delete" disabled={busy} onClick={() => remove(a.id)} aria-label={"Delete alert " + a.origin + " to " + a.destination + ", target " + pkr(a.target_price_pkr)}>Delete</button>
                </div>
                <p className="alerts-target">Target: below <strong>{pkr(a.target_price_pkr)}</strong></p>
                <p className="price-alert-status">{r ? r.message : busy ? "Checking fares…" : "Not checked yet. Click Check now to try again."}</p>
                {r && (
                  <div className="price-alert-source muted">
                    <p>{r.source_label}</p>
                    {r.freshness_line && <p className="muted text-xs" data-testid="alert-freshness">{r.freshness_line}{r.cheapest?.source_label ? " · " + r.cheapest.source_label : ""}</p>}
                    {r.dates_checked.length > 0 && <p>Dates checked: {r.dates_checked.join(", ")}</p>}
                  </div>
                )}
                {r?.status === "below_target" && r.cheapest && (
                  <div className="price-alert-buy"><BuyTicket offer={r.cheapest} compact /></div>
                )}
                {r?.cheaper_alternatives && <CheaperAlternatives suggestion={r.cheaper_alternatives} />}
              </article>
            );
          })}
        </div>
      )}
      <p className="alerts-footer muted">Browser notifications are optional. When enabled, they appear if an opened page finds a flight below your target, or a bus or train within your budget. Fares can change before you pay; confirm the final price on the booking website.</p>
    </section>
  );
}
