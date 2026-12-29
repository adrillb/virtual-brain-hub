"""ToDos y Objetivos en SQLite.

- ToDos: título, nota, etiquetas (0-N, reutilizables) y una etiqueta temporal (horizon). Las
  temporales con plazo guardan su fecha límite (due_date) al ponerlas; en 'date' es el día elegido;
  largo plazo no tiene.
- Objetivos: título, nota y, opcionales, fecha objetivo, progreso manual e hitos.
- Avisos: recordatorios por Telegram a un día y hora (puntuales o repetidos), opcionalmente de un ToDo.
- Borrar es lógico (deleted_at). Los IDs son enteros cortos para poder decir "el 12" al bot.
"""

# Python 3.13 (la Pi) evalúa las anotaciones al definir la clase: así se evalúan más tarde.
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS todos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    horizon TEXT NOT NULL CHECK (horizon IN ('today', 'tomorrow', 'next_3_days', 'week', 'month', 'date', 'long_term')),
    due_date TEXT,                            -- YYYY-MM-DD local; NULL en largo plazo; el día elegido en 'date'
    source TEXT NOT NULL DEFAULT 'web',       -- web | telegram
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    done_at TEXT,
    deleted_at TEXT,
    mt_task_id INTEGER,                       -- tarea de MeisterTask enlazada; NULL = ninguna
    mt_token TEXT,                            -- para abrirla en su web
    mt_user TEXT,                             -- quién la enlazó (con sus permisos se actualiza)
    mt_sent TEXT                              -- JSON con lo último enviado, para saber qué ha cambiado
);
CREATE INDEX IF NOT EXISTS idx_todos_due ON todos (due_date);
CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    color TEXT                                -- '#rrggbb' elegido en Ajustes; NULL = gris
);
CREATE TABLE IF NOT EXISTS todo_tags (
    todo_id INTEGER NOT NULL REFERENCES todos (id),
    tag_id INTEGER NOT NULL REFERENCES tags (id),
    PRIMARY KEY (todo_id, tag_id)
);
-- Lista de control opcional de un ToDo. linked_id: el elemento es otro ToDo; su título y si está hecho se leen
-- siempre de él (los de aquí no cuentan), así que no pueden descuadrarse.
CREATE TABLE IF NOT EXISTS todo_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    todo_id INTEGER NOT NULL REFERENCES todos (id),
    title TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    done_at TEXT,
    linked_id INTEGER REFERENCES todos (id)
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
-- Avisos. Las horas son locales ('YYYY-MM-DDTHH:MM'): "cada día a las 9" sigue siendo a las 9 con el
-- cambio de hora. first_at es el ancla de la repetición; next_at el próximo envío (NULL = ya no quedan).
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    text TEXT NOT NULL DEFAULT '',
    todo_id INTEGER REFERENCES todos (id),
    first_at TEXT NOT NULL,
    repeat TEXT NOT NULL CHECK (repeat IN ('none', 'daily', 'weekdays', 'weekly', 'monthly', 'yearly')),
    next_at TEXT,
    last_sent_at TEXT,                         -- UTC
    urgent INTEGER NOT NULL DEFAULT 0,         -- 1 = se repite cada pocos minutos hasta confirmarlo
    nag_at TEXT,                               -- próxima insistencia (local); NULL = no está esperando
    nag_count INTEGER NOT NULL DEFAULT 0,      -- insistencias enviadas desde el último envío
    snooze_at TEXT,                            -- aplazado hasta (local); NULL = no está aplazado
    source TEXT NOT NULL DEFAULT 'web',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_reminders_next ON reminders (next_at);
