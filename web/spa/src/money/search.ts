// Buscador de movimientos, común a la app y a la web. Se busca en local (la app funciona sin conexión).
//
// Una sola caja de texto; cada palabra es un filtro y deben cumplirse todos:
//   mercadona         texto en la nota o en el nombre de la categoría (sin tildes ni mayúsculas)
//   >50  <20  >=10    importe en euros (también 12,5)
//   12,50             importe exacto
//   noviembre / nov   mes (de cualquier año, o del año que le siga: "nov 2025")
//   2025              año
//   12/11  12/11/2025  11/2025  2025-11  2025-11-12   fechas
//   gasto / ingreso / apartado    tipo de movimiento

import { categoryById } from "./categories";
import type { Txn } from "./store";

const MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
  "noviembre", "diciembre"];
const TYPE_WORDS: Record<string, Txn["type"]> = {
  gasto: "expense", gastos: "expense", ingreso: "income", ingresos: "income",
  apartado: "set_aside", apartados: "set_aside",
};

const fold = (s: string) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
const euros = (s: string) => Math.round(Number(s.replace(/\./g, "").replace(",", ".")) * 100);

type Test = (t: Txn) => boolean;

export interface ParsedQuery {
  tests: Test[];
  labels: string[]; // lo que se ha entendido, para mostrarlo
}

export function parseQuery(query: string): ParsedQuery {
  const tokens = fold(query).trim().split(/\s+/).filter(Boolean);
  const tests: Test[] = [];
  const labels: string[] = [];
  const pad = (n: string | number) => String(n).padStart(2, "0");

  for (let i = 0; i < tokens.length; i++) {
    const tok = tokens[i];
    let m: RegExpMatchArray | null;

    if ((m = tok.match(/^(>=|<=|>|<)(\d+(?:[.,]\d{1,2})?)$/))) {
      const [op, value] = [m[1], euros(m[2])];
      tests.push((t) => (op === ">" ? t.cents > value : op === "<" ? t.cents < value : op === ">=" ? t.cents >= value : t.cents <= value));
      labels.push(`importe ${op} ${m[2]} €`);
    } else if ((m = tok.match(/^(\d{4})-(\d{2})(?:-(\d{2}))?$/))) {
      const prefix = m[3] ? `${m[1]}-${m[2]}-${m[3]}` : `${m[1]}-${m[2]}`;
      tests.push((t) => t.date.startsWith(prefix));
      labels.push(`fecha ${prefix}`);
    } else if ((m = tok.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/))) {
      const iso = `${m[3]}-${pad(m[2])}-${pad(m[1])}`;
      tests.push((t) => t.date === iso);
      labels.push(`día ${m[1]}/${m[2]}/${m[3]}`);
    } else if ((m = tok.match(/^(\d{1,2})\/(\d{4})$/))) {
      const prefix = `${m[2]}-${pad(m[1])}`;
      tests.push((t) => t.date.startsWith(prefix));
      labels.push(`mes ${m[1]}/${m[2]}`);
    } else if ((m = tok.match(/^(\d{1,2})\/(\d{1,2})$/))) {
      const suffix = `-${pad(m[2])}-${pad(m[1])}`;
      tests.push((t) => t.date.endsWith(suffix));
      labels.push(`día ${m[1]}/${m[2]}`);
    } else if ((m = tok.match(/^(19|20)\d{2}$/))) {
      tests.push((t) => t.date.startsWith(tok));
      labels.push(`año ${tok}`);
    } else if (tok.length >= 3 && MONTHS.some((name) => name.startsWith(tok))) {
      const month = pad(MONTHS.findIndex((name) => name.startsWith(tok)) + 1);
      const year = tokens[i + 1]?.match(/^(19|20)\d{2}$/) ? tokens[++i] : null;
      tests.push((t) => t.date.slice(5, 7) === month && (!year || t.date.startsWith(year)));
      labels.push(`${MONTHS[Number(month) - 1]}${year ? ` ${year}` : ""}`);
    } else if ((m = tok.match(/^\d+(?:[.,]\d{1,2})?$/))) {
      const value = euros(tok);
      tests.push((t) => t.cents === value);
      labels.push(`importe ${tok} €`);
    } else if (TYPE_WORDS[tok]) {
      const type = TYPE_WORDS[tok];
      tests.push((t) => t.type === type);
      labels.push(tok);
    } else {
      tests.push((t) => fold(`${t.note} ${categoryById(t.category)?.name ?? t.category}`).includes(tok));
      labels.push(`«${tok}»`);
    }
  }
  return { tests, labels };
}

export function searchTxns(txns: Txn[], query: string): { results: Txn[]; labels: string[] } {
  const { tests, labels } = parseQuery(query);
  if (!tests.length) return { results: [], labels };
  const results = txns
    .filter((t) => tests.every((test) => test(t)))
    .sort((a, b) => (a.date < b.date ? 1 : a.date > b.date ? -1 : 0));
  return { results, labels };
}

export const SEARCH_EXAMPLES = ["mercadona", ">50", "nov 2025", "horus <20", "12/11", "ingreso 2026"];
