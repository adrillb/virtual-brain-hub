// Ajustes de finanzas: presupuestos y objetivos, gastos fijos, deudas y bucket list.
// Se guardan directamente en la Pi (necesitan conexión). Un cambio de presupuesto, fijo u objetivo
// vale desde el mes actual: los meses anteriores conservan su valor.

import { IconArrowLeft, IconCheck, IconPlus, IconTrash } from "@tabler/icons-react";
import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../api";
import { askDelete } from "../dialogs";
import { EXPENSE_CATEGORIES, SET_ASIDE_CATEGORIES } from "./categories";
import Money from "./MoneyText";
import { centsToInput, newId, parseEuros, todayIso } from "./store";

export type SettingsTab = "plan" | "fixed" | "debts" | "goals";

const TABS: [SettingsTab, string][] = [
  ["plan", "Presupuesto"],
  ["fixed", "Fijos"],
  ["debts", "Deudas"],
  ["goals", "Bucket list"],
];

interface Plan {
  month: string;
  budgets: Record<string, number>;
  fixed: Record<string, number>;
  fixed_list: { name: string; cents: number }[];
  targets: { savings: number; investment: number };
}

interface Debt {
  id: string;
  creditor: string;
  initial_cents: number;
  note: string;
  paid_cents: number;
  remaining_cents: number;
  progress: number;
  payments: { id: string; date: string; cents: number; note: string; txn_id?: string | null }[];
}

interface Goal {
  id: string;
  name: string;
  price_cents: number;
  saved_cents: number; // puesto a mano
  linked_cents: number; // de los ahorros enlazados
  linked_count: number;
  done: number;
}

const errorText = (e: unknown) =>
  e instanceof ApiError && e.status !== 502 ? e.message : "Sin conexión con la Pi: inténtalo más tarde";

// Campo de euros que guarda al salir o al pulsar Intro, solo si ha cambiado.
function EuroInput({ cents, onSave, placeholder = "0,00", disabled }: {
  cents: number;
  onSave: (cents: number) => Promise<void> | void;
  placeholder?: string;
  disabled?: boolean;
}) {
  const [text, setText] = useState(cents ? centsToInput(cents) : "");
  useEffect(() => setText(cents ? centsToInput(cents) : ""), [cents]);
  const commit = () => {
    const v = parseEuros(text) ?? 0;
    if (v !== cents) onSave(v);
    else setText(cents ? centsToInput(cents) : "");
  };
  return (
    <span className="money-euro">
      <input inputMode="decimal" value={text} placeholder={placeholder} disabled={disabled}
        onChange={(e) => setText(e.currentTarget.value)} onBlur={commit}
        onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()} />
      <span>€</span>
    </span>
  );
}

