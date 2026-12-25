import {
  IconCalendarEvent, IconChevronLeft, IconChevronRight, IconDotsVertical, IconFileImport, IconLayoutDashboard, IconListCheck, IconPigMoney, IconRefresh,
  IconReportMoney, IconScale, IconSearch, IconTag, IconHome, IconUsers,
} from "@tabler/icons-react";
import { type CSSProperties, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { moneyVars, useAppearance } from "../appearance";
import AddSheet from "./AddSheet";
import { api } from "../api";
import { ask, inform } from "../dialogs";
import {
  cacheCategorySettings, type Category, type CategorySettings, EXPENSE_CATEGORIES, ringSlots, visibleExpense,
} from "./categories";
import { useDebts } from "./debts";
import Donut from "./Donut";
import { useGoals } from "./goals";
import "./money.css";
import Money from "./MoneyText";
import Search, { SplitList } from "./Search";
import Settings, { type SettingsTab } from "./Settings";
import TxnList, { type ListMode } from "./TxnList";
import PeriodPicker from "./PeriodPicker";
import { canShift, inPeriod, initialPeriod, type Period, periodKey, periodLabel, rememberKind, shiftPeriod } from "./period";
import { isUnsent, todayIso, type Txn, useTxns } from "./store";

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

// Nombres y casillas de Ajustes > Finanzas: se aplican los guardados en el navegador al instante
// y se refrescan del servidor al abrir (sin conexión, siguen los guardados).
function useCategorySettings() {
  const [, setVersion] = useState(0);
  useEffect(() => {
    api.get<{ settings: { categories: CategorySettings } }>("/api/finances/settings")
      .then((r) => {
        cacheCategorySettings(r.settings.categories);
        setVersion((v) => v + 1);
      })
      .catch(() => {});
  }, []);
}

export default function MoneyApp() {
  useCategorySettings();
  const navigate = useNavigate();
  const { appearance } = useAppearance();
  const { txns, add, update, remove, pending, sync, syncNow, importMonefy } = useTxns((msg) => flash(msg));
  const { debts, reload: reloadDebts } = useDebts();
  const { goals, reload: reloadGoals } = useGoals();
  const [period, setPeriodState] = useState<Period>(initialPeriod);
  const [picking, setPicking] = useState(false);
  const setPeriod = (p: Period) => {
    rememberKind(p.kind);
    setPeriodState(p);
  };
  const pkey = periodKey(period);
  // Lo que queda de cada deuda cambia al llegar a la Pi un gasto enlazado, y al tocar las deudas. La bucket list, al editarla.
  useEffect(() => {
    if (sync !== "ok") return;
    reloadDebts();
    reloadGoals();
  }, [sync, reloadDebts, reloadGoals]);
  const [direction, setDirection] = useState<"next" | "prev" | null>(null);
  // Pantalla de añadir; con `editing`, la misma pantalla edita (o borra) un movimiento existente.
  const [adding, setAdding] = useState<{ type: Txn["type"]; preset?: Category; editing?: Txn } | null>(null);
  const [sheet, sheetClosing] = useExit(adding);
  const [listOpen, setListOpen] = useState(false);
  const [listMode, setListMode] = useState<ListMode>(() => (localStorage.getItem("vbh-money-list") as ListMode) || "category");
  const [menu, setMenu] = useState(false);
  const [settings, setSettings] = useState<SettingsTab | null>(null);
  const [searching, setSearching] = useState(false);
  const [splitting, setSplitting] = useState(false);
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

  // De todos los meses: lo que se busca es que ninguno se quede olvidado.
  const splits = useMemo(() => txns.filter((t) => t.split_pending).sort((a, b) => a.date.localeCompare(b.date)), [txns]);
  const monthTxns = useMemo(() => txns.filter((t) => inPeriod(period, t.date)), [txns, pkey]); // eslint-disable-line react-hooks/exhaustive-deps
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
  // El anillo reparte todo el gasto, también el de categorías ocultas (para que sume lo que gastaste).
  const slices = [...visibleExpense, ...EXPENSE_CATEGORIES.filter((c) => !visibleExpense.includes(c))]
    .map((c) => ({ color: c.color, cents: byCategory.get(c.id) ?? 0 }));

  const goMonth = (delta: number) => {
    if (!canShift(period)) return;
    setDirection(delta > 0 ? "next" : "prev");
    setPeriodState((p) => shiftPeriod(p, delta));
  };
  // Tras guardar un movimiento fuera del periodo visible, salta al periodo que lo contiene.
  const showDate = (date: string) => {
    if (inPeriod(period, date)) return;
    setDirection(null);
    setPeriod(canShift(period) ? { ...period, anchor: date } : { kind: "month", anchor: date });
  };

  // Volver al periodo de hoy: mismo tipo (día, semana, mes…); desde un rango, el último tipo usado.
  const today = todayIso();
  const away = period.kind === "range" || !inPeriod(period, today);
  const isPast = period.kind === "range" ? (period.to ?? "") < today : period.anchor < today;
  const goToday = () => {
    setDirection(period.kind === "range" ? null : isPast ? "next" : "prev");
    setPeriodState(period.kind === "range" ? initialPeriod() : { ...period, anchor: today });
  };

  // Tras añadir un ingreso de Nómina: sus detalles (bruto, IRPF…) se rellenan en Finanzas, ya enlazados a él.
  const offerPayslip = async (id: string, date: string) => {
    const yes = await ask({ title: "¿Añadir los detalles de la nómina?", text: "Bruto, Seguridad Social e IRPF, en Finanzas.",
      confirm: "Añadir", cancel: "Ahora no" });
    if (!yes) return;
    await syncNow(); // Finanzas lo lee de la Pi: tiene que haber llegado
    if (isUnsent(id)) {
      inform({ title: "Sin conexión con la Pi", text: "El ingreso está guardado en el móvil. Cuando se envíe, añade la nómina desde Finanzas." });
      return;
    }
    navigate("/finanzas", { state: { payslip: { date, transaction_id: id } } });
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
      inform({ title: "No se pudo importar", text: e instanceof Error ? e.message : String(e), danger: true });
    }
  };

  // Solo si hay algo que avisar.
  const status =
    sync === "offline" ? (pending ? `Sin conexión · ${pending} sin enviar` : "Sin conexión")
    : sync === "error" ? "Error al sincronizar"
    : pending ? `${pending} sin enviar`
    : null;

  return (
    <div className="money-app" style={moneyVars(appearance) as CSSProperties}
      onTouchStart={(e) => (touch.current = { x: e.touches[0].clientX, y: e.touches[0].clientY })}
      onTouchEnd={(e) => {
        const start = touch.current;
        touch.current = null;
        if (!start || sheet || held || settings || searching || splitting || picking) return;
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
        <button className="money-icon-btn" onClick={() => navigate("/inicio")} aria-label="Ir al inicio de la web">
          <IconLayoutDashboard size={26} stroke={1.6} />
        </button>
        <button className="money-title" onClick={() => navigate("/inicio")} aria-label="Gastos: ir al inicio de la web">
          <strong>Gastos</strong>
          {status && <span>{status}</span>}
        </button>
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

      <nav className="money-months" key={`m-${pkey}`} data-dir={direction ?? ""}>
        {canShift(period) && (
          <button className="side prev" onClick={() => goMonth(-1)}>{periodLabel(shiftPeriod(period, -1), true)}</button>
        )}
        <button className="current" onClick={() => setPicking(true)} aria-label="Cambiar periodo">
          {periodLabel(period)}
        </button>
        {canShift(period) && (
          <button className="side next" onClick={() => goMonth(1)}>{periodLabel(shiftPeriod(period, 1), true)}</button>
        )}
        {away && (
          <button className={`money-today ${isPast ? "is-right" : "is-left"}`} onClick={goToday} aria-label="Ir a hoy">
            {!isPast && <IconChevronLeft size={16} stroke={2.4} />}Hoy{isPast && <IconChevronRight size={16} stroke={2.4} />}
          </button>
        )}
      </nav>
      {picking && (
        <PeriodPicker period={period} onClose={() => setPicking(false)}
          onPick={(p) => {
            setDirection(null);
            setPeriod(p);
            setPicking(false);
          }} />
      )}

      {splits.length > 0 && (
        <button className="money-splits" onClick={() => setSplitting(true)}>
          <IconUsers size={16} stroke={1.8} />
          {splits.length === 1 ? "1 gasto por repartir" : `${splits.length} gastos por repartir`}
          <IconChevronRight size={16} stroke={2} />
        </button>
      )}

      <div className={`money-body ${listOpen ? "list-open" : ""}`}>
        <div className="money-board-wrap" aria-hidden={listOpen}>
          <main className="money-board" key={pkey} data-dir={direction ?? ""}>
            {ringSlots.map((c, i) => {
              if (!c) return <div key={`empty-${i}`} className="money-cat-empty" style={{ gridRow: SLOTS[i][0], gridColumn: SLOTS[i][1] }} />;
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
            aria-label={listOpen ? "Volver al gráfico" : "Ver movimientos del periodo"}>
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
            <button className="money-lines" onClick={() => setListOpen(true)} aria-label="Ver movimientos del periodo">
              <span />
            </button>
          )}
        </div>

        <div className="money-list-wrap" aria-hidden={!listOpen} ref={listRef}>
          {listOpen && (
            <TxnList key={`${pkey}-${listMode}`} mode={listMode} txns={monthTxns}
              onSelect={(t) => setAdding({ type: t.type, editing: t })} />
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


      {searching && (
        <Search txns={txns} onClose={() => setSearching(false)}
          onSelect={(t) => setAdding({ type: t.type, editing: t })} />
      )}

      {splitting && (
        <SplitList txns={splits} onClose={() => setSplitting(false)} onSelect={(t) => setAdding({ type: t.type, editing: t })} />
      )}

      {/* Después del buscador: al editar desde la búsqueda, la pantalla de edición queda encima. */}
      {sheet && (
        <AddSheet
          closing={sheetClosing}
          key={sheet.editing?.id ?? "new"}
          type={sheet.type}
          preset={sheet.preset}
          editing={sheet.editing}
          txns={txns}
          debts={debts}
          goals={goals}
          onClose={() => setAdding(null)}
          onDelete={sheet.editing ? () => {
            remove(sheet.editing!.id);
            setAdding(null);
            flash("Movimiento borrado");
          } : undefined}
          onSave={async (t) => {
            if (sheet.editing) {
              // Al cambiar el importe de uno por repartir, lo normal es que ya sea el definitivo.
              const final = t.split_pending && sheet.editing.split_pending && t.cents !== sheet.editing.cents
                && await ask({ title: "¿Es ya la cifra final?", text: "Si lo es, deja de estar por repartir.",
                  confirm: "Sí, es la final", cancel: "Aún no" });
              update({ ...t, id: sheet.editing.id, ...(final ? { split_pending: false } : {}) });
              setAdding(null);
              showDate(t.date);
              flash("Cambios guardados");
              return;
            }
            const id = add(t);
            setAdding(null);
            showDate(t.date);
            flash({ expense: "Gasto añadido", income: "Ingreso añadido", set_aside: "Apartado añadido" }[t.type]);
            if (t.category === "salary") offerPayslip(id, t.date);
          }}
        />
      )}

      {settings && <Settings initialTab={settings} flash={flash} onClose={() => {
        setSettings(null);
        syncNow(); // borrar un pago, una deuda o algo de la bucket list desenlaza sus movimientos
      }} />}

      {toast && <div className="money-toast">{toast}</div>}
    </div>
  );
}
