"""Movimientos en SQLite. Fuente de verdad de las finanzas.

- Los IDs los genera la app (UUID) para que los envíos desde la cola sin conexión sean
  idempotentes: reenviar el mismo movimiento no lo duplica.
- Borrar es un borrado lógico (deleted_at): un borrado que llega tarde no se pierde.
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

_SCHEMA = """
CREATE TABLE IF NOT EXISTS transactions (
    id TEXT PRIMARY KEY,
    date TEXT NOT NULL,                       -- YYYY-MM-DD, fecha local
    type TEXT NOT NULL CHECK (type IN ('expense', 'income')),
    category TEXT NOT NULL,
    cents INTEGER NOT NULL CHECK (cents > 0),
    note TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'app',       -- app | monefy | telegram
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_transactions_date ON transactions (date);
"""

FIELDS = ("id", "date", "type", "category", "cents", "note", "source", "created_at", "updated_at")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path):
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(_SCHEMA)
        self._lock = threading.Lock()

    def _rows(self, sql: str, params=()) -> list[dict]:
        with self._lock:
            cur = self._conn.execute(sql, params)
            cols = [c[0] for c in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]

    def list(self, date_from: str | None = None, date_to: str | None = None,
             category: str | None = None, limit: int | None = None) -> list[dict]:
        sql = f"SELECT {', '.join(FIELDS)} FROM transactions WHERE deleted_at IS NULL"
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
        """Crea o actualiza por ID. Un movimiento ya borrado sigue borrado."""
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
        return len(items)

    def delete(self, ids: list[str]) -> int:
        now = _now()
        with self._lock, self._conn:
            cur = self._conn.executemany(
                "UPDATE transactions SET deleted_at = ?, updated_at = ? WHERE id = ? AND deleted_at IS NULL",
                [(now, now, i) for i in ids],
            )
            return cur.rowcount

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
