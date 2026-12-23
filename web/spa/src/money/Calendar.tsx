import { IconChevronLeft, IconChevronRight, IconChevronsLeft, IconChevronsRight } from "@tabler/icons-react";
import { useState } from "react";
import { inPeriod, type Period } from "./period";
import { monthLabel, shiftMonth, todayIso } from "./store";

const WEEKDAYS = ["L", "M", "X", "J", "V", "S", "D"];

// Mes con sus días, de lunes a domingo. Marca lo que se está viendo y el día de hoy.
export default function Calendar({ period, onPick }: { period: Period; onPick: (date: string) => void }) {
  const today = todayIso();
  const free = period.kind === "all" || period.kind === "range";
  const [month, setMonth] = useState((free ? today : period.anchor).slice(0, 7));
  const [y, m] = month.split("-").map(Number);
  const offset = (new Date(y, m - 1, 1).getDay() + 6) % 7;
  const days = Array.from({ length: new Date(y, m, 0).getDate() }, (_, i) => `${month}-${String(i + 1).padStart(2, "0")}`);
  const go = (delta: number) => setMonth(shiftMonth(month, delta));

  return (
    <div className="money-cal">
      <div className="money-cal-head">
        <button onClick={() => go(-12)} aria-label="Año anterior"><IconChevronsLeft size={20} /></button>
        <button onClick={() => go(-1)} aria-label="Mes anterior"><IconChevronLeft size={20} /></button>
        <strong>{monthLabel(month, true)}</strong>
        <button onClick={() => go(1)} aria-label="Mes siguiente"><IconChevronRight size={20} /></button>
        <button onClick={() => go(12)} aria-label="Año siguiente"><IconChevronsRight size={20} /></button>
      </div>
      <div className="money-cal-grid">
        {WEEKDAYS.map((d) => <span key={d}>{d}</span>)}
        {days.map((d, i) => (
          <button key={d} style={i === 0 ? { gridColumnStart: offset + 1 } : undefined} onClick={() => onPick(d)}
            aria-current={d === today ? "date" : undefined}
            className={`${!free && inPeriod(period, d) ? "is-shown" : ""} ${d === today ? "is-today" : ""}`}>
            {i + 1}
          </button>
        ))}
      </div>
    </div>
  );
}
