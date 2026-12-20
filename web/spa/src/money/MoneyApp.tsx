import {
  IconCalendarEvent, IconDotsVertical, IconFileImport, IconLayoutDashboard, IconListCheck, IconPigMoney, IconRefresh,
  IconReportMoney, IconScale, IconSearch, IconTag, IconHome,
} from "@tabler/icons-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import AddSheet from "./AddSheet";
import { type Category, EXPENSE_CATEGORIES } from "./categories";
import Donut from "./Donut";
import "./money.css";
import Money from "./MoneyText";
import Search from "./Search";
import Settings, { type SettingsTab } from "./Settings";
import TxnList, { type ListMode } from "./TxnList";
import { monthKey, monthLabel, shiftMonth, todayIso, type Txn, useTxns } from "./store";

// Posición (fila, columna) de cada categoría en la rejilla de 4x5; el anillo ocupa el centro.
const SLOTS: [number, number][] = [
  [1, 1], [1, 2], [1, 3], [1, 4], // arriba
  [2, 1], [3, 1], [4, 1], // izquierda
  [2, 4], [3, 4], [4, 4], // derecha
  [5, 1], [5, 2], [5, 3], [5, 4], // abajo
];

const SHEET_MS = 240;

// Mantiene montado un panel mientras dura su animación de salida.
function useExit<T>(value: T | null): [T | null, boolean] {
  const [shown, setShown] = useState<T | null>(value);
  const [closing, setClosing] = useState(false);
  useEffect(() => {
    if (value !== null) {
      setShown(value);
      setClosing(false);
      return;
    }
    if (shown === null) return;
    setClosing(true);
    const id = setTimeout(() => {
      setShown(null);
      setClosing(false);
    }, SHEET_MS);
    return () => clearTimeout(id);
  }, [value]); // eslint-disable-line react-hooks/exhaustive-deps
  return [shown, closing];
}

