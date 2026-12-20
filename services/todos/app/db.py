"""ToDos y Objetivos en SQLite.

- ToDos: título, nota, etiquetas (0-N, reutilizables) y una etiqueta temporal (horizon). Las
  temporales con plazo guardan su fecha límite (due_date) al ponerlas; largo plazo no tiene.
- Objetivos: título, nota y, opcionales, fecha objetivo, progreso manual e hitos.
- Borrar es lógico (deleted_at). Los IDs son enteros cortos para poder decir "el 12" al bot.
"""

# Python 3.13 (la Pi) evalúa las anotaciones al definir la clase: así se evalúan más tarde.
from __future__ import annotations

import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS todos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    horizon TEXT NOT NULL CHECK (horizon IN ('today', 'tomorrow', 'next_3_days', 'week', 'month', 'long_term')),
    due_date TEXT,                            -- YYYY-MM-DD local; NULL en largo plazo
    source TEXT NOT NULL DEFAULT 'web',       -- web | telegram
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    done_at TEXT,
    deleted_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_todos_due ON todos (due_date);
CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE
);
CREATE TABLE IF NOT EXISTS todo_tags (
    todo_id INTEGER NOT NULL REFERENCES todos (id),
    tag_id INTEGER NOT NULL REFERENCES tags (id),
    PRIMARY KEY (todo_id, tag_id)
);
CREATE TABLE IF NOT EXISTS goals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    target_date TEXT,                         -- YYYY-MM-DD, opcional
    progress INTEGER CHECK (progress BETWEEN 0 AND 100),  -- manual, opcional
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    done_at TEXT,
    deleted_at TEXT
);
CREATE TABLE IF NOT EXISTS milestones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    goal_id INTEGER NOT NULL REFERENCES goals (id),
    title TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    done_at TEXT
);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path):
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._lock = threading.Lock()
        self._migrate()
        self._conn.execute("PRAGMA foreign_keys=ON")

    def _migrate(self) -> None:
        version = self._conn.execute("PRAGMA user_version").fetchone()[0]
        exists = self._conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='todos'").fetchone()
        # Las claves foráneas se desactivan mientras se recrea la tabla (no se puede dentro de una transacción).
        self._conn.execute("PRAGMA foreign_keys=OFF")
        with self._conn:
            if exists and version < 2:
                # v2: etiqueta temporal 'tomorrow'. SQLite no cambia un CHECK: se crea la tabla nueva,
                # se copia y se cambia el nombre (así todo_tags sigue apuntando a "todos").
                ddl = _SCHEMA[_SCHEMA.index("CREATE TABLE IF NOT EXISTS todos ("):_SCHEMA.index(");") + 2]
                self._conn.execute(ddl.replace("IF NOT EXISTS todos (", "todos_new ("))
                self._conn.execute("INSERT INTO todos_new SELECT * FROM todos")
                self._conn.execute("DROP TABLE todos")
                self._conn.execute("ALTER TABLE todos_new RENAME TO todos")
            self._conn.executescript(_SCHEMA)
            self._conn.execute("PRAGMA user_version = 2")

    def _rows(self, sql: str, params=()) -> list[dict]:
        with self._lock:
            cur = self._conn.execute(sql, params)
            cols = [c[0] for c in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]

    # --- ToDos ---------------------------------------------------------------------------

    def todos(self, include_done_since: str | None = None, ids: list[int] | None = None) -> list[dict]:
        """Pendientes y, si se pide, los hechos desde una fecha (ISO). Con sus etiquetas."""
        where = ["t.deleted_at IS NULL"]
        params: list = []
        if ids is not None:
            where.append(f"t.id IN ({','.join('?' * len(ids))})" if ids else "0")
            params += ids
        elif include_done_since:
            where.append("(t.done_at IS NULL OR t.done_at >= ?)")
            params.append(include_done_since)
        else:
            where.append("t.done_at IS NULL")
        rows = self._rows(
            f"""SELECT t.id, t.title, t.note, t.horizon, t.due_date, t.created_at, t.done_at,
                       COALESCE(GROUP_CONCAT(g.name, char(31)), '') AS tags
                FROM todos t
                LEFT JOIN todo_tags tt ON tt.todo_id = t.id
                LEFT JOIN tags g ON g.id = tt.tag_id
                WHERE {' AND '.join(where)}
                GROUP BY t.id
                ORDER BY t.due_date IS NULL, t.due_date, t.id""",
            params,
        )
        for r in rows:
            r["tags"] = sorted(filter(None, r["tags"].split(chr(31))), key=str.lower)
        return rows

    def todo(self, todo_id: int) -> dict | None:
        found = self.todos(ids=[todo_id])
        return found[0] if found else None

    def save_todo(self, todo_id: int | None, fields: dict, tags: list[str] | None, source: str) -> int:
        """Crea (todo_id None) o actualiza los campos dados. tags None = no tocar las etiquetas."""
        now = _now()
        with self._lock, self._conn:
            if todo_id is None:
                cur = self._conn.execute(
                    "INSERT INTO todos (title, note, horizon, due_date, source, created_at, updated_at) "
                    "VALUES (:title, :note, :horizon, :due_date, :source, :now, :now)",
                    {"note": "", **fields, "source": source, "now": now})
                todo_id = cur.lastrowid
            elif fields:
                sets = ", ".join(f"{k} = :{k}" for k in fields)
                self._conn.execute(f"UPDATE todos SET {sets}, updated_at = :now WHERE id = :id",
                                   {**fields, "now": now, "id": todo_id})
            if tags is not None:
                self._conn.execute("DELETE FROM todo_tags WHERE todo_id = ?", (todo_id,))
                for name in tags:
                    self._conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (name,))
                    tag_id = self._conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()[0]
                    self._conn.execute("INSERT OR IGNORE INTO todo_tags VALUES (?, ?)", (todo_id, tag_id))
            return todo_id

    def set_todo_done(self, todo_id: int, done: bool) -> None:
        with self._lock, self._conn:
            self._conn.execute("UPDATE todos SET done_at = ?, updated_at = ? WHERE id = ?",
                               (_now() if done else None, _now(), todo_id))

    def delete_todo(self, todo_id: int) -> None:
        with self._lock, self._conn:
            self._conn.execute("UPDATE todos SET deleted_at = ? WHERE id = ?", (_now(), todo_id))

    def tags(self) -> list[dict]:
        """Etiquetas en uso por algún ToDo pendiente o hecho, con cuántos pendientes tienen."""
        return self._rows(
            """SELECT g.name, SUM(t.done_at IS NULL) AS open
               FROM tags g JOIN todo_tags tt ON tt.tag_id = g.id JOIN todos t ON t.id = tt.todo_id
               WHERE t.deleted_at IS NULL GROUP BY g.id ORDER BY g.name COLLATE NOCASE""")

    # --- Objetivos -----------------------------------------------------------------------

    def goals(self, ids: list[int] | None = None) -> list[dict]:
        where = "deleted_at IS NULL"
        params: list = []
        if ids is not None:
            where += f" AND id IN ({','.join('?' * len(ids))})" if ids else " AND 0"
            params = list(ids)
        goals = self._rows(
            f"SELECT id, title, note, target_date, progress, created_at, done_at FROM goals WHERE {where} "
            "ORDER BY done_at IS NOT NULL, target_date IS NULL, target_date, id", params)
        if goals:
            ms = self._rows(
                f"SELECT id, goal_id, title, done_at FROM milestones WHERE goal_id IN "
                f"({','.join('?' * len(goals))}) ORDER BY position, id", [g["id"] for g in goals])
            for g in goals:
                g["milestones"] = [{"id": m["id"], "title": m["title"], "done": m["done_at"] is not None}
                                   for m in ms if m["goal_id"] == g["id"]]
        return goals

    def goal(self, goal_id: int) -> dict | None:
        found = self.goals([goal_id])
        return found[0] if found else None

    def save_goal(self, goal_id: int | None, fields: dict, milestones: list[dict] | None) -> int:
        """Crea o actualiza. milestones (lista completa, en orden) sustituye los hitos; None = no tocar."""
        now = _now()
        with self._lock, self._conn:
            if goal_id is None:
                cur = self._conn.execute(
                    "INSERT INTO goals (title, note, target_date, progress, created_at, updated_at) "
                    "VALUES (:title, :note, :target_date, :progress, :now, :now)",
                    {"note": "", "target_date": None, "progress": None, **fields, "now": now})
                goal_id = cur.lastrowid
            elif fields:
                sets = ", ".join(f"{k} = :{k}" for k in fields)
                self._conn.execute(f"UPDATE goals SET {sets}, updated_at = :now WHERE id = :id",
                                   {**fields, "now": now, "id": goal_id})
            if milestones is not None:
                old = {r[0]: r[1] for r in self._conn.execute(
                    "SELECT id, done_at FROM milestones WHERE goal_id = ?", (goal_id,))}
                self._conn.execute("DELETE FROM milestones WHERE goal_id = ?", (goal_id,))
                for pos, m in enumerate(milestones):
                    done_at = (old.get(m.get("id")) or now) if m.get("done") else None
                    self._conn.execute(
                        "INSERT INTO milestones (id, goal_id, title, position, done_at) VALUES (?, ?, ?, ?, ?)",
                        (m.get("id") if m.get("id") in old else None, goal_id, m["title"], pos, done_at))
            return goal_id

    def set_goal_done(self, goal_id: int, done: bool) -> None:
        with self._lock, self._conn:
            self._conn.execute("UPDATE goals SET done_at = ?, updated_at = ? WHERE id = ?",
                               (_now() if done else None, _now(), goal_id))

    def delete_goal(self, goal_id: int) -> None:
        with self._lock, self._conn:
            self._conn.execute("UPDATE goals SET deleted_at = ? WHERE id = ?", (_now(), goal_id))
