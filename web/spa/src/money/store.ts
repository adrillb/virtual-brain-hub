// Prototipo: los movimientos se guardan solo en este dispositivo (localStorage).
// En la versión real irán a finances-svc en la Pi.

import { useCallback, useEffect, useState } from "react";
import { categoryFromMonefy } from "./categories";

export interface Txn {
  id: string;
  date: string; // YYYY-MM-DD (fecha local)
  type: "expense" | "income";
  category: string;
  cents: number; // siempre positivo
  note: string;
}

const KEY = "vbh-money-v1";

function load(): Txn[] {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? "[]");
  } catch {
    return [];
  }
}

function save(txns: Txn[]) {
  localStorage.setItem(KEY, JSON.stringify(txns));
}

const newId = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`);

export function useTxns() {
  const [txns, setTxns] = useState<Txn[]>(load);

  useEffect(() => {
    // Otra pestaña o la app instalada pueden cambiar los datos.
    const onStorage = (e: StorageEvent) => e.key === KEY && setTxns(load());
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, []);

  const update = useCallback((fn: (prev: Txn[]) => Txn[]) => {
    setTxns((prev) => {
      const next = fn(prev);
      save(next);
      return next;
    });
  }, []);

  return {
    txns,
    add: (t: Omit<Txn, "id">) => update((prev) => [...prev, { ...t, id: newId() }]),
    remove: (id: string) => update((prev) => prev.filter((t) => t.id !== id)),
    replaceAll: (next: Txn[]) => update(() => next),
  };
}

// --- Importar el CSV exportado de Monefy -------------------------------------------------------

function parseCsvLine(line: string): string[] {
  const out: string[] = [];
  let cur = "";
  let quoted = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (quoted) {
      if (ch === '"' && line[i + 1] === '"') {
        cur += '"';
        i++;
      } else if (ch === '"') quoted = false;
      else cur += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === ",") {
      out.push(cur);
      cur = "";
    } else cur += ch;
  }
  out.push(cur);
  return out;
}

// Monefy: date,account,category,amount,currency,converted amount,currency,description
// Fechas dd/mm/yyyy; importes con punto decimal y negativos para gastos.
// Los importes se toman tal cual como euros (el prototipo no convierte divisas).
export function parseMonefyCsv(text: string): Txn[] {
  const lines = text.replace(/^\uFEFF/, "").split(/\r?\n/).filter((l) => l.trim());
  const header = parseCsvLine(lines[0]).map((h) => h.trim().toLowerCase());
  const col = (name: string) => header.indexOf(name);
  const [iDate, iCat, iAmount, iDesc] = [col("date"), col("category"), col("amount"), col("description")];
  if (iDate < 0 || iCat < 0 || iAmount < 0) throw new Error("No parece un CSV de Monefy (faltan date, category o amount)");

  const txns: Txn[] = [];
  for (const line of lines.slice(1)) {
    const cells = parseCsvLine(line);
    const m = cells[iDate]?.trim().match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/);
    const amount = Number(cells[iAmount]?.replace(/[^\d.-]/g, ""));
    if (!m || !Number.isFinite(amount) || amount === 0) continue;
    const isIncome = amount > 0;
    txns.push({
      id: newId(),
      date: `${m[3]}-${m[2].padStart(2, "0")}-${m[1].padStart(2, "0")}`,
      type: isIncome ? "income" : "expense",
      category: categoryFromMonefy(cells[iCat] ?? "", isIncome).id,
      cents: Math.round(Math.abs(amount) * 100),
      note: iDesc >= 0 ? (cells[iDesc] ?? "").trim() : "",
    });
  }
  return txns;
}

// --- Utilidades ---------------------------------------------------------------------------------

export const todayIso = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

export const monthKey = (iso: string) => iso.slice(0, 7);

export function shiftMonth(key: string, delta: number): string {
  const [y, m] = key.split("-").map(Number);
  const d = new Date(y, m - 1 + delta, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

const monthFmt = new Intl.DateTimeFormat("es-ES", { month: "long" });
const monthYearFmt = new Intl.DateTimeFormat("es-ES", { month: "long", year: "numeric" });

export function monthLabel(key: string, withYear: boolean): string {
  const [y, m] = key.split("-").map(Number);
  const text = (withYear ? monthYearFmt : monthFmt).format(new Date(y, m - 1, 1));
  return text.charAt(0).toUpperCase() + text.slice(1);
}

// "2.066" y ",92 €" por separado: los céntimos se pintan más pequeños.
export function splitEuros(cents: number): { whole: string; decimals: string } {
  const sign = cents < 0 ? "-" : "";
  const abs = Math.abs(cents);
  // "always": en español los números de 4 cifras no llevan punto por defecto (2066 en vez de 2.066).
  const whole = new Intl.NumberFormat("es-ES", { useGrouping: "always" } as unknown as Intl.NumberFormatOptions).format(
    Math.floor(abs / 100),
  );
  return { whole: `${sign}${whole}`, decimals: `,${String(abs % 100).padStart(2, "0")} €` };
}