export default function MoneyApp() {
  const navigate = useNavigate();
  const { txns, add, remove, pending, sync, syncNow, importMonefy } = useTxns((msg) => flash(msg));
  const [month, setMonth] = useState(monthKey(todayIso()));
  const [direction, setDirection] = useState<"next" | "prev" | null>(null);
  const [adding, setAdding] = useState<{ type: Txn["type"]; preset?: Category } | null>(null);
  const [sheet, sheetClosing] = useExit(adding);
  const [listOpen, setListOpen] = useState(false);
  const [listMode, setListMode] = useState<ListMode>(() => (localStorage.getItem("vbh-money-list") as ListMode) || "category");
  const [menu, setMenu] = useState(false);
  const [settings, setSettings] = useState<SettingsTab | null>(null);
  const [searching, setSearching] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const touch = useRef<{ x: number; y: number } | null>(null);
  const listRef = useRef<HTMLDivElement>(null);
  // Pulsación larga en una categoría: muestra su total en el centro hasta que se suelta.
  const [held, setHeld] = useState<Category | null>(null);
  const press = useRef<{ timer: number; x: number; y: number; fired: boolean } | null>(null);
  const lastLongPress = useRef(0);

  const startPress = (c: Category, e: React.PointerEvent) => {
    const timer = window.setTimeout(() => {
      if (!press.current) return;
      press.current.fired = true;
      lastLongPress.current = Date.now();
      setHeld(c);
      navigator.vibrate?.(12);
    }, 320);
    press.current = { timer, x: e.clientX, y: e.clientY, fired: false };
  };
  const endPress = () => {
    if (press.current) clearTimeout(press.current.timer);
    if (press.current?.fired) lastLongPress.current = Date.now();
    press.current = null;
    setHeld(null);
  };

  const monthTxns = useMemo(() => txns.filter((t) => monthKey(t.date) === month), [txns, month]);
  const byCategory = useMemo(() => {
    const sums = new Map<string, number>();
    for (const t of monthTxns) if (t.type === "expense") sums.set(t.category, (sums.get(t.category) ?? 0) + t.cents);
    return sums;
  }, [monthTxns]);
  const expense = monthTxns.filter((t) => t.type === "expense").reduce((s, t) => s + t.cents, 0);
  const income = monthTxns.filter((t) => t.type === "income").reduce((s, t) => s + t.cents, 0);
  const setAside = monthTxns.filter((t) => t.type === "set_aside").reduce((s, t) => s + t.cents, 0);
  // Lo que sobra: lo apartado a ahorro o inversión no es gasto, pero tampoco queda libre.
  const balance = income - expense - setAside;
  const slices = EXPENSE_CATEGORIES.map((c) => ({ color: c.color, cents: byCategory.get(c.id) ?? 0 }));
  const currentYear = todayIso().slice(0, 4);

  const goMonth = (delta: number) => {
    setDirection(delta > 0 ? "next" : "prev");
    setMonth((m) => shiftMonth(m, delta));
  };

  const toggleMode = () => {
    const next = listMode === "category" ? "date" : "category";
    setListMode(next);
    localStorage.setItem("vbh-money-list", next);
  };

  const flash = (text: string) => {
    setToast(text);
    setTimeout(() => setToast(null), 2200);
  };

  // El CSV se importa en la Pi, que se salta lo que ya tenga: se puede reimportar sin duplicar.
  const importCsv = async (file: File) => {
    try {
      const r = await importMonefy(await file.text());
      flash(r.imported ? `${r.imported} movimientos importados` : "No había movimientos nuevos");
      if (r.skipped) setTimeout(() => flash(`${r.skipped} ya estaban guardados`), 2300);
    } catch (e) {
      alert(`No se pudo importar: ${e instanceof Error ? e.message : String(e)}`);
    }
  };

  const status =
    sync === "offline" ? (pending ? `Sin conexión · ${pending} sin enviar` : "Sin conexión")
    : sync === "error" ? "Error al sincronizar"
    : pending ? `${pending} sin enviar`
    : "Todas las cuentas";

  return (
    <div className="money-app"
      onTouchStart={(e) => (touch.current = { x: e.touches[0].clientX, y: e.touches[0].clientY })}
      onTouchEnd={(e) => {
        const start = touch.current;
        touch.current = null;
        if (!start || sheet || held || settings || searching) return;
        const dx = e.changedTouches[0].clientX - start.x;
        const dy = e.changedTouches[0].clientY - start.y;
        if (Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(dy) * 1.2) {
          goMonth(dx < 0 ? 1 : -1);
        } else if (Math.abs(dy) > 50 && Math.abs(dy) > Math.abs(dx) * 1.2) {
          // Hacia arriba: abre la lista. Hacia abajo: la cierra, solo si ya está arriba del todo.
          if (dy < 0 && !listOpen) setListOpen(true);
          else if (dy > 0 && listOpen && (listRef.current?.scrollTop ?? 0) <= 0) setListOpen(false);
        }
      }}
    >
      <header className="money-header">
        <button className="money-icon-btn" onClick={() => navigate("/finanzas")} aria-label="Volver al panel">
          <IconLayoutDashboard size={26} stroke={1.6} />
        </button>
        <div className="money-title">
          <strong>Mis finanzas</strong>
          <span className={status === "Todas las cuentas" ? "" : "is-warn"}>{status}</span>
        </div>
        <button className="money-icon-btn" onClick={() => setSearching(true)} aria-label="Buscar movimientos">
          <IconSearch size={24} stroke={1.8} />
        </button>
        <button className="money-icon-btn" onClick={() => setMenu((v) => !v)} aria-label="Más opciones">
          <IconDotsVertical size={26} stroke={1.6} />
        </button>
        {menu && (
          <>
            <div className="money-menu-backdrop" onClick={() => setMenu(false)} />
            <div className="money-menu" onClick={() => setMenu(false)}>
              <button onClick={() => fileRef.current?.click()}>
                <IconFileImport size={18} /> Importar CSV de Monefy
              </button>
              <button onClick={() => setSettings("plan")}>
                <IconReportMoney size={18} /> Presupuesto y objetivos
              </button>
              <button onClick={() => setSettings("fixed")}>
                <IconHome size={18} /> Gastos fijos
              </button>
              <button onClick={() => setSettings("debts")}>
                <IconScale size={18} /> Deudas
              </button>
              <button onClick={() => setSettings("goals")}>
                <IconListCheck size={18} /> Bucket list
              </button>
              <button onClick={() => syncNow()}>
                <IconRefresh size={18} /> Sincronizar ahora
              </button>
            </div>
          </>
        )}
        <input ref={fileRef} type="file" accept=".csv,text/csv" hidden
          onChange={(e) => {
            const f = e.currentTarget.files?.[0];
            if (f) importCsv(f);
            e.currentTarget.value = "";
          }} />
      </header>

      <nav className="money-months" key={`m-${month}`} data-dir={direction ?? ""}>
        <button className="side prev" onClick={() => goMonth(-1)}>{monthLabel(shiftMonth(month, -1), false)}</button>
        <span className="current">{monthLabel(month, month.slice(0, 4) !== currentYear)}</span>
        <button className="side next" onClick={() => goMonth(1)}>{monthLabel(shiftMonth(month, 1), false)}</button>
      </nav>

      <div className={`money-body ${listOpen ? "list-open" : ""}`}>
        <div className="money-board-wrap" aria-hidden={listOpen}>
          <main className="money-board" key={month} data-dir={direction ?? ""}>
            {EXPENSE_CATEGORIES.map((c, i) => {
              const sum = byCategory.get(c.id) ?? 0;
              const pct = expense ? Math.round((sum / expense) * 100) : 0;
              return (
                <button key={c.id} className={`money-cat ${held?.id === c.id ? "is-held" : ""}`}
                  style={{ gridRow: SLOTS[i][0], gridColumn: SLOTS[i][1], color: c.color }}
                  onPointerDown={(e) => startPress(c, e)}
                  onPointerMove={(e) => {
                    // Si el dedo se desplaza (un swipe), no es una pulsación larga.
                    const p = press.current;
                    if (p && !p.fired && Math.hypot(e.clientX - p.x, e.clientY - p.y) > 12) clearTimeout(p.timer);
                  }}
                  onPointerUp={endPress}
                  onPointerCancel={endPress}
                  onPointerLeave={endPress}
                  onContextMenu={(e) => e.preventDefault()}
                  onClick={() => {
                    // El click que llega al soltar una pulsación larga no abre la pantalla de añadir.
                    if (Date.now() - lastLongPress.current < 700) return;
                    setAdding({ type: "expense", preset: c });
                  }}
                  aria-label={`Añadir gasto en ${c.name}. Mantén pulsado para ver el total`}>
                  <c.icon size="100%" stroke={1.25} />
                  <span className="money-pct">{sum > 0 ? `${pct}%` : "\u00a0"}</span>
                </button>
              );
            })}
            <div className="money-donut-wrap">
              <Donut slices={slices} incomeCents={income} expenseCents={expense}
                held={held ? { category: held, cents: byCategory.get(held.id) ?? 0 } : null} />
            </div>
          </main>
        </div>

        <div className="money-balance-row">
          <button className="money-lines" onClick={() => setListOpen((v) => !v)}
            aria-label={listOpen ? "Volver al gráfico" : "Ver movimientos del mes"}>
            <span />
          </button>
          <button className={`money-balance ${balance < 0 ? "is-negative" : "is-positive"}`} onClick={() => setListOpen((v) => !v)}>
            Balance <Money value={balance} />
          </button>
          {listOpen ? (
            <button className="money-sort" onClick={toggleMode}
              aria-label={listMode === "category" ? "Ordenar por fecha" : "Agrupar por categoría"}>
              {listMode === "category" ? <IconTag size={26} stroke={1.5} /> : <IconCalendarEvent size={26} stroke={1.5} />}
            </button>
          ) : (
            <button className="money-lines" onClick={() => setListOpen(true)} aria-label="Ver movimientos del mes">
              <span />
            </button>
          )}
        </div>

        <div className="money-list-wrap" aria-hidden={!listOpen} ref={listRef}>
          {listOpen && (
            <TxnList key={`${month}-${listMode}`} mode={listMode} txns={monthTxns}
              onDelete={(t) => {
                if (confirm(`¿Borrar «${t.note || "este movimiento"}»?`)) remove(t.id);
              }} />
          )}
        </div>
      </div>

      <div className="money-actions">
        <button className="money-round is-expense" onClick={() => setAdding({ type: "expense" })} aria-label="Añadir gasto">
          <span />
        </button>
        <button className="money-round-small" onClick={() => setAdding({ type: "set_aside" })} aria-label="Apartar a ahorro o inversión">
          <IconPigMoney size={30} stroke={1.6} />
          {setAside > 0 && <Money value={setAside} className="money-round-small-total" />}
        </button>
        <button className="money-round is-income" onClick={() => setAdding({ type: "income" })} aria-label="Añadir ingreso">
          <span />
        </button>
      </div>

      {sheet && (
        <AddSheet
          closing={sheetClosing}
          type={sheet.type}
          preset={sheet.preset}
          onClose={() => setAdding(null)}
          onSave={(t) => {
            add(t);
            setAdding(null);
            if (monthKey(t.date) !== month) {
              setDirection(null);
              setMonth(monthKey(t.date));
            }
            flash({ expense: "Gasto añadido", income: "Ingreso añadido", set_aside: "Apartado añadido" }[t.type]);
          }}
        />
      )}

      {searching && (
        <Search txns={txns} onClose={() => setSearching(false)}
          onDelete={(t) => confirm(`¿Borrar «${t.note || "este movimiento"}»?`) && remove(t.id)} />
      )}

      {settings && <Settings initialTab={settings} onClose={() => setSettings(null)} flash={flash} />}

      {toast && <div className="money-toast">{toast}</div>}
    </div>
  );
}
