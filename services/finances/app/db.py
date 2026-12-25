"""Finanzas en SQLite: movimientos, plan (presupuestos, fijos, objetivos), deudas y objetivos.

- Los IDs los genera la app (UUID) para que los envíos desde la cola sin conexión sean
  idempotentes: reenviar el mismo movimiento no lo duplica.
- Borrar es un borrado lógico (deleted_at): un borrado que llega tarde no se pierde.
- El plan guarda cada valor con el mes desde el que vale: cambiarlo no reescribe el pasado.
"""

# Python 3.13 (la Pi) evalúa las anotaciones al definir la clase, y el método Store.list
# taparía el list[...] de las anotaciones siguientes. Con esto se evalúan más tarde, como en 3.14.
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from . import categories

TYPES = ("expense", "income", "set_aside")

_TRANSACTIONS = """
CREATE TABLE IF NOT EXISTS transactions (
    id TEXT PRIMARY KEY,
    date TEXT NOT NULL,                       -- YYYY-MM-DD, fecha local
    type TEXT NOT NULL CHECK (type IN ('expense', 'income', 'set_aside')),
    category TEXT NOT NULL,
    cents INTEGER NOT NULL CHECK (cents > 0),
    note TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'app',       -- app | monefy | telegram | sheet
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_transactions_date ON transactions (date);
"""

_OTHERS = """
-- kind: budget (key = categoría) | fixed (key = nombre del gasto fijo) | target (key = savings|investment)
-- Vale desde valid_from (YYYY-MM) hasta el siguiente cambio. cents = 0 quita el valor.
CREATE TABLE IF NOT EXISTS plan (
    kind TEXT NOT NULL,
    key TEXT NOT NULL,
    valid_from TEXT NOT NULL,
    cents INTEGER NOT NULL CHECK (cents >= 0),
    PRIMARY KEY (kind, key, valid_from)
);
CREATE TABLE IF NOT EXISTS debts (
    id TEXT PRIMARY KEY,
    creditor TEXT NOT NULL,
    initial_cents INTEGER NOT NULL CHECK (initial_cents > 0),
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE TABLE IF NOT EXISTS debt_payments (
    id TEXT PRIMARY KEY,
    debt_id TEXT NOT NULL REFERENCES debts (id),
    date TEXT NOT NULL,
    cents INTEGER NOT NULL CHECK (cents > 0),
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    deleted_at TEXT
);
-- Ajustes (JSON) y pequeño estado del servicio (alertas ya enviadas, último recordatorio).
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS goals (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    done INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    deleted_at TEXT
);
-- Nóminas. gross = base sujeta a IRPF; received = lo que llegó a la cuenta (el neto menos lo gastado con la
-- tarjeta de empleado). Un ingreso puede juntar varias: la última nómina de una empresa y el finiquito.
CREATE TABLE IF NOT EXISTS payslips (
    id TEXT PRIMARY KEY,
    date TEXT NOT NULL,
    kind TEXT NOT NULL,                       -- month | extra | month_extra | settlement | other
    payer TEXT NOT NULL,
    gross_cents INTEGER NOT NULL CHECK (gross_cents >= 0),
    ss_cents INTEGER NOT NULL CHECK (ss_cents >= 0),
    irpf_cents INTEGER NOT NULL CHECK (irpf_cents >= 0),
    received_cents INTEGER NOT NULL CHECK (received_cents >= 0),
    transaction_id TEXT,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_payslips_date ON payslips (date);
-- Sueldo anual desde un día. Una fila por cambio de sueldo o de empresa; 0 = sin trabajo.
CREATE TABLE IF NOT EXISTS salaries (
    id TEXT PRIMARY KEY,
    valid_from TEXT NOT NULL,
    payer TEXT NOT NULL,
    annual_cents INTEGER NOT NULL CHECK (annual_cents >= 0),
    payments INTEGER NOT NULL,
    deleted_at TEXT
);
-- Lo personal de cada año para la renta (JSON).
CREATE TABLE IF NOT EXISTS tax_years (
    year INTEGER PRIMARY KEY,
    data TEXT NOT NULL
);
"""

FIELDS = ("id", "date", "type", "category", "cents", "note", "source", "created_at", "updated_at")


