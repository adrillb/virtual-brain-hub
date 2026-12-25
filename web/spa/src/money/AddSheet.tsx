import { ask, askDelete, choose } from "../dialogs";
import { IconArrowLeft, IconBackspaceFilled, IconCalendarEvent, IconListCheck, IconPencil, IconScale, IconTrash, IconUsers, IconWallet } from "@tabler/icons-react";
import { useMemo, useRef, useState } from "react";
import {
  type Category, categoryById, EXPENSE_CATEGORIES, INCOME_CATEGORIES, SET_ASIDE_CATEGORIES, visibleExpense,
} from "./categories";
import type { DebtOption } from "./debts";
import type { GoalOption } from "./goals";
import Money from "./MoneyText";
import { splitEuros, todayIso, type Txn } from "./store";
import { suggest, type Suggestion } from "./suggest";

const OPS = ["+", "−", "×", "÷"];
const KEYS = ["1", "2", "3", "+", "4", "5", "6", "−", "7", "8", "9", "×", ",", "0", "=", "÷"];

// Calcula "12,5+3×2" con la precedencia habitual. Devuelve céntimos (null si no es válido).
export function evaluate(expr: string): number | null {
  const tokens = expr.match(/\d+(?:,\d*)?|[+−×÷]/g);
  if (!tokens) return null;
  if (OPS.includes(tokens[tokens.length - 1])) tokens.pop();
  const nums: number[] = [];
  const ops: string[] = [];
  for (const t of tokens) {
    if (OPS.includes(t)) ops.push(t);
    else nums.push(Number(t.replace(",", ".")));
  }
  if (nums.length !== ops.length + 1) return null;
  // Primero × y ÷, luego + y −.
  const n = [nums[0]];
  const o: string[] = [];
  ops.forEach((op, i) => {
    const next = nums[i + 1];
    if (op === "×") n[n.length - 1] *= next;
    else if (op === "÷") n[n.length - 1] = next === 0 ? NaN : n[n.length - 1] / next;
    else {
      o.push(op);
      n.push(next);
    }
  });
  const result = o.reduce((acc, op, i) => (op === "+" ? acc + n[i + 1] : acc - n[i + 1]), n[0]);
  return Number.isFinite(result) ? Math.round(result * 100) : null;
}

const longDate = new Intl.DateTimeFormat("es-ES", { weekday: "long", day: "numeric", month: "long" });

// Opción del desplegable de deudas: gasto a repartir al que le falta la cifra final (no es una deuda).
const SPLIT = "split";