-- Pequeño estado del servicio (p. ej. el último repaso mensual enviado).
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
-- Cumpleaños y santos. El día es 'MM-DD'; el año de nacimiento, opcional, es de la persona.
CREATE TABLE IF NOT EXISTS people (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    birth_year INTEGER,
    margin TEXT CHECK (margin IN ('3d', '1w', '2w', '1m')),   -- aviso con margen; NULL = no
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE TABLE IF NOT EXISTS person_dates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id INTEGER NOT NULL REFERENCES people (id),
    kind TEXT NOT NULL CHECK (kind IN ('birthday', 'saint')),
    day TEXT NOT NULL,
    armed_at TEXT NOT NULL,                   -- local: no se envían avisos anteriores a este momento
    greeted_on TEXT,                          -- último día (YYYY-MM-DD) en que se marcó como felicitado
    source_ref TEXT,                          -- de dónde se importó, para no duplicar
    UNIQUE (person_id, kind)
);
-- Avisos ya enviados de cada fecha: el día que se celebra y la tanda (day, again, margin).
CREATE TABLE IF NOT EXISTS person_notices (
    date_id INTEGER NOT NULL REFERENCES person_dates (id) ON DELETE CASCADE,
    occurrence TEXT NOT NULL,
    stage TEXT NOT NULL,
    sent_at TEXT NOT NULL,
    PRIMARY KEY (date_id, occurrence, stage)
);
CREATE TABLE IF NOT EXISTS person_ideas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id INTEGER NOT NULL REFERENCES people (id),
    title TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    done_at TEXT
);
"""

# Columnas de todos antes de la v12.
_OLD_TODO = "id, title, note, horizon, due_date, source, created_at, updated_at, done_at, deleted_at"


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
            if exists and version < 5:
                # v2: etiqueta temporal 'tomorrow'; v5: 'date' (fecha concreta). SQLite no cambia un CHECK:
                # se crea la tabla nueva, se copia y se cambia el nombre (así las demás siguen apuntando a "todos").
                ddl = _SCHEMA[_SCHEMA.index("CREATE TABLE IF NOT EXISTS todos ("):_SCHEMA.index(");") + 2]
                self._conn.execute(ddl.replace("IF NOT EXISTS todos (", "todos_new ("))
                self._conn.execute(f"INSERT INTO todos_new ({_OLD_TODO}) SELECT {_OLD_TODO} FROM todos")
                self._conn.execute("DROP TABLE todos")
                self._conn.execute("ALTER TABLE todos_new RENAME TO todos")
            self._conn.executescript(_SCHEMA)
            if exists and version < 6:
                # v6: avisos urgentes (columnas nuevas en reminders, que existe desde v4).
                cols = {r[1] for r in self._conn.execute("PRAGMA table_info(reminders)")}
                if cols and "urgent" not in cols:
                    self._conn.execute("ALTER TABLE reminders ADD COLUMN urgent INTEGER NOT NULL DEFAULT 0")
                    self._conn.execute("ALTER TABLE reminders ADD COLUMN nag_at TEXT")
                    self._conn.execute("ALTER TABLE reminders ADD COLUMN nag_count INTEGER NOT NULL DEFAULT 0")
            if exists and version < 7:
                # v7: color de las etiquetas.
                cols = {r[1] for r in self._conn.execute("PRAGMA table_info(tags)")}
                if "color" not in cols:
                    self._conn.execute("ALTER TABLE tags ADD COLUMN color TEXT")
            if exists and version < 9:
                # v9: un elemento de la lista de control puede ser otro ToDo.
                if "linked_id" not in {r[1] for r in self._conn.execute("PRAGMA table_info(todo_items)")}:
                    self._conn.execute("ALTER TABLE todo_items ADD COLUMN linked_id INTEGER REFERENCES todos (id)")
            if exists and version < 10:
                # v10: avisos aplazados.
                if "snooze_at" not in {r[1] for r in self._conn.execute("PRAGMA table_info(reminders)")}:
                    self._conn.execute("ALTER TABLE reminders ADD COLUMN snooze_at TEXT")
            if exists and version < 11:
                # v11: notas de cada persona.
                if "note" not in {r[1] for r in self._conn.execute("PRAGMA table_info(people)")}:
                    self._conn.execute("ALTER TABLE people ADD COLUMN note TEXT NOT NULL DEFAULT ''")
            if exists and version < 12:
                # v12: tarea de MeisterTask enlazada.
                cols = {r[1] for r in self._conn.execute("PRAGMA table_info(todos)")}
                for name, kind in (("mt_task_id", "INTEGER"), ("mt_token", "TEXT"), ("mt_user", "TEXT"), ("mt_sent", "TEXT")):
                    if name not in cols:
                        self._conn.execute(f"ALTER TABLE todos ADD COLUMN {name} {kind}")
            # v3: todo_items; v4: reminders y meta (tablas nuevas, sin migrar datos); v5: horizon 'date';
            # v6: avisos urgentes; v7: color de etiquetas; v8: personas (tablas nuevas); v9: enlaces;
            # v10: avisos aplazados; v11: notas de las personas; v12: tareas enlazadas.
            self._conn.execute("PRAGMA user_version = 12")

    def _rows(self, sql: str, params=()) -> list[dict]:
        with self._lock:
            cur = self._conn.execute(sql, params)
            cols = [c[0] for c in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]

    # --- ToDos ---------------------------------------------------------------------------

    @staticmethod
    def _tag_filter(tags: list[str], match_all: bool, untagged: bool) -> tuple[list[str], list]:
        """Condiciones SQL (sobre la tabla t) para los que tienen alguna de esas etiquetas, o todas."""
        if untagged:
            return ["t.id NOT IN (SELECT todo_id FROM todo_tags)"], []
        if not tags:
            return [], []
        groups = [[g] for g in tags] if match_all else [tags]
        return [f"t.id IN (SELECT tt.todo_id FROM todo_tags tt JOIN tags g ON g.id = tt.tag_id "
                f"WHERE g.name IN ({','.join('?' * len(group))}))" for group in groups], list(tags)

    def done_total(self, untagged: bool = False, tags: list[str] | None = None, match_all: bool = False) -> int:
        """Cuántos ToDos hechos hay (sin los borrados): todos, los que no tienen etiquetas o los de unas etiquetas."""
        extra, params = self._tag_filter(tags or [], match_all, untagged)
        where = " AND ".join(["t.done_at IS NOT NULL", "t.deleted_at IS NULL", *extra])
        return self._rows(f"SELECT COUNT(*) AS n FROM todos t WHERE {where}", params)[0]["n"]

    def todos(self, include_done_since: str | None = None, ids: list[int] | None = None,
              done_before: str | None = None, limit: int | None = None, everything: bool = False,
              tags: list[str] | None = None, match_all: bool = False, untagged: bool = False) -> list[dict]:
        """Pendientes y, si se pide, los hechos desde una fecha (ISO). Con sus etiquetas.
        done_before: solo hechos, del más reciente al más antiguo, anteriores a esa fecha (paginación).
        everything: pendientes y hechos, todos (para el buscador).
        tags / untagged: solo los de alguna de esas etiquetas (match_all = de todas) o los que no tienen."""
        extra, params = self._tag_filter(tags or [], match_all, untagged)
        where = ["t.deleted_at IS NULL", *extra]
        order = "t.due_date IS NULL, t.due_date, t.id"
        if everything:
            pass
        elif done_before is not None:
            where.append("t.done_at IS NOT NULL")
            if done_before:
                where.append("t.done_at < ?")
                params.append(done_before)
            order = "t.done_at DESC, t.id DESC"
        elif ids is not None:
            where.append(f"t.id IN ({','.join('?' * len(ids))})" if ids else "0")
            params += ids
        elif include_done_since:
            where.append("(t.done_at IS NULL OR t.done_at >= ?)")
            params.append(include_done_since)
        else:
            where.append("t.done_at IS NULL")
        rows = self._rows(
            f"""SELECT t.id, t.title, t.note, t.horizon, t.due_date, t.created_at, t.updated_at, t.done_at,
                       t.mt_task_id, t.mt_token,
                       COALESCE(GROUP_CONCAT(g.name, char(31)), '') AS tags
                FROM todos t
                LEFT JOIN todo_tags tt ON tt.todo_id = t.id
                LEFT JOIN tags g ON g.id = tt.tag_id
                WHERE {' AND '.join(where)}
                GROUP BY t.id
                ORDER BY {order}""" + (f" LIMIT {int(limit)}" if limit else ""),
            params,
        )
        for r in rows:
            r["tags"] = sorted(filter(None, r["tags"].split(chr(31))), key=str.lower)
            r["items"], r["parent"] = [], None
        if rows:
            by_id = {r["id"]: r for r in rows}
            marks = ",".join("?" * len(rows))
            items = self._rows(
                f"""SELECT i.id, i.todo_id, l.id AS linked_id, COALESCE(l.title, i.title) AS title,
                           CASE WHEN l.id IS NULL THEN i.done_at ELSE l.done_at END AS done_at
                    FROM todo_items i LEFT JOIN todos l ON l.id = i.linked_id AND l.deleted_at IS NULL
                    WHERE i.todo_id IN ({marks}) ORDER BY i.position, i.id""", list(by_id))
            linked = [it["linked_id"] for it in items if it["linked_id"]]
            progress = {r["todo_id"]: {"done": r["done"], "total": r["total"]} for r in self._rows(
                "SELECT todo_id, COUNT(done_at) AS done, COUNT(*) AS total FROM todo_items "
                f"WHERE todo_id IN ({','.join('?' * len(linked))}) GROUP BY todo_id", linked)} if linked else {}
            for it in items:
                by_id[it["todo_id"]]["items"].append({
                    "id": it["id"], "title": it["title"], "done": it["done_at"] is not None,
                    "linked_id": it["linked_id"], "progress": progress.get(it["linked_id"])})
            for p in self._rows(f"""SELECT i.linked_id, t.id, t.title FROM todo_items i JOIN todos t ON t.id = i.todo_id
                                    WHERE t.deleted_at IS NULL AND i.linked_id IN ({marks})""", list(by_id)):
                by_id[p["linked_id"]]["parent"] = {"id": p["id"], "title": p["title"]}
        return rows

    def todo(self, todo_id: int) -> dict | None:
        found = self.todos(ids=[todo_id])
        return found[0] if found else None

    def save_todo(self, todo_id: int | None, fields: dict, tags: list[str] | None, source: str,
                  items: list[dict] | None = None) -> int:
        """Crea (todo_id None) o actualiza los campos dados. tags / items None = no tocarlos.
        items es la lista de control completa, en orden: sustituye a la anterior. Un elemento que ya estaba y
        viene sin la clave linked_id conserva su enlace (None = quitarlo).
        updated_at solo cambia si cambia algo de verdad, también en las etiquetas o en la lista de control."""
        now = _now()
        with self._lock, self._conn:
            before = self._content(todo_id) if todo_id is not None else None
            if todo_id is None:
                cur = self._conn.execute(
                    "INSERT INTO todos (title, note, horizon, due_date, source, created_at, updated_at) "
                    "VALUES (:title, :note, :horizon, :due_date, :source, :now, :now)",
                    {"note": "", **fields, "source": source, "now": now})
                todo_id = cur.lastrowid
            elif fields:
                sets = ", ".join(f"{k} = :{k}" for k in fields)
                self._conn.execute(f"UPDATE todos SET {sets} WHERE id = :id", {**fields, "id": todo_id})
            if tags is not None:
                self._conn.execute("DELETE FROM todo_tags WHERE todo_id = ?", (todo_id,))
                for name in tags:
                    self._conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (name,))
                    tag_id = self._conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()[0]
                    self._conn.execute("INSERT OR IGNORE INTO todo_tags VALUES (?, ?)", (todo_id, tag_id))
            if items is not None:
                old = {r[0]: r[1] for r in self._conn.execute(
                    "SELECT id, done_at FROM todo_items WHERE todo_id = ?", (todo_id,))}
                links = dict(self._conn.execute("SELECT id, linked_id FROM todo_items WHERE todo_id = ?", (todo_id,)))
                self._conn.execute("DELETE FROM todo_items WHERE todo_id = ?", (todo_id,))
                for pos, it in enumerate(items):
                    done_at = (old.get(it.get("id")) or now) if it.get("done") else None
                    self._conn.execute(
                        "INSERT INTO todo_items (id, todo_id, title, position, done_at, linked_id) VALUES (?, ?, ?, ?, ?, ?)",
                        (it.get("id") if it.get("id") in old else None, todo_id, it["title"], pos, done_at,
                         it["linked_id"] if "linked_id" in it else links.get(it.get("id"))))
            if before is not None and self._content(todo_id) != before:
                self._conn.execute("UPDATE todos SET updated_at = ? WHERE id = ?", (now, todo_id))
            return todo_id

    def _content(self, todo_id: int) -> tuple:
        """Lo que se puede editar de un ToDo, para saber si ha cambiado (con el cerrojo ya cogido).
        De un elemento enlazado solo cuenta el enlace: su título y si está hecho son del otro ToDo."""
        return (
            self._conn.execute("SELECT title, note, horizon, due_date FROM todos WHERE id = ?", (todo_id,)).fetchall(),
            self._conn.execute("SELECT tag_id FROM todo_tags WHERE todo_id = ? ORDER BY tag_id", (todo_id,)).fetchall(),
            self._conn.execute("SELECT linked_id, CASE WHEN linked_id IS NULL THEN title END, "
                               "linked_id IS NULL AND done_at IS NOT NULL "
                               "FROM todo_items WHERE todo_id = ? ORDER BY position, id", (todo_id,)).fetchall())

    def set_todo_done(self, todo_id: int, done: bool) -> None:
        with self._lock, self._conn:
            # Completarlo tiene su propia fecha y no cuenta como modificarlo; volver a abrirlo, sí.
            if done:
                self._conn.execute("UPDATE todos SET done_at = COALESCE(done_at, ?) WHERE id = ?", (_now(), todo_id))
            else:
                self._conn.execute("UPDATE todos SET done_at = NULL, updated_at = ? WHERE id = ? AND done_at IS NOT NULL",
                                   (_now(), todo_id))

    # --- Tareas de MeisterTask enlazadas ---

    def task_links(self) -> list[dict]:
        rows = self._rows("SELECT id, title, note, due_date, done_at, mt_task_id, mt_user, mt_sent FROM todos "
                          "WHERE mt_task_id IS NOT NULL AND deleted_at IS NULL ORDER BY id")
        return [{**r, "sent": json.loads(r["mt_sent"])} for r in rows]

    def link_task(self, todo_id: int, task_id: int, token: str | None, user_id: str, sent: dict) -> None:
        with self._lock, self._conn:
            self._conn.execute("UPDATE todos SET mt_task_id = ?, mt_token = ?, mt_user = ?, mt_sent = ? WHERE id = ?",
                               (task_id, token, user_id, json.dumps(sent), todo_id))

    def set_task_sent(self, todo_id: int, sent: dict) -> None:
        with self._lock, self._conn:
            self._conn.execute("UPDATE todos SET mt_sent = ? WHERE id = ?", (json.dumps(sent), todo_id))

    def unlink_task(self, todo_id: int) -> None:
        with self._lock, self._conn:
            self._conn.execute("UPDATE todos SET mt_task_id = NULL, mt_token = NULL, mt_user = NULL, mt_sent = NULL "
                               "WHERE id = ?", (todo_id,))

    def delete_todo(self, todo_id: int) -> None:
        with self._lock, self._conn:
            # Donde era un elemento de otra lista, queda como un elemento normal, tal y como estaba.
            self._conn.execute("UPDATE todo_items SET title = t.title, done_at = t.done_at, linked_id = NULL "
                               "FROM todos t WHERE t.id = todo_items.linked_id AND t.id = ?", (todo_id,))
            self._conn.execute("UPDATE todos SET deleted_at = ? WHERE id = ?", (_now(), todo_id))

    def tags(self) -> list[dict]:
        """Etiquetas en uso por algún ToDo pendiente o hecho, con cuántos pendientes y en total, y su color."""
        return self._rows(
            """SELECT g.name, g.color, SUM(t.done_at IS NULL) AS open, COUNT(*) AS total
               FROM tags g JOIN todo_tags tt ON tt.tag_id = g.id JOIN todos t ON t.id = tt.todo_id
               WHERE t.deleted_at IS NULL GROUP BY g.id ORDER BY g.name COLLATE NOCASE""")

    def tag_id(self, name: str) -> int | None:
        row = self._rows("SELECT id FROM tags WHERE name = ?", (name,))
        return row[0]["id"] if row else None

    def update_tag(self, name: str, new_name: str | None, color: str | None, set_color: bool) -> None:
        """Renombra (si new_name ya existe, fusiona en ella) y/o cambia el color."""
        with self._lock, self._conn:
            old_id = self._conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()[0]
            target_id = old_id
            if new_name is not None and new_name.lower() != name.lower():
                row = self._conn.execute("SELECT id FROM tags WHERE name = ?", (new_name,)).fetchone()
                if row:
                    target_id = row[0]
                    self._conn.execute("INSERT OR IGNORE INTO todo_tags (todo_id, tag_id) "
                                       "SELECT todo_id, ? FROM todo_tags WHERE tag_id = ?", (target_id, old_id))
                    self._conn.execute("DELETE FROM todo_tags WHERE tag_id = ?", (old_id,))
                    self._conn.execute("DELETE FROM tags WHERE id = ?", (old_id,))
                else:
                    self._conn.execute("UPDATE tags SET name = ? WHERE id = ?", (new_name, old_id))
            elif new_name is not None:
                self._conn.execute("UPDATE tags SET name = ? WHERE id = ?", (new_name, old_id))  # mayúsculas
            if set_color:
                self._conn.execute("UPDATE tags SET color = ? WHERE id = ?", (color, target_id))

    def delete_tag(self, name: str) -> None:
        """Quita la etiqueta de todos sus ToDos (los ToDos se quedan)."""
        with self._lock, self._conn:
            row = self._conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()
            if row:
                self._conn.execute("DELETE FROM todo_tags WHERE tag_id = ?", (row[0],))
                self._conn.execute("DELETE FROM tags WHERE id = ?", (row[0],))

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

    # --- Avisos ----------------------------------------------------------------------------

    _REMINDER_COLS = ("id, user_id, text, todo_id, first_at, repeat, next_at, last_sent_at, source, created_at, "
                      "urgent, nag_at, nag_count, snooze_at")

    def reminders(self, include_finished: bool = True) -> list[dict]:
        where = "deleted_at IS NULL" + ("" if include_finished else " AND (next_at IS NOT NULL OR snooze_at IS NOT NULL)")
        return self._rows(f"SELECT {self._REMINDER_COLS} FROM reminders WHERE {where} "
                          "ORDER BY COALESCE(snooze_at, next_at) IS NULL, COALESCE(snooze_at, next_at), last_sent_at DESC")

    def reminder(self, reminder_id: int) -> dict | None:
        rows = self._rows(f"SELECT {self._REMINDER_COLS} FROM reminders WHERE id = ? AND deleted_at IS NULL",
                          (reminder_id,))
        return rows[0] if rows else None

    def due_reminders(self, now_local: str) -> list[dict]:
        return self._rows(f"SELECT {self._REMINDER_COLS} FROM reminders WHERE deleted_at IS NULL "
                          "AND next_at IS NOT NULL AND next_at <= ? ORDER BY next_at", (now_local,))

    def nagging_reminders(self, now_local: str) -> list[dict]:
        return self._rows(f"SELECT {self._REMINDER_COLS} FROM reminders WHERE deleted_at IS NULL "
                          "AND nag_at IS NOT NULL AND nag_at <= ? ORDER BY nag_at", (now_local,))

    def snoozed_reminders(self, now_local: str) -> list[dict]:
        return self._rows(f"SELECT {self._REMINDER_COLS} FROM reminders WHERE deleted_at IS NULL "
                          "AND snooze_at IS NOT NULL AND snooze_at <= ? ORDER BY snooze_at", (now_local,))

    def set_nag(self, reminder_id: int, nag_at: str | None, nag_count: int) -> None:
        with self._lock, self._conn:
            self._conn.execute("UPDATE reminders SET nag_at = ?, nag_count = ? WHERE id = ?",
                               (nag_at, nag_count, reminder_id))

    def save_reminder(self, reminder_id: int | None, fields: dict) -> int:
        now = _now()
        with self._lock, self._conn:
            if reminder_id is None:
                cols = ["created_at", "updated_at", *fields]
                cur = self._conn.execute(
                    f"INSERT INTO reminders ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                    (now, now, *fields.values()))
                return cur.lastrowid
            if fields:
                sets = ", ".join(f"{k} = ?" for k in fields)
                self._conn.execute(f"UPDATE reminders SET {sets}, updated_at = ? WHERE id = ?",
                                   (*fields.values(), now, reminder_id))
            return reminder_id

    def mark_reminder_sent(self, reminder_id: int, next_at: str | None, sent: bool) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                # Un envío nuevo sustituye al que estuviera aplazado.
                "UPDATE reminders SET next_at = ?, last_sent_at = COALESCE(?, last_sent_at),"
                " snooze_at = CASE WHEN ? THEN NULL ELSE snooze_at END WHERE id = ?",
                (next_at, _now() if sent else None, sent, reminder_id))

    def delete_reminder(self, reminder_id: int) -> None:
        with self._lock, self._conn:
            self._conn.execute("UPDATE reminders SET deleted_at = ? WHERE id = ?", (_now(), reminder_id))

    # --- Cumpleaños y santos -----------------------------------------------------------------

    def people(self, person_id: int | None = None) -> list[dict]:
        """Personas con sus fechas e ideas de regalo."""
        where, params = ("AND id = ?", (person_id,)) if person_id is not None else ("", ())
        rows = self._rows("SELECT id, name, birth_year, margin, note FROM people WHERE deleted_at IS NULL "
                          f"{where} ORDER BY id", params)
        by_id = {r["id"]: r for r in rows}
        for r in rows:
            r["dates"], r["ideas"] = [], []
        for d in self._rows("SELECT id, person_id, kind, day, armed_at, greeted_on FROM person_dates ORDER BY kind"):
            if d["person_id"] in by_id:
                by_id[d["person_id"]]["dates"].append(d)
        for i in self._rows("SELECT id, person_id, title, done_at FROM person_ideas ORDER BY position, id"):
            if i["person_id"] in by_id:
                by_id[i["person_id"]]["ideas"].append(
                    {"id": i["id"], "title": i["title"], "done": i["done_at"] is not None})
        return rows

    def save_person(self, person_id: int | None, fields: dict, dates: dict[str, str | None],
                    ideas: list[dict] | None, now_local: str, rearm: bool, source_ref: str | None = None) -> int:
        """Crea o actualiza. dates: solo los tipos que cambian (None = quitar esa fecha). ideas None = no tocar.
        rearm: los avisos de todas sus fechas cuentan desde ahora."""
        now = _now()
        with self._lock, self._conn:
            if person_id is None:
                cols = ["created_at", "updated_at", *fields]
                person_id = self._conn.execute(
                    f"INSERT INTO people ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                    (now, now, *fields.values())).lastrowid
            elif fields:
                sets = ", ".join(f"{k} = ?" for k in fields)
                self._conn.execute(f"UPDATE people SET {sets}, updated_at = ? WHERE id = ?",
                                   (*fields.values(), now, person_id))
            if rearm:
                self._conn.execute("UPDATE person_dates SET armed_at = ? WHERE person_id = ?", (now_local, person_id))
            for kind, day in dates.items():
                if day is None:
                    self._conn.execute("DELETE FROM person_dates WHERE person_id = ? AND kind = ?", (person_id, kind))
                else:
                    self._conn.execute(
                        "INSERT INTO person_dates (person_id, kind, day, armed_at, source_ref) VALUES (?, ?, ?, ?, ?) "
                        "ON CONFLICT (person_id, kind) DO UPDATE SET day = excluded.day, armed_at = excluded.armed_at "
                        "WHERE day != excluded.day", (person_id, kind, day, now_local, source_ref))
            if ideas is not None:
                old = {r[0]: r[1] for r in self._conn.execute(
                    "SELECT id, done_at FROM person_ideas WHERE person_id = ?", (person_id,))}
                self._conn.execute("DELETE FROM person_ideas WHERE person_id = ?", (person_id,))
                for pos, it in enumerate(ideas):
                    done_at = (old.get(it.get("id")) or now) if it.get("done") else None
                    self._conn.execute(
                        "INSERT INTO person_ideas (id, person_id, title, position, done_at) VALUES (?, ?, ?, ?, ?)",
                        (it.get("id") if it.get("id") in old else None, person_id, it["title"], pos, done_at))
            return person_id

    def delete_person(self, person_id: int) -> None:
        with self._lock, self._conn:
            self._conn.execute("UPDATE people SET deleted_at = ? WHERE id = ?", (_now(), person_id))

    def set_greeted(self, date_ids: list[int], day: str) -> None:
        with self._lock, self._conn:
            self._conn.executemany("UPDATE person_dates SET greeted_on = ? WHERE id = ?", [(day, i) for i in date_ids])

    def date_refs(self) -> set[str]:
        """Orígenes ya importados (de personas sin borrar)."""
        return {r["source_ref"] for r in self._rows(
            "SELECT d.source_ref FROM person_dates d JOIN people p ON p.id = d.person_id "
            "WHERE p.deleted_at IS NULL AND d.source_ref IS NOT NULL")}

    def person_notices(self, since: str) -> set[tuple[int, str, str]]:
        """Avisos enviados de fechas que se celebran desde `since`."""
        return {(r["date_id"], r["occurrence"], r["stage"]) for r in self._rows(
            "SELECT date_id, occurrence, stage FROM person_notices WHERE occurrence >= ?", (since,))}

    def add_person_notices(self, notices: list[tuple[int, str, str]]) -> None:
        with self._lock, self._conn:
            self._conn.executemany("INSERT OR IGNORE INTO person_notices VALUES (?, ?, ?, ?)",
                                   [(*n, _now()) for n in notices])

    def get_meta(self, key: str) -> str | None:
        rows = self._rows("SELECT value FROM meta WHERE key = ?", (key,))
        return rows[0]["value"] if rows else None

    def set_meta(self, key: str, value: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("INSERT INTO meta (key, value) VALUES (?, ?) "
                               "ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, value))
