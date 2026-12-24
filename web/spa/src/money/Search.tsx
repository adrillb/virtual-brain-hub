// Buscador de la app: busca en todos los meses, en local (funciona sin conexión).

import { IconArrowLeft, IconSearch, IconX } from "@tabler/icons-react";
import { useDeferredValue, useEffect, useMemo, useRef, useState } from "react";
import { categoryById } from "./categories";
import Money from "./MoneyText";
import { SEARCH_EXAMPLES, searchTxns } from "./search";
import type { Txn } from "./store";

const MAX_SHOWN = 200;
const dayFmt = new Intl.DateTimeFormat("es-ES", { day: "numeric", month: "short", year: "numeric" });
const asDate = (iso: string) => new Date(Number(iso.slice(0, 4)), Number(iso.slice(5, 7)) - 1, Number(iso.slice(8, 10)));

function Row({ t, onSelect }: { t: Txn; onSelect: (t: Txn) => void }) {
  const c = categoryById(t.category);
  return (
    <button className="money-row money-search-row" onClick={() => onSelect(t)}>
      {c && <c.icon size={30} stroke={1.3} color={c.color} />}
      <span className="money-row-name">
        {t.note || c?.name || t.category}
        <small>{c?.name} · {dayFmt.format(asDate(t.date))}</small>
      </span>
      <Money value={t.cents} className={`money-search-amount is-${t.type.replace("_", "-")}`} />
    </button>
  );
}

// Gastos marcados «Por repartir», del más antiguo al más reciente: al tocar uno se abre para poner la cifra final.
export function SplitList({ txns, onClose, onSelect }: { txns: Txn[]; onClose: () => void; onSelect: (t: Txn) => void }) {
  return (
    <div className="money-sheet">
      <header className="money-sheet-header">
        <button className="money-icon-btn" onClick={onClose} aria-label="Volver">
          <IconArrowLeft size={26} stroke={1.8} />
        </button>
        <span className="money-sheet-title" style={{ marginRight: "auto" }}>Por repartir</span>
      </header>
      <div className="money-settings-body">
        <p className="money-hint">
          {txns.length ? "Cuentan con el importe que tienen ahora. Toca uno para poner la cifra final." : "No queda ningún gasto por repartir."}
        </p>
        {txns.map((t) => <Row key={t.id} t={t} onSelect={onSelect} />)}
      </div>
    </div>
  );
}

export default function Search({ txns, onClose, onSelect }: {
  txns: Txn[];
  onClose: () => void;
  onSelect: (t: Txn) => void;
}) {
  const [query, setQuery] = useState("");
  const deferred = useDeferredValue(query);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => input.current?.focus(), []);

  const { results, labels } = useMemo(() => searchTxns(txns, deferred), [txns, deferred]);
  const totals = useMemo(() => {
    const sum = { expense: 0, income: 0, set_aside: 0 };
    for (const t of results) sum[t.type] += t.cents;
    return sum;
  }, [results]);

  return (
    <div className="money-sheet money-search">
      <header className="money-sheet-header">
        <button className="money-icon-btn" onClick={onClose} aria-label="Volver">
          <IconArrowLeft size={26} stroke={1.8} />
        </button>
        <label className="money-search-box">
          <IconSearch size={20} stroke={1.8} />
          <input ref={input} value={query} onChange={(e) => setQuery(e.currentTarget.value)} placeholder="Buscar: texto, fecha, >50…"
            enterKeyHint="search" aria-label="Buscar movimientos" />
          {query && (
            <button onClick={() => setQuery("")} aria-label="Borrar búsqueda"><IconX size={18} /></button>
          )}
        </label>
      </header>

      <div className="money-settings-body">
        {!query.trim() ? (
          <>
            <p className="money-hint">
              Busca por texto de la nota o categoría, por fecha o por importe. Puedes combinarlos.
            </p>
            <div className="money-search-examples">
              {SEARCH_EXAMPLES.map((ex) => (
                <button key={ex} onClick={() => setQuery(ex)}>{ex}</button>
              ))}
            </div>
          </>
        ) : (
          <>
            <p className="money-hint">
              {labels.join(" · ")} — <strong>{results.length}</strong> {results.length === 1 ? "movimiento" : "movimientos"}
            </p>
            {results.length > 0 && (
              <div className="money-search-totals">
                {totals.expense > 0 && <span className="is-expense">Gastos <Money value={totals.expense} /></span>}
                {totals.income > 0 && <span className="is-income">Ingresos <Money value={totals.income} /></span>}
                {totals.set_aside > 0 && <span className="is-set-aside">Apartado <Money value={totals.set_aside} /></span>}
              </div>
            )}
            {results.slice(0, MAX_SHOWN).map((t) => <Row key={t.id} t={t} onSelect={onSelect} />)}
            {results.length > MAX_SHOWN && (
              <p className="money-empty-text">Se muestran {MAX_SHOWN} de {results.length}. Afina la búsqueda para ver el resto.</p>
            )}
            {results.length === 0 && <p className="money-empty-text">No hay movimientos que cumplan todo eso.</p>}
          </>
        )}
      </div>
    </div>
  );
}