export default function Settings({ initialTab, onClose, flash }: {
  initialTab: SettingsTab;
  onClose: () => void;
  flash: (msg: string) => void;
}) {
  const [tab, setTab] = useState<SettingsTab>(initialTab);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [debts, setDebts] = useState<Debt[] | null>(null);
  const [goals, setGoals] = useState<Goal[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [p, d, g] = await Promise.all([
        api.get<Plan>("/api/finances/plan"),
        api.get<{ debts: Debt[] }>("/api/finances/debts"),
        api.get<{ goals: Goal[] }>("/api/finances/goals"),
      ]);
      setPlan(p);
      setDebts(d.debts);
      setGoals(g.goals);
      setError(null);
    } catch (e) {
      setError(errorText(e));
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  // Ejecuta un guardado y aplica la respuesta; los errores salen en un aviso.
  const run = async <T,>(fn: () => Promise<T>, apply: (r: T) => void, ok?: string) => {
    try {
      apply(await fn());
      if (ok) flash(ok);
    } catch (e) {
      flash(errorText(e));
    }
  };

  const setPlanValue = (kind: "budget" | "fixed" | "target", key: string, cents: number, ok = "Guardado") =>
    run(() => api.post<Plan>("/api/finances/plan", { kind, key, cents }), setPlan, ok);

  return (
    <div className="money-sheet money-settings">
      <header className="money-sheet-header">
        <button className="money-icon-btn" onClick={onClose} aria-label="Volver">
          <IconArrowLeft size={26} stroke={1.8} />
        </button>
        <span className="money-sheet-title">Ajustes</span>
      </header>
      <nav className="money-tabs">
        {TABS.map(([id, label]) => (
          <button key={id} className={tab === id ? "active" : ""} onClick={() => setTab(id)}>{label}</button>
        ))}
      </nav>

      <div className="money-settings-body">
        {error && (
          <div className="money-settings-error">
            {error}
            <button onClick={load}>Reintentar</button>
          </div>
        )}

        {tab === "plan" && plan && (
          <>
            <p className="money-hint">Los cambios valen desde este mes; los meses anteriores conservan su valor.</p>
            <h3>Objetivo de apartado al mes</h3>
            {SET_ASIDE_CATEGORIES.map((c) => {
              const key = c.id === "to_savings" ? "savings" : "investment";
              return (
                <div key={c.id} className="money-row">
                  <c.icon size={30} stroke={1.3} color={c.color} />
                  <span className="money-row-name">{c.name}</span>
                  <EuroInput cents={plan.targets[key]} onSave={(v) => setPlanValue("target", key, v)} />
                </div>
              );
            })}
            <h3>
              Presupuesto por categoría
              <Money value={Object.values(plan.budgets).reduce((a, b) => a + b, 0)} className="money-h3-total" />
            </h3>
            {EXPENSE_CATEGORIES.map((c) => {
              const fromFixed = c.id === "house" && plan.fixed_list.length > 0;
              return (
                <div key={c.id} className="money-row">
                  <c.icon size={30} stroke={1.3} color={c.color} />
                  <span className="money-row-name">
                    {c.name}
                    {fromFixed && <small>Suma de los gastos fijos</small>}
                  </span>
                  {fromFixed ? (
                    <button className="money-row-link" onClick={() => setTab("fixed")}>
                      <Money value={plan.budgets.house ?? 0} />
                    </button>
                  ) : (
                    <EuroInput cents={plan.budgets[c.id] ?? 0} placeholder="Sin límite"
                      onSave={(v) => setPlanValue("budget", c.id, v)} />
                  )}
                </div>
              );
            })}
          </>
        )}

        {tab === "fixed" && plan && <FixedCosts plan={plan} save={setPlanValue} />}
        {tab === "debts" && debts && <Debts debts={debts} setDebts={setDebts} run={run} />}
        {tab === "goals" && goals && <Goals goals={goals} setGoals={setGoals} run={run} />}
      </div>
    </div>
  );
}

type Run = <T>(fn: () => Promise<T>, apply: (r: T) => void, ok?: string) => Promise<void>;

function FixedCosts({ plan, save }: {
  plan: Plan;
  save: (kind: "fixed", key: string, cents: number, ok?: string) => Promise<void>;
}) {
  const [name, setName] = useState("");
  const [amount, setAmount] = useState("");
  const add = async () => {
    const cents = parseEuros(amount);
    if (!name.trim() || !cents) return;
    await save("fixed", name.trim(), cents, "Gasto fijo añadido");
    setName("");
    setAmount("");
  };
  const total = plan.fixed_list.reduce((a, f) => a + f.cents, 0);
  return (
    <>
      <p className="money-hint">
        Su suma es el presupuesto de Casa. El gasto real lo apuntas tú cuando lo pagas.
      </p>
      <h3>Gastos fijos <Money value={total} className="money-h3-total" /></h3>
      {plan.fixed_list.length === 0 && <p className="money-empty-text">Todavía no hay gastos fijos.</p>}
      {plan.fixed_list.map((f) => (
        <div key={f.name} className="money-row">
          <span className="money-row-name">{f.name}</span>
          <EuroInput cents={f.cents} onSave={(v) => save("fixed", f.name, v, v ? "Guardado" : "Gasto fijo quitado")} />
          <button className="money-row-del" aria-label={`Quitar ${f.name}`}
            onClick={async () => await askDelete(`¿Quitar «${f.name}»?`, "Deja de contar desde este mes; los anteriores no cambian.", "Quitar") && save("fixed", f.name, 0, "Gasto fijo quitado")}>
            <IconTrash size={20} />
          </button>
        </div>
      ))}
      <div className="money-row money-row-new">
        <input placeholder="Nuevo (p. ej. Seguro)" value={name} maxLength={60} onChange={(e) => setName(e.currentTarget.value)} />
        <span className="money-euro">
          <input inputMode="decimal" placeholder="0,00" value={amount} onChange={(e) => setAmount(e.currentTarget.value)}
            onKeyDown={(e) => e.key === "Enter" && add()} />
          <span>€</span>
        </span>
        <button className="money-row-add" onClick={add} aria-label="Añadir gasto fijo"><IconPlus size={20} /></button>
      </div>
    </>
  );
}

function Debts({ debts, setDebts, run }: { debts: Debt[]; setDebts: (d: Debt[]) => void; run: Run }) {
  const [open, setOpen] = useState<string | null>(null);
  const [pay, setPay] = useState({ amount: "", date: todayIso(), note: "" });
  const [creditor, setCreditor] = useState("");
  const [initial, setInitial] = useState("");
  const apply = (r: { debts: Debt[] }) => setDebts(r.debts);

  const addPayment = async (debtId: string) => {
    const cents = parseEuros(pay.amount);
    if (!cents) return;
    await run(() => api.post<{ debts: Debt[] }>("/api/finances/debts/payments",
      { id: newId(), debt_id: debtId, date: pay.date, cents, note: pay.note.trim() }), apply, "Pago apuntado");
    setPay({ amount: "", date: todayIso(), note: "" });
  };

  const addDebt = async () => {
    const cents = parseEuros(initial);
    if (!creditor.trim() || !cents) return;
    await run(() => api.post<{ debts: Debt[] }>("/api/finances/debts",
      { id: newId(), creditor: creditor.trim(), initial_cents: cents }), apply, "Deuda añadida");
    setCreditor("");
    setInitial("");
  };

  return (
    <>
      <p className="money-hint">Cada pago descuenta de lo pendiente. Al enlazar un gasto a una deuda, su pago aparece aquí solo; si ya lo habías apuntado a mano (mismo importe, hasta 3 días de diferencia), se aprovecha y no cuenta dos veces.</p>
      {debts.length === 0 && <p className="money-empty-text">No hay deudas.</p>}
      {debts.map((d) => (
        <section key={d.id} className="money-card">
          <button className="money-card-head" onClick={() => setOpen(open === d.id ? null : d.id)}>
            <span className="money-row-name">
              {d.creditor}
              <small>
                Quedan <Money value={d.remaining_cents} /> de <Money value={d.initial_cents} />
              </small>
            </span>
            <span className="money-pct">{Math.round(d.progress * 100)}%</span>
          </button>
          <div className="money-progress"><span style={{ width: `${d.progress * 100}%` }} /></div>
          {open === d.id && (
            <div className="money-card-body">
              <div className="money-row money-row-new">
                <input type="date" value={pay.date} max={todayIso()} onChange={(e) => setPay({ ...pay, date: e.currentTarget.value })} />
                <span className="money-euro">
                  <input inputMode="decimal" placeholder="0,00" value={pay.amount}
                    onChange={(e) => setPay({ ...pay, amount: e.currentTarget.value })} />
                  <span>€</span>
                </span>
                <button className="money-row-add" onClick={() => addPayment(d.id)} aria-label="Apuntar pago"><IconPlus size={20} /></button>
              </div>
              {d.payments.map((p) => (
                <div key={p.id} className="money-row money-row-small">
                  <span className="money-row-name">
                    {new Date(p.date).toLocaleDateString("es-ES")}
                    <small>{p.txn_id ? "Gasto enlazado" : "A mano, sin gasto"}{p.note ? ` · ${p.note}` : ""}</small>
                  </span>
                  <Money value={p.cents} />
                  <button className="money-row-del" aria-label="Borrar pago"
                    onClick={async () => await askDelete("¿Borrar este pago?", p.txn_id ? "El gasto se queda, sin enlazar a la deuda." : undefined) &&
                      run(() => api.post<{ debts: Debt[] }>("/api/finances/debts/payments/delete", { id: p.id }), apply, "Pago borrado")}>
                    <IconTrash size={18} />
                  </button>
                </div>
              ))}
              <button className="money-text-btn danger"
                onClick={async () => await askDelete(`¿Borrar la deuda con ${d.creditor}?`, "Se borran también sus pagos. Los gastos enlazados se quedan.") &&
                  run(() => api.post<{ debts: Debt[] }>("/api/finances/debts/delete", { id: d.id }), apply, "Deuda borrada")}>
                Borrar deuda
              </button>
            </div>
          )}
        </section>
      ))}
      <h3>Nueva deuda</h3>
      <div className="money-row money-row-new">
        <input placeholder="A quién" value={creditor} maxLength={60} onChange={(e) => setCreditor(e.currentTarget.value)} />
        <span className="money-euro">
          <input inputMode="decimal" placeholder="0,00" value={initial} onChange={(e) => setInitial(e.currentTarget.value)} />
          <span>€</span>
        </span>
        <button className="money-row-add" onClick={addDebt} aria-label="Añadir deuda"><IconPlus size={20} /></button>
      </div>
    </>
  );
}

function Goals({ goals, setGoals, run }: { goals: Goal[]; setGoals: (g: Goal[]) => void; run: Run }) {
  const [name, setName] = useState("");
  const [price, setPrice] = useState("");
  const apply = (r: { goals: Goal[] }) => setGoals(r.goals);
  const save = (g: Partial<Goal> & { id: string; name: string }, ok?: string) =>
    run(() => api.post<{ goals: Goal[] }>("/api/finances/goals", g), apply, ok);

  const add = async () => {
    if (!name.trim()) return;
    await save({ id: newId(), name: name.trim(), price_cents: parseEuros(price) ?? 0 }, "Añadido a la bucket list");
    setName("");
    setPrice("");
  };

  return (
    <>
      <p className="money-hint">Cosas que quieres hacer o comprar, con lo que llevas ahorrado para cada una. Al apuntar un ahorro puedes enlazarlo a una, y se suma aquí solo.</p>
      {goals.length === 0 && <p className="money-empty-text">La bucket list está vacía.</p>}
      {goals.map((g) => {
        const saved = g.saved_cents + g.linked_cents;
        const progress = g.price_cents ? Math.min(saved / g.price_cents, 1) : 0;
        return (
          <section key={g.id} className={`money-card ${g.done ? "is-done" : ""}`}>
            <div className="money-row">
              <button className={`money-check ${g.done ? "on" : ""}`} aria-label={g.done ? "Marcar pendiente" : "Marcar hecho"}
                onClick={() => save({ ...g, done: g.done ? 0 : 1 })}>
                {g.done ? <IconCheck size={16} stroke={3} /> : null}
              </button>
              <span className="money-row-name">
                {g.name}
                {g.price_cents > 0 && saved > 0 && <small>Llevas <Money value={saved} /> · {Math.round(progress * 100)}%</small>}
              </span>
              <EuroInput cents={g.price_cents} placeholder="Precio" onSave={(v) => save({ ...g, price_cents: v }, "Guardado")} />
              <button className="money-row-del" aria-label={`Borrar ${g.name}`}
                onClick={async () => await askDelete(`¿Borrar «${g.name}»?`, g.linked_count ? "Sus ahorros se quedan, sin enlazar." : undefined) &&
                  run(() => api.post<{ goals: Goal[] }>("/api/finances/goals/delete", { id: g.id }), apply, "Borrado")}>
                <IconTrash size={18} />
              </button>
            </div>
            {g.linked_count > 0 && (
              <div className="money-row money-row-small">
                <span className="money-row-name"><small>{g.linked_count === 1 ? "1 ahorro enlazado" : `${g.linked_count} ahorros enlazados`}</small></span>
                <Money value={g.linked_cents} />
              </div>
            )}
            <div className="money-row money-row-small">
              <span className="money-row-name"><small>{g.linked_count > 0 ? "Añadido a mano" : "Ahorrado"}</small></span>
              <EuroInput cents={g.saved_cents} onSave={(v) => save({ ...g, saved_cents: v }, "Guardado")} />
            </div>
            {g.price_cents > 0 && <div className="money-progress"><span style={{ width: `${progress * 100}%` }} /></div>}
          </section>
        );
      })}
      <h3>Añadir</h3>
      <div className="money-row money-row-new">
        <input placeholder="Qué (p. ej. Licencia parapente)" value={name} maxLength={80} onChange={(e) => setName(e.currentTarget.value)} />
        <span className="money-euro">
          <input inputMode="decimal" placeholder="Precio" value={price} onChange={(e) => setPrice(e.currentTarget.value)} />
          <span>€</span>
        </span>
        <button className="money-row-add" onClick={add} aria-label="Añadir"><IconPlus size={20} /></button>
      </div>
    </>
  );
}
