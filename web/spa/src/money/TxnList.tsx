import { IconChevronDown, IconListCheck, IconScale, IconUsers } from "@tabler/icons-react";
import { useMemo, useState } from "react";
import { categoryById } from "./categories";
import Money from "./MoneyText";
import type { Txn } from "./store";

export type ListMode = "category" | "date";

const dayFmt = new Intl.DateTimeFormat("es-ES", { day: "numeric", month: "long" });
const shortDayFmt = new Intl.DateTimeFormat("es-ES", { day: "numeric", month: "short" });
const asDate = (iso: string) => {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d);
};
const DebtMark = () => <IconScale size={14} stroke={1.6} className="money-debt-mark" aria-label="Enlazado a una deuda" />;
const SplitMark = () => <IconUsers size={14} stroke={1.8} className="money-debt-mark is-split" aria-label="Por repartir" />;
const GoalMark = () => <IconListCheck size={14} stroke={1.8} className="money-debt-mark" aria-label="Enlazado a la bucket list" />;
const Marks = ({ t }: { t: Txn }) => <>{t.debt_id && <DebtMark />}{t.goal_id && <GoalMark />}{t.split_pending && <SplitMark />}</>;
const signed = (t: Txn) => (t.type === "income" ? t.cents : -t.cents);

interface Group {
  key: string;
  items: Txn[];
  total: number;
}

// Movimientos del mes agrupados por categoría (plegados) o por día (desplegados).
export default function TxnList({ mode, txns, onSelect }: {
  mode: ListMode;
  txns: Txn[];
  onSelect: (t: Txn) => void;
}) {
  const groups = useMemo<Group[]>(() => {
    const map = new Map<string, Txn[]>();
    for (const t of txns) {
      const key = mode === "category" ? t.category : t.date;
      map.set(key, [...(map.get(key) ?? []), t]);
    }
    const list = [...map.entries()].map(([key, items]) => ({
      key,
      items: items.sort((a, b) => (mode === "category" ? b.date.localeCompare(a.date) : b.cents - a.cents)),
      total: items.reduce((s, t) => s + signed(t), 0),
    }));
    return mode === "category"
      ? list.sort((a, b) => Math.abs(b.total) - Math.abs(a.total))
      : list.sort((a, b) => b.key.localeCompare(a.key));
  }, [txns, mode]);

  // Por categoría empiezan plegadas; por fecha, desplegadas.
  const [toggled, setToggled] = useState<Set<string>>(new Set());
  const isOpen = (key: string) => (mode === "date") !== toggled.has(key);
  const toggle = (key: string) =>
    setToggled((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });

  if (!groups.length) return <p className="money-empty">No hay movimientos este mes</p>;

  return (
    <div className="money-list">
      {groups.map((g, i) => {
        const c = mode === "category" ? categoryById(g.key) : undefined;
        const open = isOpen(g.key);
        return (
          <section key={g.key} className={`money-group ${open ? "open" : ""}`} style={{ animationDelay: `${Math.min(i, 10) * 25}ms` }}>
            <button className="money-group-head" onClick={() => toggle(g.key)} aria-expanded={open}>
              <IconChevronDown className="money-chevron" size={22} stroke={1.5} />
              {c && <c.icon size={44} stroke={1.2} color={c.color} />}
              <span className="money-group-name" style={c ? { color: c.color } : undefined}>
                {c ? c.name : dayFmt.format(asDate(g.key))}
              </span>
              <span className="money-badge">{g.items.length}</span>
              <Money value={g.total} className={`money-group-total ${g.total < 0 ? "money-neg" : "money-pos"}`} />
            </button>
            <div className="money-group-body">
              <div>
                {g.items.map((t) => {
                  const cat = categoryById(t.category);
                  return (
                    <button key={t.id} className="money-item" onClick={() => onSelect(t)}>
                      <span className={`money-dot is-${t.type.replace("_", "-")}`} />
                      {mode === "category" ? (
                        <>
                          <Money value={t.cents} className="money-item-amount" />
                          <span className="money-item-note"><Marks t={t} />{t.note}</span>
                          <span className="money-item-date">{shortDayFmt.format(asDate(t.date))}</span>
                        </>
                      ) : (
                        <>
                          <span className="money-item-text">
                            <span>{cat?.name ?? t.category}<Marks t={t} /></span>
                            {t.note && <small>{t.note}</small>}
                          </span>
                          <Money value={t.cents} className="money-item-amount" />
                        </>
                      )}
                    </button>
                  );
                })}
              </div>
            </div>
          </section>
        );
      })}
      <p className="money-empty">Toca un movimiento para borrarlo</p>
    </div>
  );
}
