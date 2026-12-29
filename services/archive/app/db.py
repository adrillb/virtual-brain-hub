"""Archivo en SQLite: colecciones con sus campos, fichas y las veces que se ha hecho cada una.

- Colección: nombre, icono y cómo se llama en ella lo pendiente y lo hecho ('Por probar' / 'He ido').
  holds = sus fichas agrupan otras (un viaje, con sus restaurantes y planes).
- Campo: dato propio de una colección. Los valores van en la ficha (JSON: id del campo -> valor), así que añadir
  o quitar un campo no toca las fichas; al quitarlo, lo escrito se conserva sin verse.
- Vez (visits): un día en que se fue, se vio o se hizo. Todo opcional, también la fecha.
- Borrar es lógico (deleted_at), salvo las veces.
"""

# Python 3.13 (la Pi) evalúa las anotaciones al definir la clase: así se evalúan más tarde.
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS collections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    icon TEXT NOT NULL DEFAULT 'star',
    todo_label TEXT NOT NULL DEFAULT 'Pendientes',
    done_label TEXT NOT NULL DEFAULT 'Hechos',
    holds INTEGER NOT NULL DEFAULT 0,
    position INTEGER NOT NULL DEFAULT 0,
    deleted_at TEXT
);
CREATE TABLE IF NOT EXISTS fields (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    collection_id INTEGER NOT NULL REFERENCES collections (id),
    name TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('text', 'long', 'number', 'choice', 'link', 'date', 'list')),
    options TEXT NOT NULL DEFAULT '[]',       -- JSON: las opciones de 'choice'
    position INTEGER NOT NULL DEFAULT 0,
    deleted_at TEXT
);
CREATE TABLE IF NOT EXISTS entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    collection_id INTEGER NOT NULL REFERENCES collections (id),
    title TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '[]',          -- JSON
    vals TEXT NOT NULL DEFAULT '{}',          -- JSON: id del campo -> valor
    done INTEGER NOT NULL DEFAULT 0,
    parent_id INTEGER REFERENCES entries (id),
    source_ref TEXT UNIQUE,                   -- de dónde se importó, para no duplicar
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_entries_collection ON entries (collection_id);
CREATE TABLE IF NOT EXISTS visits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL REFERENCES entries (id),
    day TEXT,                                 -- YYYY-MM-DD; NULL = no se sabe cuándo
    rating INTEGER CHECK (rating BETWEEN 1 AND 10),
    who TEXT NOT NULL DEFAULT '[]',           -- JSON: nombres
    comment TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_visits_entry ON visits (entry_id);
