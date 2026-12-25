"""Registro de interacciones en SQLite (base de futuras métricas: uso, tools, coste)."""

import json
import secrets
import sqlite3
import threading
from collections import Counter
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS interactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    user_id TEXT NOT NULL,
    kind TEXT NOT NULL,              -- text | voice | button
    text TEXT NOT NULL,
    reply TEXT,
    tool_calls TEXT,                 -- JSON
    prompt_tokens INTEGER DEFAULT 0,
    completion_tokens INTEGER DEFAULT 0,
    error TEXT
);
CREATE INDEX IF NOT EXISTS idx_interactions_ts ON interactions (ts);
-- Botones de los avisos (p. ej. "✅ Hecho"): Telegram solo guarda 64 bytes por botón, así que la
-- acción (tool y argumentos) se guarda aquí y el botón lleva solo el token.
CREATE TABLE IF NOT EXISTS actions (
    token TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    tool TEXT NOT NULL,              -- servicio__tool
    args TEXT NOT NULL,              -- JSON
    label TEXT NOT NULL,
    done_text TEXT,
    created_at TEXT NOT NULL,
    used_at TEXT
);
-- Mensajes enviados de un mismo aviso (el urgente y sus repeticiones), para borrar los que sobran al
-- completarlo. batch: los trozos de un mismo envío. Telegram no deja borrar pasadas 48 h: se olvidan.
CREATE TABLE IF NOT EXISTS sent_messages (
    user_id TEXT NOT NULL,
    message_id INTEGER NOT NULL,
    grp TEXT NOT NULL,
    batch INTEGER NOT NULL,
    sent_at TEXT NOT NULL,
    PRIMARY KEY (user_id, message_id)
);
"""


class InteractionStore:
    def __init__(self, path: Path):
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.executescript(_SCHEMA)
        self._lock = threading.Lock()

    def log(self, *, user_id: str, kind: str, text: str, reply: str | None = None,
            tool_calls: list | None = None, prompt_tokens: int = 0, completion_tokens: int = 0,
            error: str | None = None) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO interactions (ts, user_id, kind, text, reply, tool_calls, prompt_tokens,"
                " completion_tokens, error) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (datetime.now(UTC).isoformat(timespec="seconds"), user_id, kind, text, reply,
                 json.dumps(tool_calls or [], ensure_ascii=False), prompt_tokens, completion_tokens, error),
            )

    def save_action(self, *, user_id: str, tool: str, args: dict, label: str, done_text: str | None) -> str:
        token = secrets.token_urlsafe(12)
        with self._lock, self._conn:
            # Los botones viejos (más de 90 días) se olvidan.
            old = (datetime.now(UTC) - timedelta(days=90)).isoformat(timespec="seconds")
            self._conn.execute("DELETE FROM actions WHERE created_at < ?", (old,))
            self._conn.execute(
                "INSERT INTO actions (token, user_id, tool, args, label, done_text, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (token, user_id, tool, json.dumps(args, ensure_ascii=False), label, done_text,
                 datetime.now(UTC).isoformat(timespec="seconds")))
        return token

    def get_action(self, token: str) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT token, user_id, tool, args, label, done_text, used_at FROM actions WHERE token = ?",
                (token,)).fetchone()
        if not row:
            return None
        keys = ("token", "user_id", "tool", "args", "label", "done_text", "used_at")
        action = dict(zip(keys, row))
        action["args"] = json.loads(action["args"])
        return action

    def set_action_args(self, token: str, args: dict) -> None:
        with self._lock, self._conn:
            self._conn.execute("UPDATE actions SET args = ? WHERE token = ?", (json.dumps(args, ensure_ascii=False), token))

    def mark_action_used(self, token: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("UPDATE actions SET used_at = ? WHERE token = ?",
                               (datetime.now(UTC).isoformat(timespec="seconds"), token))

    def save_sent(self, user_id: str, group: str, message_ids: list[int], sent_at: str | None = None) -> None:
        now = datetime.now(UTC)
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM sent_messages WHERE sent_at < ?",
                               ((now - timedelta(hours=48)).isoformat(timespec="seconds"),))
            self._conn.executemany(
                "INSERT OR REPLACE INTO sent_messages (user_id, message_id, grp, batch, sent_at) VALUES (?, ?, ?, ?, ?)",
                [(user_id, m, group, message_ids[0], sent_at or now.isoformat(timespec="seconds")) for m in message_ids])

    def group_of(self, user_id: str, message_id: int) -> str | None:
        with self._lock:
            row = self._conn.execute("SELECT grp FROM sent_messages WHERE user_id = ? AND message_id = ?",
                                     (user_id, message_id)).fetchone()
        return row[0] if row else None

    def take_sent(self, user_id: str, group: str) -> list[tuple[int, int, str]]:
        """(message_id, batch, sent_at) de los mensajes del aviso, del más antiguo al último, y los olvida."""
        with self._lock, self._conn:
            rows = self._conn.execute("SELECT message_id, batch, sent_at FROM sent_messages WHERE user_id = ? AND grp = ?"
                                      " ORDER BY message_id", (user_id, group)).fetchall()
            self._conn.execute("DELETE FROM sent_messages WHERE user_id = ? AND grp = ?", (user_id, group))
        return rows

    def recent(self, limit: int = 50) -> list[dict]:
        with self._lock:
            cur = self._conn.execute(
                "SELECT ts, user_id, kind, text, reply, tool_calls, prompt_tokens, completion_tokens, error"
                " FROM interactions ORDER BY id DESC LIMIT ?", (limit,))
            cols = [c[0] for c in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]

    def activity(self, *, days: int, tz_name: str, price_in: float, price_out: float,
                 names: dict[str, str] | None = None) -> dict:
        """Métricas por día local de los últimos `days` días, más totales, tools y errores recientes."""
        tz = ZoneInfo(tz_name)
        today = datetime.now(tz).date()
        first = today - timedelta(days=days - 1)
        since = datetime.combine(first, datetime.min.time(), tz).astimezone(UTC).isoformat(timespec="seconds")
        with self._lock:
            rows = self._conn.execute(
                "SELECT ts, user_id, kind, text, tool_calls, prompt_tokens, completion_tokens, error"
                " FROM interactions WHERE ts >= ? ORDER BY id", (since,)).fetchall()

        cost = lambda p, c: (p * price_in + c * price_out) / 1_000_000  # noqa: E731
        per_day = {(first + timedelta(days=i)).isoformat(): {
            "date": (first + timedelta(days=i)).isoformat(), "messages": 0, "voice": 0, "errors": 0,
            "prompt_tokens": 0, "completion_tokens": 0, "cost_eur": 0.0} for i in range(days)}
        tools: Counter = Counter()
        users: Counter = Counter()
        errors = []
        for ts, user_id, kind, text, tool_calls, p_tok, c_tok, error in rows:
            day = datetime.fromisoformat(ts).astimezone(tz).date().isoformat()
            row = per_day.get(day)
            if row is None:
                continue
            row["messages"] += 1
            row["voice"] += kind == "voice"
            row["errors"] += bool(error)
            row["prompt_tokens"] += p_tok or 0
            row["completion_tokens"] += c_tok or 0
            users[user_id] += 1
            for call in json.loads(tool_calls or "[]"):
                tools[call.get("name", "?")] += 1
            if error:
                errors.append({"ts": ts, "user": (names or {}).get(user_id, user_id),
                               "text": text[:200], "error": error[:300]})
        for row in per_day.values():
            row["cost_eur"] = round(cost(row["prompt_tokens"], row["completion_tokens"]), 4)

        series = list(per_day.values())
        p_total = sum(r["prompt_tokens"] for r in series)
        c_total = sum(r["completion_tokens"] for r in series)
        return {
            "from": first.isoformat(),
            "to": today.isoformat(),
            "days": series,
            "totals": {
                "messages": sum(r["messages"] for r in series),
                "voice": sum(r["voice"] for r in series),
                "errors": sum(r["errors"] for r in series),
                "prompt_tokens": p_total,
                "completion_tokens": c_total,
                "cost_eur": round(cost(p_total, c_total), 4),
            },
            "by_user": [{"user": (names or {}).get(u, u), "messages": n} for u, n in users.most_common()],
            "top_tools": [{"name": n, "count": c} for n, c in tools.most_common(10)],
            "recent_errors": errors[-10:][::-1],
            "price_eur_per_1m": {"input": price_in, "output": price_out},
        }
