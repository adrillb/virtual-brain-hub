// Movimientos: la fuente de verdad es finances-svc en la Pi (a través de web-svc).
// El móvil guarda una copia y una cola de cambios para funcionar sin conexión:
// cada cambio se aplica al momento en pantalla y se envía en cuanto hay red.
// Los IDs (UUID) los genera la app, así que reenviar un cambio no lo duplica.

import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";

export interface Txn {
  id: string;
  date: string; // YYYY-MM-DD (fecha local)
  type: "expense" | "income" | "set_aside";
  category: string;
  cents: number; // siempre positivo
  note: string;
  debt_id?: string | null; // deuda que paga este gasto (la Pi mantiene su pago al día)
  goal_id?: string | null; // elemento de la bucket list al que suma este ahorro
  split_pending?: boolean; // a repartir y con la cifra final por poner
}

type Op = { op: "upsert"; txn: Txn } | { op: "delete"; id: string };

const CACHE_KEY = "vbh-money-v1"; // copia de lo último recibido del servidor (y antes, del prototipo)
const QUEUE_KEY = "vbh-money-queue";
const MIGRATED_KEY = "vbh-money-migrated";

function read<T>(key: string, fallback: T): T {
  try {
    return JSON.parse(localStorage.getItem(key) ?? "") as T;
  } catch {
    return fallback;
  }
}
const write = (key: string, value: unknown) => localStorage.setItem(key, JSON.stringify(value));

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

