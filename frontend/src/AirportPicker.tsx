import { useEffect, useRef, useState } from "react";
import type { Airport } from "./types";

type Props = {
  airports: Airport[];
  value: string;
  other: string;
  side: "from" | "to";
  dataRoutes: string[];
  onChange: (code: string) => void;
  label: string;
};

export default function AirportPicker({ airports, value, other, side, dataRoutes, onChange, label }: Props) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const box = useRef<HTMLDivElement>(null);
  const current = airports.find((a) => a.iata_code === value);
  const display = current ? current.municipality + " (" + current.iata_code + ")" : value;

  useEffect(() => {
    function close(e: MouseEvent) {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  const q = text.trim().toLowerCase();
  const options = airports
    .filter((a) => a.iata_code !== other)
    .filter((a) => !q || a.iata_code.toLowerCase().includes(q) || a.municipality.toLowerCase().includes(q) || a.name.toLowerCase().includes(q))
    .map((a) => {
      const route = side === "from" ? a.iata_code + "-" + other : other + "-" + a.iata_code;
      const hasData = dataRoutes.length === 0 || dataRoutes.includes(route);
      return { a, hasData };
    })
    .sort((x, y) => Number(y.hasData) - Number(x.hasData) || x.a.municipality.localeCompare(y.a.municipality));

  return (
    <div className="airport-picker" ref={box}>
      <input
        type="text"
        role="combobox"
        aria-expanded={open}
        aria-label={label}
        autoComplete="off"
        value={open ? text : display}
        placeholder="City or code, e.g. Lahore or LHE"
        onFocus={() => { setOpen(true); setText(""); }}
        onChange={(e) => { setText(e.target.value); setOpen(true); }}
        onKeyDown={(e) => {
          if (e.key === "Escape") setOpen(false);
          if (e.key === "Enter") {
            e.preventDefault();
            const first = options[0];
            if (open && first) { onChange(first.a.iata_code); setOpen(false); }
          }
        }}
      />
      {open && (
        <ul className="airport-list" role="listbox" aria-label={label + " airports"}>
          {options.map(({ a, hasData }) => (
            <li key={a.iata_code}>
              <button
                type="button"
                role="option"
                aria-selected={a.iata_code === value}
                className={hasData ? "" : "no-data"}
                onClick={() => { onChange(a.iata_code); setOpen(false); }}
              >
                <span>{a.municipality} ({a.iata_code})</span>
                {!hasData && <small>No saved fares</small>}
              </button>
            </li>
          ))}
          {!options.length && <li className="muted text-sm airport-none">No airport matches. Try a city name or 3-letter code.</li>}
        </ul>
      )}
    </div>
  );
}
