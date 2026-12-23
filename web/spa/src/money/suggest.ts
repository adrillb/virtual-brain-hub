// Sugerencias al escribir la nota de un movimiento, sacadas de los anteriores (en local, sin conexión).

import { fold } from "./search";
import type { Txn } from "./store";

export interface Suggestion {
  note: string;
  category: string;
  cents: number; // el importe de la última vez
}

const MAX = 5;
const HALF_LIFE_DAYS = 90; // lo de hace tres meses pesa la mitad que lo de hoy

// Agrupa los movimientos por nota (sin tildes ni mayúsculas) y categoría, y ordena por lo que más se
// repite y más reciente es. Con categoría elegida, solo salen las suyas. `text` vacío = las habituales.
export function suggest(txns: Txn[], type: Txn["type"], text: string, category?: string, today = new Date()): Suggestion[] {
  const words = fold(text).trim().split(/\s+/).filter(Boolean);
  const groups = new Map<string, { last: Txn; score: number; count: number }>();
  for (const t of txns) {
    const key = fold(t.note).trim();
    if (t.type !== type || !key || (category && t.category !== category)) continue;
    // Cada palabra escrita tiene que empezar alguna palabra de la nota.
    const parts = key.split(/\s+/);
    if (!words.every((w) => parts.some((p) => p.startsWith(w)))) continue;
    const days = Math.max(0, (today.getTime() - new Date(`${t.date}T12:00`).getTime()) / 86_400_000);
    const weight = 0.5 ** (days / HALF_LIFE_DAYS);
    const id = `${key}|${t.category}`;
    const g = groups.get(id);
    if (!g) groups.set(id, { last: t, score: weight, count: 1 });
    else {
      g.score += weight;
      g.count++;
      if (t.date > g.last.date) g.last = t;
    }
  }
  return [...groups.values()]
    // Sin escribir nada, solo lo que se ha repetido.
    .filter((g) => words.length > 0 || g.count > 1)
    .sort((a, b) => b.score - a.score)
    .slice(0, MAX)
    .map(({ last }) => ({ note: last.note, category: last.category, cents: last.cents }))
    // Lo que ya está escrito tal cual no aporta nada si es lo único.
    .filter((s, _, all) => all.length > 1 || fold(s.note).trim() !== fold(text).trim());
}