"""

_JSON = {"options", "tags", "vals", "who"}


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path, defaults: list[dict]):
        """defaults: colecciones con las que empieza una base nueva."""
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._lock = threading.RLock()
        # executescript confirma por su cuenta: la versión se apunta al final, así que un arranque cortado se repite.
        new = self._conn.execute("PRAGMA user_version").fetchone()[0] == 0
        self._conn.executescript(_SCHEMA)
        with self._conn:
            if new and not self._conn.execute("SELECT 1 FROM collections").fetchone():
                for i, c in enumerate(defaults):
                    self._save_collection(None, {k: v for k, v in c.items() if k != "fields"} | {"position": i}, c["fields"])
            self._conn.execute(f"PRAGMA user_version = {VERSION}")

    def _rows(self, sql: str, params=()) -> list[dict]:
        with self._lock:
            cur = self._conn.execute(sql, params)
            cols = [c[0] for c in cur.description]
            return [{k: json.loads(v) if k in _JSON else v for k, v in zip(cols, r)} for r in cur.fetchall()]

    def _write(self, table: str, row_id: int | None, fields: dict) -> int:
        values = [json.dumps(v, ensure_ascii=False) if k in _JSON else v for k, v in fields.items()]
        if row_id is None:
            return self._conn.execute(f"INSERT INTO {table} ({', '.join(fields)}) VALUES ({', '.join('?' * len(fields))})",
                                      values).lastrowid
        if fields:
            self._conn.execute(f"UPDATE {table} SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?", (*values, row_id))
        return row_id

    # --- Colecciones y campos ------------------------------------------------------------------

    def collections(self) -> list[dict]:
        fields = self._rows("SELECT id, collection_id, name, kind, options FROM fields WHERE deleted_at IS NULL ORDER BY position, id")
        out = self._rows("SELECT id, name, icon, todo_label, done_label, holds FROM collections "
                         "WHERE deleted_at IS NULL ORDER BY position, id")
        for c in out:
            c["holds"] = bool(c["holds"])
            c["fields"] = [{k: v for k, v in f.items() if k != "collection_id"} for f in fields if f["collection_id"] == c["id"]]
        return out

    def _save_collection(self, collection_id: int | None, values: dict, fields: list[dict] | None) -> int:
        if collection_id is None and "position" not in values:
            values = {**values, "position": self._conn.execute("SELECT COALESCE(MAX(position), 0) + 1 FROM collections").fetchone()[0]}
        cid = self._write("collections", collection_id, values)
        if fields is not None:
            kept = [f["id"] for f in fields if f.get("id")]
            self._conn.execute(f"UPDATE fields SET deleted_at = ? WHERE collection_id = ? AND deleted_at IS NULL "
                               f"AND id NOT IN ({','.join('?' * len(kept))})", (_now(), cid, *kept))
            for i, f in enumerate(fields):
                row = {"name": f["name"], "options": f.get("options") or [], "position": i}
                self._write("fields", f.get("id"), row if f.get("id") else {**row, "kind": f["kind"], "collection_id": cid})
        return cid

    def save_collection(self, collection_id: int | None, values: dict, fields: list[dict] | None) -> int:
        """fields: la lista completa y en orden (los que falten se quitan); None = no tocarlos."""
        with self._lock, self._conn:
            return self._save_collection(collection_id, values, fields)

    def order_collections(self, ids: list[int]) -> None:
        with self._lock, self._conn:
            self._conn.executemany("UPDATE collections SET position = ? WHERE id = ?", [(i, c) for i, c in enumerate(ids)])

    def delete_collection(self, collection_id: int) -> None:
        with self._lock, self._conn:
            self._conn.execute("UPDATE entries SET parent_id = NULL WHERE parent_id IN "
                               "(SELECT id FROM entries WHERE collection_id = ?)", (collection_id,))
            self._write("collections", collection_id, {"deleted_at": _now()})

    def set_options(self, field_id: int, options: list[str]) -> None:
        with self._lock, self._conn:
            self._write("fields", field_id, {"options": options})

    # --- Fichas --------------------------------------------------------------------------------

    def entries(self, entry_id: int | None = None) -> list[dict]:
        extra, params = (" AND e.id = ?", (entry_id,)) if entry_id is not None else ("", ())
        out = self._rows("SELECT e.id, e.collection_id, e.title, e.note, e.tags, e.vals, e.done, e.parent_id, e.created_at, "
                         "e.updated_at FROM entries e JOIN collections c ON c.id = e.collection_id "
                         f"WHERE e.deleted_at IS NULL AND c.deleted_at IS NULL{extra} ORDER BY e.id", params)
        visits: dict[int, list[dict]] = {}
        where = " WHERE entry_id = ?" if entry_id is not None else ""
        for v in self._rows("SELECT id, entry_id, day, rating, who, comment FROM visits" + where +
                            " ORDER BY day IS NULL, day DESC, id DESC", params):
            visits.setdefault(v.pop("entry_id"), []).append(v)
        for e in out:
            e["done"] = bool(e["done"])
            e["values"] = e.pop("vals")
            e["visits"] = visits.get(e["id"], [])
        return out

    def refs(self) -> dict[str, int]:
        """Lo ya importado, también si después se ha borrado: no vuelve a entrar."""
        return {r["source_ref"]: r["id"] for r in self._rows("SELECT source_ref, id FROM entries WHERE source_ref IS NOT NULL")}

    def save_entry(self, entry_id: int | None, fields: dict) -> int:
        now = _now()
        if "values" in fields:
            fields = {**{k: v for k, v in fields.items() if k != "values"}, "vals": fields["values"]}
        with self._lock, self._conn:
            return self._write("entries", entry_id, {**fields, "updated_at": now, **({} if entry_id else {"created_at": now})})

    def delete_entry(self, entry_id: int) -> None:
        with self._lock, self._conn:
            self._conn.execute("UPDATE entries SET parent_id = NULL WHERE parent_id = ?", (entry_id,))
            self._write("entries", entry_id, {"deleted_at": _now()})

    # --- Veces ---------------------------------------------------------------------------------

    def save_visit(self, visit_id: int | None, entry_id: int, fields: dict) -> int:
        with self._lock, self._conn:
            if visit_id is None:
                fields = {**fields, "entry_id": entry_id}
                self._write("entries", entry_id, {"done": 1})
            vid = self._write("visits", visit_id, fields)
            self._write("entries", entry_id, {"updated_at": _now()})
            return vid

    def delete_visit(self, visit_id: int) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM visits WHERE id = ?", (visit_id,))
