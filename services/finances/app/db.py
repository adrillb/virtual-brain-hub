"""Finanzas en SQLite: movimientos, plan (presupuestos, fijos, objetivos), deudas y objetivos.

- Los IDs los genera la app (UUID) para que los envíos desde la cola sin conexión sean
  idempotentes: reenviar el mismo movimiento no lo duplica.
- Borrar es un borrado lógico (deleted_at): un borrado que llega tarde no se pierde.
- El plan guarda cada valor con el mes desde el que vale: cambiarlo no reescribe el pasado.
"""

# Python 3.13 (la Pi) evalúa las anotaciones al definir la clase, y el método Store.list
# taparía el list[...] de las anotaciones siguientes. Con esto se evalúan más tarde, como en 3.14.
from __future__ import annotations

import sqlite3
import threading
import uuid
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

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
    saved_cents INTEGER NOT NULL DEFAULT 0 CHECK (saved_cents >= 0),
    done INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    deleted_at TEXT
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
            for table, column, spec in (("transactions", "debt_id", "TEXT"), ("debt_payments", "txn_id", "TEXT"),
                                        ("debt_payments", "adopted", "INTEGER NOT NULL DEFAULT 0")):
                if column not in [r[1] for r in self._conn.execute(f"PRAGMA table_info({table})")]:
                    self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {spec}")
            self._conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_payments_txn ON debt_payments (txn_id)"
                               " WHERE txn_id IS NOT NULL AND deleted_at IS NULL")
            self._conn.execute("PRAGMA user_version = 3")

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
        sql = f"SELECT {', '.join(FIELDS)}, debt_id FROM transactions WHERE deleted_at IS NULL"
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
        return self._rows(sql, params)

    def upsert(self, items: list[dict], source: str = "app") -> int:
        """Crea o actualiza por ID. Un movimiento ya borrado sigue borrado.

        Si trae la clave debt_id, lo enlaza a esa deuda (None = desenlazar); si no la trae, no toca el
        enlace. En los dos casos, el pago enlazado se actualiza con el importe, la fecha y la nota."""
        now = _now()
        with self._lock, self._conn:
            for t in items:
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
                self._sync_payment(t["id"], now)
        return len(items)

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
        return self._rows("SELECT id, name, price_cents, saved_cents, done FROM goals"
                          " WHERE deleted_at IS NULL ORDER BY done, created_at")

    def upsert_goal(self, g: dict) -> None:
        self._exec(
            "INSERT INTO goals (id, name, price_cents, saved_cents, done, created_at) VALUES (?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (id) DO UPDATE SET name = excluded.name, price_cents = excluded.price_cents,"
            " saved_cents = excluded.saved_cents, done = excluded.done WHERE goals.deleted_at IS NULL",
            (g["id"], g["name"], g["price_cents"], g.get("saved_cents", 0), int(bool(g.get("done"))), _now()),
        )

    def delete_goal(self, goal_id: str) -> int:
        return self._exec("UPDATE goals SET deleted_at = ? WHERE id = ? AND deleted_at IS NULL", (_now(), goal_id))