// crypto.randomUUID solo existe con HTTPS; por la IP de casa (http) se usa getRandomValues.
export function newId(): string {
  if (crypto.randomUUID) return crypto.randomUUID();
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

// Los movimientos del prototipo (solo en el móvil) se suben una vez a la Pi.
function migratePrototype() {
  if (localStorage.getItem(MIGRATED_KEY)) return;
  const old = read<Txn[]>(CACHE_KEY, []);
  if (old.length) {
    const queue = read<Op[]>(QUEUE_KEY, []);
    for (const t of old) queue.push({ op: "upsert", txn: { ...t, id: UUID_RE.test(t.id) ? t.id : newId() } });
    write(QUEUE_KEY, queue);
  }
  localStorage.setItem(MIGRATED_KEY, "1");
}

function applyQueue(base: Txn[], queue: Op[]): Txn[] {
  const byId = new Map(base.map((t) => [t.id, t]));
  for (const q of queue) {
    if (q.op === "upsert") byId.set(q.txn.id, q.txn);
    else byId.delete(q.id);
  }
  return [...byId.values()];
}

export type SyncState = "ok" | "syncing" | "offline" | "error";

const BATCH = 500;

export function useTxns(onError?: (msg: string) => void) {
  const [txns, setTxns] = useState<Txn[]>(() => {
    migratePrototype();
    return applyQueue(read<Txn[]>(CACHE_KEY, []), read<Op[]>(QUEUE_KEY, []));
  });
  const [pending, setPending] = useState(() => read<Op[]>(QUEUE_KEY, []).length);
  const [sync, setSync] = useState<SyncState>("syncing");
  const running = useRef<Promise<void> | null>(null);
  const again = useRef(false);
  const errorRef = useRef(onError);
  errorRef.current = onError;

  const refreshView = useCallback(() => {
    const queue = read<Op[]>(QUEUE_KEY, []);
    setPending(queue.length);
    setTxns(applyQueue(read<Txn[]>(CACHE_KEY, []), queue));
  }, []);

  // Envía la cola en orden y luego descarga todo. Si ya hay una sincronización en marcha,
  // se repite al acabar para recoger los cambios hechos mientras tanto.
  const syncNow = useCallback((): Promise<void> => {
    if (running.current) {
      again.current = true;
      return running.current;
    }
    const run = async () => {
      setSync("syncing");
      try {
        for (;;) {
          const queue = read<Op[]>(QUEUE_KEY, []);
          if (!queue.length) break;
          // Tramo de operaciones del mismo tipo, para mantener el orden.
          const kind = queue[0].op;
          let n = 0;
          while (n < queue.length && n < BATCH && queue[n].op === kind) n++;
          const chunk = queue.slice(0, n);
          try {
            if (kind === "upsert")
              await api.post("/api/finances/transactions", { transactions: chunk.map((q) => (q as { txn: Txn }).txn) });
            else await api.post("/api/finances/transactions/delete", { ids: chunk.map((q) => (q as { id: string }).id) });
          } catch (e) {
            // Un cambio que el servidor rechaza (datos no válidos) se descarta para no atascar la cola.
            if (!(e instanceof ApiError) || e.status === 401 || e.status >= 500 || e.status === 405) throw e;
            errorRef.current?.(`No se pudo guardar un cambio: ${e.message}`);
          }
          write(QUEUE_KEY, read<Op[]>(QUEUE_KEY, []).slice(n));
        }
        const data = await api.get<{ transactions: Txn[] }>("/api/finances/transactions");
        write(
          CACHE_KEY,
          data.transactions.map(({ id, date, type, category, cents, note, debt_id, goal_id, split_pending }) => ({ id, date, type, category, cents, note,
            ...(debt_id ? { debt_id } : {}), ...(goal_id ? { goal_id } : {}), ...(split_pending ? { split_pending } : {}) })),
        );
        refreshView();
        setSync("ok");
      } catch (e) {
        refreshView();
        setSync(e instanceof ApiError && e.status !== 502 ? "error" : "offline");
      }
    };
    running.current = (async () => {
      do {
        again.current = false;
        await run();
      } while (again.current);
      running.current = null;
    })();
    return running.current;
  }, [refreshView]);

  useEffect(() => {
    syncNow();
    const onVisible = () => document.visibilityState === "visible" && syncNow();
    const onOnline = () => syncNow();
    // Otra pestaña o la app instalada pueden cambiar los datos.
    const onStorage = (e: StorageEvent) => (e.key === CACHE_KEY || e.key === QUEUE_KEY) && refreshView();
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("online", onOnline);
    window.addEventListener("storage", onStorage);
    const timer = window.setInterval(() => read<Op[]>(QUEUE_KEY, []).length && syncNow(), 30_000);
    return () => {
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("online", onOnline);
      window.removeEventListener("storage", onStorage);
      window.clearInterval(timer);
    };
  }, [syncNow, refreshView]);

  const enqueue = useCallback(
    (op: Op) => {
      write(QUEUE_KEY, [...read<Op[]>(QUEUE_KEY, []), op]);
      refreshView();
      syncNow();
    },
    [refreshView, syncNow],
  );

  // Importa en la Pi (sin duplicar lo que ya esté) y descarga el resultado.
  const importMonefy = useCallback(
    async (csv: string) => {
      const r = await api.post<{ read: number; imported: number; skipped: number }>("/api/finances/import/monefy", { csv });
      await syncNow();
      return r;
    },
    [syncNow],
  );

  return {
    txns,
    pending,
    sync,
    syncNow,
    importMonefy,
    add: (t: Omit<Txn, "id">): string => {
      const id = newId();
      enqueue({ op: "upsert", txn: { ...t, id } });
      return id;
    },
    update: (t: Txn) => enqueue({ op: "upsert", txn: t }), // mismo id: la Pi lo sustituye
    remove: (id: string) => enqueue({ op: "delete", id }),
  };
}

// Cuántos cambios quedan por enviar a la Pi.
export const unsentCount = () => read<Op[]>(QUEUE_KEY, []).length;

// ¿Sigue en el móvil, sin llegar a la Pi?
export const isUnsent = (id: string) => read<Op[]>(QUEUE_KEY, []).some((q) => q.op === "upsert" && q.txn.id === id);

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

export function monthLabel(key: string, withYear: boolean): string {
  const [y, m] = key.split("-").map(Number);
  // "Enero 2027", sin el "de" que pone es-ES.
  const text = withYear ? `${monthFmt.format(new Date(y, m - 1, 1))} ${y}` : monthFmt.format(new Date(y, m - 1, 1));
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

// "12,5" -> 1250; vacío o no válido -> null
export function parseEuros(text: string): number | null {
  const t = text.trim().replace(/\./g, "").replace(",", ".");
  if (!t) return null;
  const n = Number(t);
  return Number.isFinite(n) && n >= 0 ? Math.round(n * 100) : null;
}

// 1250 -> "12,50"
export const centsToInput = (cents: number) => (cents / 100).toFixed(2).replace(".", ",");