# Días de diferencia con los que un pago apuntado a mano se da por el mismo que el gasto enlazado.
ADOPT_DAYS = 3


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path):
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._lock = threading.Lock()
        self._migrate()

    def _migrate(self) -> None:
        version = self._conn.execute("PRAGMA user_version").fetchone()[0]
        exists = self._conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='transactions'").fetchone()
        with self._conn:
            if exists and version < 1:
                # v1: tipo 'set_aside' (SQLite no cambia un CHECK: se recrea la tabla) y nuevas
                # categorías de ingreso (Ahorros pasa a Otros).
                self._conn.execute("ALTER TABLE transactions RENAME TO transactions_v0")
                self._conn.executescript(_TRANSACTIONS)
                self._conn.execute(f"INSERT INTO transactions SELECT {', '.join(FIELDS)}, deleted_at FROM transactions_v0")
                self._conn.execute("DROP TABLE transactions_v0")
                self._conn.execute("UPDATE transactions SET category='other_income' WHERE type='income' AND category='savings'")
            self._conn.executescript(_TRANSACTIONS + _OTHERS)
            # v2: tabla meta (nueva, sin migrar datos).
            # v3: un gasto puede estar enlazado a una deuda y tiene allí su pago. `adopted`: el pago ya
            # estaba apuntado a mano y se aprovechó al enlazar (al desenlazar vuelve a ser suelto).
            for table, column, spec in (("transactions", "debt_id", "TEXT"),
                                        # v6: gasto a repartir, con la cifra final por poner.
                                        ("transactions", "split_pending", "INTEGER NOT NULL DEFAULT 0"),
                                        # v8: ahorro que suma en un elemento de la bucket list.
                                        ("transactions", "goal_id", "TEXT"),
                                        ("debt_payments", "txn_id", "TEXT"),
                                        ("debt_payments", "adopted", "INTEGER NOT NULL DEFAULT 0"),
                                        # v5: la empresa da tarjeta de empleado y descuenta de la nómina lo gastado.
                                        ("salaries", "card", "INTEGER NOT NULL DEFAULT 0")):
                if column not in [r[1] for r in self._conn.execute(f"PRAGMA table_info({table})")]:
                    self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {spec}")
            self._conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_payments_txn ON debt_payments (txn_id)"
                               " WHERE txn_id IS NOT NULL AND deleted_at IS NULL")
            # v4: nóminas, sueldos y datos de la renta (tablas nuevas, sin migrar datos).
            if exists and version < 7:
                self._split_fuel()
            # v9: lo ahorrado para un elemento de la bucket list sale solo de sus ahorros enlazados, no a mano.
            if "saved_cents" in [r[1] for r in self._conn.execute("PRAGMA table_info(goals)")]:
                self._conn.execute("ALTER TABLE goals DROP COLUMN saved_cents")
            self._conn.execute("PRAGMA user_version = 9")

    def _split_fuel(self) -> None:
        """v7: Combustible sale de Vehículos (según la nota) e Higiene pasa a Salud, con su presupuesto."""
        now = _now()
        self._conn.execute("UPDATE transactions SET category = 'health', updated_at = ? WHERE category = 'toiletry'", (now,))
        rows = self._conn.execute("SELECT id, note FROM transactions WHERE category = 'vehicles'").fetchall()
        self._conn.executemany("UPDATE transactions SET category = 'fuel', updated_at = ? WHERE id = ?",
                               [(now, tid) for tid, note in rows if categories.is_fuel(note)])
        # El presupuesto de Higiene se suma al de Salud, mes a mes: el total no cambia en ninguno.
        plan = {key: dict(self._conn.execute("SELECT valid_from, cents FROM plan WHERE kind = 'budget' AND key = ?", (key,)))
                for key in ("health", "toiletry")}
        if plan["toiletry"]:
            at = lambda values, month: values[max(m for m in values if m <= month)] if min(values, default="9") <= month else 0  # noqa: E731
            for month in {*plan["health"], *plan["toiletry"]}:
                self._conn.execute("INSERT OR REPLACE INTO plan (kind, key, valid_from, cents) VALUES ('budget', 'health', ?, ?)",
                                   (month, at(plan["health"], month) + at(plan["toiletry"], month)))
            self._conn.execute("DELETE FROM plan WHERE kind = 'budget' AND key = 'toiletry'")
        # Combustible ocupa la casilla de Higiene o, si estaba oculta, la primera vacía.
        row = self._conn.execute("SELECT value FROM meta WHERE key = 'settings'").fetchone()
        saved = json.loads(row[0]) if row else {}
        cats = saved.get("categories") or {}
        cats.get("names", {}).pop("toiletry", None)
        slots = cats.get("slots")
        if slots:
            free = "toiletry" if "toiletry" in slots else None
            if free in slots:
                slots[slots.index(free)] = "fuel"
        if row:
            self._conn.execute("UPDATE meta SET value = ? WHERE key = 'settings'", (json.dumps(saved),))

    def get_meta(self, key: str) -> str | None:
        rows = self._rows("SELECT value FROM meta WHERE key = ?", (key,))
        return rows[0]["value"] if rows else None

    def set_meta(self, key: str, value: str) -> None:
        self._exec("INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                   (key, value))

    def last_created_at(self) -> str | None:
        """Cuándo se apuntó (creó) el último movimiento, en UTC ISO."""
        rows = self._rows("SELECT MAX(created_at) AS at FROM transactions WHERE deleted_at IS NULL")
        return rows[0]["at"] if rows else None

    def _rows(self, sql: str, params=()) -> list[dict]:
        with self._lock:
            cur = self._conn.execute(sql, params)
            cols = [c[0] for c in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]

    def _exec(self, sql: str, params=()) -> int:
        with self._lock, self._conn:
            return self._conn.execute(sql, params).rowcount

    # --- Movimientos ---------------------------------------------------------------------

    def list(self, date_from: str | None = None, date_to: str | None = None,
             category: str | None = None, limit: int | None = None) -> list[dict]:
        sql = f"SELECT {', '.join(FIELDS)}, debt_id, goal_id, split_pending FROM transactions WHERE deleted_at IS NULL"
        params: list = []
        if date_from:
            sql += " AND date >= ?"
            params.append(date_from)
        if date_to:
            sql += " AND date <= ?"
            params.append(date_to)
        if category:
            sql += " AND category = ?"
            params.append(category)
        sql += " ORDER BY date DESC, created_at DESC"
        if limit:
            sql += " LIMIT ?"
            params.append(limit)
        rows = self._rows(sql, params)
        for r in rows:
            r["split_pending"] = bool(r["split_pending"])
        return rows

    def upsert(self, items: list[dict], source: str = "app") -> int:
        """Crea o actualiza por ID. Un movimiento ya borrado sigue borrado.

        Si trae la clave debt_id, lo enlaza a esa deuda (None = desenlazar); si no la trae, no toca el
        enlace (con goal_id, el de la bucket list, y split_pending, la marca de "por repartir", igual). En los dos casos, el pago enlazado se actualiza con el importe, la fecha y la nota."""
        now = _now()
        with self._lock, self._conn:
            for t in items:
                before = self._conn.execute("SELECT cents, date FROM transactions WHERE id = ? AND deleted_at IS NULL",
                                            (t["id"],)).fetchone()
                self._conn.execute(
                    "INSERT INTO transactions (id, date, type, category, cents, note, source, created_at, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
                    " ON CONFLICT(id) DO UPDATE SET date=excluded.date, type=excluded.type,"
                    " category=excluded.category, cents=excluded.cents, note=excluded.note,"
                    " updated_at=excluded.updated_at WHERE transactions.deleted_at IS NULL",
                    (t["id"], t["date"], t["type"], t["category"], t["cents"], t.get("note", ""),
                     source, now, now),
                )
                if "debt_id" in t:
                    self._conn.execute("UPDATE transactions SET debt_id = ? WHERE id = ? AND deleted_at IS NULL",
                                       (t["debt_id"], t["id"]))
                if "goal_id" in t:
                    self._conn.execute("UPDATE transactions SET goal_id = ? WHERE id = ? AND deleted_at IS NULL",
                                       (t["goal_id"], t["id"]))
                # Solo suma el Ahorro. Si el elemento se borró mientras el móvil no tenía conexión, queda sin enlazar.
                self._conn.execute("UPDATE transactions SET goal_id = NULL WHERE id = ? AND goal_id IS NOT NULL"
                                   " AND (category != 'to_savings' OR goal_id NOT IN"
                                   " (SELECT id FROM goals WHERE deleted_at IS NULL))", (t["id"],))
                if "split_pending" in t:
                    self._conn.execute("UPDATE transactions SET split_pending = ? WHERE id = ? AND deleted_at IS NULL",
                                       (int(t["split_pending"]), t["id"]))
                self._sync_payment(t["id"], now)
                if before:
                    self._income_changed(t, before, now)
        return len(items)

    def _income_changed(self, t: dict, before: tuple, now: str) -> None:
        """Al editar un ingreso con nómina cambia lo recibido, nunca el bruto, la Seguridad Social ni el IRPF.
        Si junta varias nóminas no se sabe cuál cambia: se deja y la pantalla enseña la diferencia."""
        if t["type"] != "income" or t["category"] != "salary":
            self._conn.execute("UPDATE payslips SET transaction_id = NULL WHERE transaction_id = ?", (t["id"],))
            return
        linked = self._conn.execute("SELECT id, received_cents, date FROM payslips WHERE transaction_id = ?"
                                    " AND deleted_at IS NULL", (t["id"],)).fetchall()
        if len(linked) == 1 and linked[0][1] == before[0]:
            self._conn.execute("UPDATE payslips SET received_cents = ?, updated_at = ? WHERE id = ?",
                               (t["cents"], now, linked[0][0]))

    def _sync_payment(self, txn_id: str, now: str) -> None:
        """Deja el pago de la deuda igual que su gasto (con el cerrojo y la transacción ya abiertos)."""
        t = self._conn.execute("SELECT type, date, cents, note, debt_id FROM transactions"
                               " WHERE id = ? AND deleted_at IS NULL", (txn_id,)).fetchone()
        if t is None:
            return                                  # borrado: su pago ya se quitó al borrarlo
        kind, day, cents, note, debt_id = t
        if debt_id and (kind != "expense" or not self._conn.execute(
                "SELECT 1 FROM debts WHERE id = ? AND deleted_at IS NULL", (debt_id,)).fetchone()):
            # Solo los gastos pagan deudas. Si la deuda se borró mientras el móvil no tenía conexión,
            # el gasto se guarda igualmente, sin enlazar.
            debt_id = None
            self._conn.execute("UPDATE transactions SET debt_id = NULL WHERE id = ?", (txn_id,))
        link = self._conn.execute("SELECT id, debt_id, adopted FROM debt_payments"
                                  " WHERE txn_id = ? AND deleted_at IS NULL", (txn_id,)).fetchone()
        if link and link[1] != debt_id:
            if link[2]:     # estaba apuntado a mano antes de enlazar: vuelve a quedar suelto
                self._conn.execute("UPDATE debt_payments SET txn_id = NULL, adopted = 0 WHERE id = ?", (link[0],))
            else:
                self._conn.execute("UPDATE debt_payments SET deleted_at = ? WHERE id = ?", (now, link[0]))
            link = None
        if not debt_id:
            return
        if link is None:
            # ¿Ya estaba apuntado a mano? Mismo importe y como mucho ADOPT_DAYS días: se aprovecha.
            manual = self._conn.execute(
                "SELECT id FROM debt_payments WHERE debt_id = ? AND txn_id IS NULL AND deleted_at IS NULL"
                " AND cents = ? AND ABS(julianday(date) - julianday(?)) <= ?"
                " ORDER BY ABS(julianday(date) - julianday(?)), created_at LIMIT 1",
                (debt_id, cents, day, ADOPT_DAYS, day)).fetchone()
            if manual is None:
                self._conn.execute(
                    "INSERT INTO debt_payments (id, debt_id, date, cents, note, created_at, txn_id)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)", (str(uuid.uuid4()), debt_id, day, cents, note, now, txn_id))
                return
            self._conn.execute("UPDATE debt_payments SET txn_id = ?, adopted = 1 WHERE id = ?", (txn_id, manual[0]))
        # Un pago escrito a mano conserva su nota si el gasto no tiene.
        self._conn.execute("UPDATE debt_payments SET date = ?, cents = ?,"
                           " note = CASE WHEN ? = '' AND adopted THEN note ELSE ? END"
                           " WHERE txn_id = ? AND deleted_at IS NULL", (day, cents, note, note, txn_id))

    def delete(self, ids: list[str]) -> int:
        now = _now()
        with self._lock, self._conn:
            cur = self._conn.executemany(
                "UPDATE transactions SET deleted_at = ?, updated_at = ? WHERE id = ? AND deleted_at IS NULL",
                [(now, now, i) for i in ids],
            )
            deleted = cur.rowcount
            self._conn.executemany("UPDATE debt_payments SET deleted_at = ? WHERE txn_id = ? AND deleted_at IS NULL",
                                   [(now, i) for i in ids])
            # La nómina de un ingreso borrado se queda, sin enlace.
            self._conn.executemany("UPDATE payslips SET transaction_id = NULL WHERE transaction_id = ?", [(i,) for i in ids])
            return deleted

    def import_dedup(self, items: list[dict], source: str) -> tuple[int, int]:
        """Importa evitando duplicados por contenido (fecha, tipo, categoría, importe, nota).

        Cuenta repeticiones: si el CSV trae dos cafés iguales el mismo día y ya hay uno, añade uno.
        Así reimportar el mismo CSV, o uno más reciente, solo añade lo nuevo.
        """
        key = lambda t: (t["date"], t["type"], t["category"], t["cents"], t.get("note", ""))  # noqa: E731
        existing = Counter(key(t) for t in self.list())
        new = []
        for t in items:
            k = key(t)
            if existing[k] > 0:
                existing[k] -= 1
            else:
                new.append({**t, "id": str(uuid.uuid4())})
        self.upsert(new, source=source)
        return len(new), len(items) - len(new)

    def count(self) -> int:
        with self._lock:
            return self._conn.execute("SELECT COUNT(*) FROM transactions WHERE deleted_at IS NULL").fetchone()[0]

    # --- Plan: presupuestos, gastos fijos y objetivos ------------------------------------

    def plan_rows(self, kind: str | None = None) -> list[dict]:
        sql = "SELECT kind, key, valid_from, cents FROM plan"
        params: tuple = ()
        if kind:
            sql += " WHERE kind = ?"
            params = (kind,)
        return self._rows(sql + " ORDER BY kind, key, valid_from", params)

    def set_plan(self, kind: str, key: str, cents: int, valid_from: str) -> None:
        self._exec(
            "INSERT INTO plan (kind, key, valid_from, cents) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (kind, key, valid_from) DO UPDATE SET cents = excluded.cents",
            (kind, key, valid_from, cents),
        )

    # --- Deudas ----------------------------------------------------------------------------

    def debts(self) -> list[dict]:
        debts = self._rows("SELECT id, creditor, initial_cents, note, created_at FROM debts"
                           " WHERE deleted_at IS NULL ORDER BY created_at")
        payments = self._rows("SELECT id, debt_id, date, cents, note, txn_id FROM debt_payments"
                              " WHERE deleted_at IS NULL ORDER BY date DESC, created_at DESC")
        for d in debts:
            d["payments"] = [p for p in payments if p["debt_id"] == d["id"]]
        return debts

    def upsert_debt(self, d: dict) -> None:
        self._exec(
            "INSERT INTO debts (id, creditor, initial_cents, note, created_at) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT (id) DO UPDATE SET creditor = excluded.creditor,"
            " initial_cents = excluded.initial_cents, note = excluded.note WHERE debts.deleted_at IS NULL",
            (d["id"], d["creditor"], d["initial_cents"], d.get("note", ""), d.get("created_at") or _now()),
        )

    def delete_debt(self, debt_id: str) -> int:
        """Borra la deuda; sus gastos se quedan, ya sin enlazar."""
        with self._lock, self._conn:
            self._conn.execute("UPDATE transactions SET debt_id = NULL WHERE debt_id = ?", (debt_id,))
            return self._conn.execute("UPDATE debts SET deleted_at = ? WHERE id = ? AND deleted_at IS NULL",
                                      (_now(), debt_id)).rowcount

    def debt_exists(self, debt_id: str) -> bool:
        return bool(self._rows("SELECT 1 AS x FROM debts WHERE id = ? AND deleted_at IS NULL", (debt_id,)))

    def upsert_payment(self, p: dict) -> None:
        self._exec(
            "INSERT INTO debt_payments (id, debt_id, date, cents, note, created_at) VALUES (?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (id) DO UPDATE SET date = excluded.date, cents = excluded.cents,"
            " note = excluded.note WHERE debt_payments.deleted_at IS NULL",
            (p["id"], p["debt_id"], p["date"], p["cents"], p.get("note", ""), _now()),
        )

    def delete_payment(self, payment_id: str) -> int:
        """Borra el pago; si venía de un gasto, el gasto se queda, ya sin enlazar."""
        with self._lock, self._conn:
            self._conn.execute("UPDATE transactions SET debt_id = NULL WHERE id ="
                               " (SELECT txn_id FROM debt_payments WHERE id = ? AND deleted_at IS NULL)", (payment_id,))
            return self._conn.execute("UPDATE debt_payments SET deleted_at = ? WHERE id = ? AND deleted_at IS NULL",
                                      (_now(), payment_id)).rowcount

    # --- Bucket list ------------------------------------------------------------------------

    def goals(self) -> list[dict]:
        """linked_cents: lo que suman sus ahorros enlazados (se calcula siempre)."""
        return self._rows("SELECT g.id, g.name, g.price_cents, g.done,"
                          " COALESCE(SUM(t.cents), 0) AS linked_cents FROM goals g"
                          " LEFT JOIN transactions t ON t.goal_id = g.id AND t.deleted_at IS NULL"
                          " WHERE g.deleted_at IS NULL GROUP BY g.id ORDER BY g.done, g.created_at")

    def upsert_goal(self, g: dict) -> None:
        self._exec(
            "INSERT INTO goals (id, name, price_cents, done, created_at) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT (id) DO UPDATE SET name = excluded.name, price_cents = excluded.price_cents,"
            " done = excluded.done WHERE goals.deleted_at IS NULL",
            (g["id"], g["name"], g["price_cents"], int(bool(g.get("done"))), _now()),
        )

    def delete_goal(self, goal_id: str) -> int:
        """Borra el elemento; sus ahorros se quedan, ya sin enlazar."""
        with self._lock, self._conn:
            self._conn.execute("UPDATE transactions SET goal_id = NULL WHERE goal_id = ?", (goal_id,))
            return self._conn.execute("UPDATE goals SET deleted_at = ? WHERE id = ? AND deleted_at IS NULL",
                                      (_now(), goal_id)).rowcount

    # --- Nóminas, sueldos y renta ------------------------------------------------------------

    def payslips(self) -> list[dict]:
        return self._rows(
            "SELECT p.id, p.date, p.kind, p.payer, p.gross_cents, p.ss_cents, p.irpf_cents, p.received_cents,"
            " p.transaction_id, p.note, t.cents AS income_cents FROM payslips p"
            " LEFT JOIN transactions t ON t.id = p.transaction_id AND t.deleted_at IS NULL"
            " WHERE p.deleted_at IS NULL ORDER BY p.date, p.created_at")

    def save_payslip(self, p: dict, create_income: bool) -> None:
        """Guarda la nómina y deja su ingreso al día, todo o nada. Reenviarla no duplica nada.

        - create_income: crea el ingreso con lo recibido (su ID sale del de la nómina).
        - Si el ingreso cuadraba con sus nóminas y cambia lo recibido o la fecha, se actualiza. Si no
          cuadraba (falta el finiquito, por ejemplo), no se toca."""
        now = _now()
        with self._lock, self._conn:
            old = self._conn.execute("SELECT transaction_id, date, deleted_at FROM payslips WHERE id = ?", (p["id"],)).fetchone()
            if old and old[2]:
                return                                  # borrada: un reenvío tardío no la recupera
            txn_id = p["transaction_id"]
            if create_income:
                txn_id = str(uuid.uuid5(uuid.UUID(p["id"]), "income"))
                self._conn.execute(
                    "INSERT INTO transactions (id, date, type, category, cents, note, source, created_at, updated_at)"
                    " VALUES (?, ?, 'income', 'salary', ?, ?, 'payslip', ?, ?)"
                    " ON CONFLICT (id) DO UPDATE SET deleted_at = NULL, date = excluded.date, cents = excluded.cents,"
                    " type = 'income', category = 'salary', updated_at = excluded.updated_at",
                    (txn_id, p["date"], p["received_cents"], p["note"], now, now))
            same = bool(old and txn_id and old[0] == txn_id)
            matched = same and self._received(txn_id) == self._income(txn_id)
            self._conn.execute(
                "INSERT INTO payslips (id, date, kind, payer, gross_cents, ss_cents, irpf_cents, received_cents,"
                " transaction_id, note, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT (id) DO UPDATE SET date = excluded.date, kind = excluded.kind, payer = excluded.payer,"
                " gross_cents = excluded.gross_cents, ss_cents = excluded.ss_cents, irpf_cents = excluded.irpf_cents,"
                " received_cents = excluded.received_cents, transaction_id = excluded.transaction_id,"
                " note = excluded.note, updated_at = excluded.updated_at",
                (p["id"], p["date"], p["kind"], p["payer"], p["gross_cents"], p["ss_cents"], p["irpf_cents"],
                 p["received_cents"], txn_id, p["note"], now, now))
            if matched and not create_income:
                total = self._received(txn_id)
                if total > 0:
                    self._conn.execute("UPDATE transactions SET cents = ?, updated_at = ? WHERE id = ? AND cents != ?",
                                       (total, now, txn_id, total))
                alone = self._conn.execute("SELECT COUNT(*) FROM payslips WHERE transaction_id = ? AND deleted_at IS NULL",
                                           (txn_id,)).fetchone()[0] == 1
                if alone and old[1] != p["date"]:
                    self._conn.execute("UPDATE transactions SET date = ?, updated_at = ? WHERE id = ? AND date = ?",
                                       (p["date"], now, txn_id, old[1]))

    def _received(self, txn_id: str) -> int:
        return self._conn.execute("SELECT COALESCE(SUM(received_cents), 0) FROM payslips WHERE transaction_id = ?"
                                  " AND deleted_at IS NULL", (txn_id,)).fetchone()[0]

    def _income(self, txn_id: str) -> int | None:
        row = self._conn.execute("SELECT cents FROM transactions WHERE id = ? AND deleted_at IS NULL", (txn_id,)).fetchone()
        return row[0] if row else None

    def delete_payslip(self, payslip_id: str, delete_income: bool) -> int:
        """Borra la nómina y, si se pide, su ingreso (salvo que lo comparta con otra nómina)."""
        now = _now()
        with self._lock, self._conn:
            row = self._conn.execute("SELECT transaction_id FROM payslips WHERE id = ? AND deleted_at IS NULL",
                                     (payslip_id,)).fetchone()
            if not row:
                return 0
            self._conn.execute("UPDATE payslips SET deleted_at = ?, updated_at = ? WHERE id = ?", (now, now, payslip_id))
            if delete_income and row[0] and not self._conn.execute(
                    "SELECT 1 FROM payslips WHERE transaction_id = ? AND deleted_at IS NULL", (row[0],)).fetchone():
                self._conn.execute("UPDATE transactions SET deleted_at = ?, updated_at = ? WHERE id = ? AND deleted_at IS NULL",
                                   (now, now, row[0]))
            return 1

    def salaries(self) -> list[dict]:
        return self._rows("SELECT id, valid_from, payer, annual_cents, payments, card FROM salaries"
                          " WHERE deleted_at IS NULL ORDER BY valid_from")

    def save_salary(self, x: dict) -> None:
        self._exec("INSERT INTO salaries (id, valid_from, payer, annual_cents, payments, card) VALUES (?, ?, ?, ?, ?, ?)"
                   " ON CONFLICT (id) DO UPDATE SET valid_from = excluded.valid_from, payer = excluded.payer,"
                   " annual_cents = excluded.annual_cents, payments = excluded.payments, card = excluded.card WHERE salaries.deleted_at IS NULL",
                   (x["id"], x["valid_from"], x["payer"], x["annual_cents"], x["payments"], x["card"]))

    def delete_salary(self, salary_id: str) -> int:
        return self._exec("UPDATE salaries SET deleted_at = ? WHERE id = ? AND deleted_at IS NULL", (_now(), salary_id))

    def tax_years(self) -> dict[int, str]:
        return {r["year"]: r["data"] for r in self._rows("SELECT year, data FROM tax_years")}

    def save_tax_year(self, year: int, data: str) -> None:
        self._exec("INSERT INTO tax_years (year, data) VALUES (?, ?) ON CONFLICT (year) DO UPDATE SET data = excluded.data",
                   (year, data))
