// Periodo que muestra la app: un día, una semana (lunes a domingo), un mes, un año, todo o un rango.
import { monthLabel, todayIso } from "./store";

export type PeriodKind = "day" | "week" | "month" | "year" | "all" | "range";

export interface Period {
  kind: PeriodKind;
  anchor: string; // fecha ISO dentro del periodo (para día, semana, mes y año)
  from?: string; // solo rango
  to?: string;
}

export const PERIOD_KINDS: { kind: PeriodKind; label: string }[] = [
  { kind: "day", label: "Día" },
  { kind: "week", label: "Semana" },
  { kind: "month", label: "Mes" },
  { kind: "year", label: "Año" },
  { kind: "all", label: "Todo" },
  { kind: "range", label: "Rango" },
];

const iso = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const parse = (s: string) => {
  const [y, m, d] = s.split("-").map(Number);
  return new Date(y, m - 1, d);
};
const addDays = (s: string, n: number) => {
  const d = parse(s);
  d.setDate(d.getDate() + n);
  return iso(d);
};
const monday = (s: string) => addDays(s, -((parse(s).getDay() + 6) % 7));

// Primer y último día (inclusive). null = sin límite (Todo).
export function periodRange(p: Period): { from: string; to: string } | null {
  const d = parse(p.anchor);
  switch (p.kind) {
    case "day":
      return { from: p.anchor, to: p.anchor };
    case "week": {
      const from = monday(p.anchor);
      return { from, to: addDays(from, 6) };
    }
    case "month":
      return { from: iso(new Date(d.getFullYear(), d.getMonth(), 1)), to: iso(new Date(d.getFullYear(), d.getMonth() + 1, 0)) };
    case "year":
      return { from: `${d.getFullYear()}-01-01`, to: `${d.getFullYear()}-12-31` };
    case "range":
      return p.from && p.to ? { from: p.from, to: p.to } : null;
    default:
      return null;
  }
}

export function inPeriod(p: Period, date: string): boolean {
  const r = periodRange(p);
  return !r || (date >= r.from && date <= r.to);
}

// Todo y Rango no se desplazan con las flechas ni con el swipe.
export const canShift = (p: Period) => p.kind !== "all" && p.kind !== "range";

export function shiftPeriod(p: Period, delta: number): Period {
  const d = parse(p.anchor);
  switch (p.kind) {
    case "day":
      return { ...p, anchor: addDays(p.anchor, delta) };
    case "week":
      return { ...p, anchor: addDays(p.anchor, 7 * delta) };
    case "month":
      return { ...p, anchor: iso(new Date(d.getFullYear(), d.getMonth() + delta, 1)) };
    case "year":
      return { ...p, anchor: iso(new Date(d.getFullYear() + delta, 0, 1)) };
    default:
      return p;
  }
}

const dayFmt = new Intl.DateTimeFormat("es-ES", { weekday: "short", day: "numeric", month: "short" });
const shortFmt = new Intl.DateTimeFormat("es-ES", { day: "numeric", month: "short" });
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const clean = (s: string) => s.replace(/[.,]/g, "");

// Texto del periodo. `short` para los vecinos que asoman a los lados.
export function periodLabel(p: Period, short = false): string {
  const today = todayIso();
  const year = today.slice(0, 4);
  const r = periodRange(p);
  const withYear = (from: string, to: string) => from.slice(0, 4) !== year || to.slice(0, 4) !== year;
  switch (p.kind) {
    case "day": {
      if (p.anchor === today) return "Hoy";
      if (p.anchor === addDays(today, -1)) return "Ayer";
      if (p.anchor === addDays(today, 1)) return "Mañana";
      const text = cap(clean(dayFmt.format(parse(p.anchor))));
      return !short && p.anchor.slice(0, 4) !== year ? `${text} ${p.anchor.slice(0, 4)}` : text;
    }
    case "week": {
      const { from, to } = r!;
      if (from <= today && today <= to) return "Esta semana";
      const sameMonth = from.slice(0, 7) === to.slice(0, 7);
      const text = sameMonth
        ? `${parse(from).getDate()}–${clean(shortFmt.format(parse(to)))}`
        : `${clean(shortFmt.format(parse(from)))} – ${clean(shortFmt.format(parse(to)))}`;
      return !short && withYear(from, to) ? `${text} ${to.slice(0, 4)}` : text;
    }
    case "month":
      return monthLabel(p.anchor.slice(0, 7), !short && p.anchor.slice(0, 4) !== year);
    case "year":
      return p.anchor.slice(0, 4);
    case "all":
      return "Todo";
    case "range": {
      if (!r) return "Rango";
      const fmt = (s: string) => clean(shortFmt.format(parse(s))) + (withYear(r.from, r.to) ? ` ${s.slice(2, 4)}` : "");
      return `${fmt(r.from)} – ${fmt(r.to)}`;
    }
  }
}

// Clave estable del periodo, para animaciones y para recordar el scroll de la lista.
export const periodKey = (p: Period) => {
  const r = periodRange(p);
  return `${p.kind}:${r ? `${r.from}_${r.to}` : "all"}`;
};

// Recuerda el tipo de periodo elegido (no el rango concreto) entre visitas.
const KIND_KEY = "vbh-money-period";

export function initialPeriod(): Period {
  const saved = localStorage.getItem(KIND_KEY) as PeriodKind | null;
  const kind = saved && saved !== "range" && PERIOD_KINDS.some((k) => k.kind === saved) ? saved : "month";
  return { kind, anchor: todayIso() };
}

export function rememberKind(kind: PeriodKind) {
  if (kind !== "range") localStorage.setItem(KIND_KEY, kind);
}