// Pantalla de añadir (o de editar, con `editing`): fecha, importe con calculadora, nota y categoría.
export default function AddSheet({ type, preset: presetProp, editing, closing, txns, debts, goals, onSave, onDelete, onClose }: {
  type: Txn["type"];
  preset?: Category;
  editing?: Txn;
  closing?: boolean;
  txns: Txn[]; // para sugerir notas ya usadas
  debts: DebtOption[];
  goals: GoalOption[];
  onSave: (t: Omit<Txn, "id">) => void;
  onDelete?: () => void;
  onClose: () => void;
}) {
  const [expr, setExpr] = useState(editing ? formatEntry(editing.cents) : "");
  const [note, setNote] = useState(editing?.note ?? "");
  const [date, setDate] = useState(editing?.date ?? todayIso());
  // Al editar, la categoría actual hace de "preset"; se puede cambiar desde la lista de categorías.
  // Sin categoría de partida (botón −), la pone la sugerencia que se elija.
  const [suggested, setSuggested] = useState<Category | undefined>();
  const preset = presetProp ?? (editing ? categoryById(editing.category) : suggested);
  const [picking, setPicking] = useState(false);
  const [debtId, setDebtId] = useState(editing?.split_pending ? SPLIT : editing?.debt_id ?? "");
  const split = debtId === SPLIT;
  const debt = debts.find((d) => d.id === debtId);
  const [goalId, setGoalId] = useState(editing?.goal_id ?? "");
  const goal = goals.find((g) => g.id === goalId);
  // Solo suma en la bucket list el ahorro: con un elemento elegido, no hace falta preguntar si es inversión.
  const target = preset ?? (goal && type === "set_aside" ? categoryById("to_savings") : undefined);
  const [noteFocused, setNoteFocused] = useState(false);
  const noteRef = useRef<HTMLInputElement>(null);
  // Al editar, solo cuando se cambia la nota: abrirla para corregir otra cosa no debe tapar la calculadora.
  const suggestions = useMemo(
    () => (noteFocused && !(editing && note === editing.note)
      ? suggest(txns, type, note, presetProp?.id ?? editing?.category) : []),
    [noteFocused, note, txns, type, presetProp, editing]);
  const pickSuggestion = (s: Suggestion) => {
    setNote(s.note);
    if (!expr) setExpr(formatEntry(s.cents)); // un importe ya escrito manda
    if (!presetProp && !editing) setSuggested(categoryById(s.category));
    setNoteFocused(false);
    noteRef.current?.blur();
  };
  const dateRef = useRef<HTMLInputElement>(null);

  // Gasto: las visibles en el anillo (y la del movimiento que editas, aunque esté oculta).
  const expense = preset && type === "expense" && !visibleExpense.includes(preset) && EXPENSE_CATEGORIES.includes(preset)
    ? [...visibleExpense, preset] : visibleExpense;
  const categories = { expense, income: INCOME_CATEGORIES, set_aside: SET_ASIDE_CATEGORIES }[type];
  const text = {
    expense: { title: editing ? "Editar gasto" : "Nuevo gasto", pick: "Gasto de", cls: "is-expense" },
    income: { title: editing ? "Editar ingreso" : "Nuevo ingreso", pick: "Ingreso de", cls: "is-income" },
    set_aside: { title: editing ? "Editar apartado" : "Apartar", pick: "Apartar", cls: "is-set-aside" },
  }[type];
  const hasOps = /[+−×÷]/.test(expr);
  const cents = evaluate(expr) ?? 0;

  const press = (key: string) => {
    setExpr((prev) => {
      const last = prev.slice(-1);
      const current = prev.split(/[+−×÷]/).pop() ?? "";
      if (key === "=") {
        const r = evaluate(prev);
        return r == null || r <= 0 ? "" : formatEntry(r);
      }
      if (OPS.includes(key)) {
        if (!prev) return prev;
        return OPS.includes(last) ? prev.slice(0, -1) + key : prev + key;
      }
      if (key === ",") return current.includes(",") ? prev : prev + (current ? "," : "0,");
      const [whole, dec] = current.split(",");
      if (dec !== undefined && dec.length >= 2) return prev;
      if (dec === undefined && whole.length >= 7) return prev;
      if (current === "0") return prev.slice(0, -1) + key;
      return prev + key;
    });
  };

  // Un ahorro nuevo sin enlazar: pregunta si va para algo de la bucket list y, si es que sí, para qué.
  const asking = useRef(false);
  const askGoal = async () => {
    const yes = await ask({ title: "¿Enlazarlo a la bucket list?", text: "Sumará en el progreso del elemento que elijas.",
      confirm: "Sí, elegir", cancel: "No" });
    if (!yes) return null;
    return choose({ title: "¿Para qué ahorras?", cancel: "Sin enlazar",
      options: goals.map((g) => ({ value: g.id, label: g.name, hint: g.done ? "Hecho" : undefined })) });
  };

  const save = async (category: Category) => {
    if (cents <= 0 || asking.current) return;
    let linked: string | null = category.id === "to_savings" ? goalId || null : null;
    if (category.id === "to_savings" && !linked && !editing && goals.length) {
      asking.current = true;
      linked = await askGoal();
      asking.current = false;
    }
    onSave({ date, type, category: category.id, cents, note: note.trim(),
      ...(type === "expense" ? { debt_id: split ? null : debtId || null, split_pending: split } : {}),
      ...(type === "set_aside" ? { goal_id: linked } : {}) });
  };

  const [y, m, d] = date.split("-").map(Number);
  const dateText = longDate.format(new Date(y, m - 1, d));
  const result = splitEuros(cents);

  return (
    <div className={`money-sheet ${closing ? "closing" : ""}`}>
      <header className="money-sheet-header">
        <button className="money-icon-btn" onClick={picking ? () => setPicking(false) : onClose} aria-label="Volver">
          <IconArrowLeft size={26} stroke={1.8} />
        </button>
        <span className="money-sheet-title">{text.title}</span>
        {editing && onDelete && !picking && (
          <button className="money-icon-btn money-sheet-delete" aria-label="Borrar movimiento"
            onClick={async () => await askDelete("¿Borrar este movimiento?", editing.note ? `«${editing.note}»` : undefined) && onDelete()}>
            <IconTrash size={24} stroke={1.8} />
          </button>
        )}
      </header>

      {picking ? (
        <div className="money-pick money-fade-in">
          <p className="money-pick-title">
            {text.pick} <strong>{result.whole}{result.decimals}</strong>
          </p>
          <div className="money-pick-grid">
            {categories.map((c) => (
              <button key={c.id} className={`money-pick-item ${c.id === preset?.id ? "is-current" : ""}`} onClick={() => save(c)}>
                <c.icon size={48} stroke={1.25} color={c.color} />
                <span>{c.name}</span>
              </button>
            ))}
          </div>
        </div>
      ) : (
        <div className="money-add">
          <button className="money-add-date" onClick={() => dateRef.current?.showPicker?.()}>
            <IconCalendarEvent size={24} stroke={1.6} />
            <span>{dateText.charAt(0).toUpperCase() + dateText.slice(1)}</span>
            <input ref={dateRef} type="date" value={date} max={todayIso()} tabIndex={-1}
              onChange={(e) => setDate(e.currentTarget.value || todayIso())} />
          </button>

          <div className={`money-add-amount ${text.cls}`}>
            <div className="money-add-currency">
              {preset ? <preset.icon size={36} stroke={1.3} /> : <IconWallet size={36} stroke={1.3} />}
              <span>{preset ? preset.name : "EUR"}</span>
            </div>
            <div className="money-add-value">
              <span className="money-add-expr"><bdi>{expr ? expr : "0"}</bdi></span>
              {hasOps && <span className="money-add-result">= {result.whole}{result.decimals}</span>}
            </div>
            <button className="money-add-back" onClick={() => setExpr((p) => p.slice(0, -1))}
              onContextMenu={(e) => {
                e.preventDefault();
                setExpr("");
              }} aria-label="Borrar">
              <IconBackspaceFilled size={34} />
            </button>
          </div>

          <div className="money-add-note-wrap">
            <label className="money-add-note">
              <IconPencil size={26} stroke={1.3} />
              <input ref={noteRef} placeholder="Nota" value={note} maxLength={120} enterKeyHint="done" autoComplete="off"
                onFocus={() => setNoteFocused(true)} onBlur={() => setNoteFocused(false)}
                onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
                onChange={(e) => setNote(e.currentTarget.value)} />
            </label>
            {type === "expense" && (
              // El desplegable del sistema, transparente, encima del icono. Marcado: icono en color y qué es.
              <label className={`money-add-debt ${debtId ? "is-on" : ""}`}>
                {split ? <IconUsers size={26} stroke={1.3} /> : <IconScale size={26} stroke={1.3} />}
                {(split || debt) && <span>{split ? "Por repartir" : debt!.creditor}</span>}
                <select value={debtId} onChange={(e) => setDebtId(e.currentTarget.value)} aria-label="Gasto por repartir o deuda que paga">
                  <option value="">Gasto normal</option>
                  <option value={SPLIT}>Por repartir (falta la cifra final)</option>
                  {debts.map((d) => {
                    const left = splitEuros(d.remaining_cents);
                    return <option key={d.id} value={d.id}>Deuda: {d.creditor} · quedan {left.whole}{left.decimals}</option>;
                  })}
                </select>
              </label>
            )}
            {type === "set_aside" && preset?.id !== "to_investment" && (
              <label className={`money-add-debt is-goal ${goal ? "is-on" : ""}`}>
                <IconListCheck size={26} stroke={1.3} />
                <span>{goal ? goal.name : "Bucket List Link"}</span>
                <select value={goalId} onChange={(e) => setGoalId(e.currentTarget.value)} aria-label="Elemento de la bucket list al que suma">
                  <option value="">Sin enlazar</option>
                  {goals.map((g) => <option key={g.id} value={g.id}>{g.name}{g.done ? " (hecho)" : ""}</option>)}
                </select>
              </label>
            )}
            {suggestions.length > 0 && (
              // Sin perder el foco al pulsar: si no, la lista se cerraría antes de llegar el toque.
              <div className="money-suggest" onMouseDown={(e) => e.preventDefault()}>
                {suggestions.map((s) => {
                  const c = categoryById(s.category);
                  return (
                    <button key={`${s.note}|${s.category}`} onClick={() => pickSuggestion(s)}>
                      {c && <c.icon size={24} stroke={1.4} color={c.color} />}
                      <span className="money-row-name">{s.note}<small>{c?.name}</small></span>
                      <Money value={s.cents} />
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          <div className="money-calc">
            {KEYS.map((k) => (
              <button key={k} className={OPS.includes(k) || k === "=" ? "op" : ""} onClick={() => press(k)}>
                {k}
              </button>
            ))}
          </div>
          {editing && preset ? (
            <div className="money-edit-actions">
              <button className="money-calc-confirm is-secondary" disabled={cents <= 0} onClick={() => setPicking(true)}>
                Cambiar categoría
              </button>
              <button className="money-calc-confirm" disabled={cents <= 0} onClick={() => save(preset)}>
                Guardar
              </button>
            </div>
          ) : (
            <button className="money-calc-confirm" disabled={cents <= 0}
              onClick={() => (target ? save(target) : setPicking(true))}>
              {target ? `Añadir a ${target.name}` : type === "set_aside" ? "¿Ahorro o inversión?" : "Elegir categoría"}
            </button>
          )}
        </div>
      )}
    </div>
  );
}

// 1250 céntimos -> "12,5"; 1200 -> "12"
function formatEntry(cents: number): string {
  const whole = Math.floor(cents / 100);
  const dec = cents % 100;
  if (!dec) return String(whole);
  return `${whole},${String(dec).padStart(2, "0").replace(/0$/, "")}`;
}
