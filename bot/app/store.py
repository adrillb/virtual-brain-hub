"""Registro de interacciones en SQLite (base de futuras métricas: uso, tools, coste)."""

import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS interactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    user_id TEXT NOT NULL,
    kind TEXT NOT NULL,              -- text | voice
    text TEXT NOT NULL,
    reply TEXT,
    tool_calls TEXT,                 -- JSON
    prompt_tokens INTEGER DEFAULT 0,
    completion_tokens INTEGER DEFAULT 0,
    error TEXT
);
CREATE INDEX IF NOT EXISTS idx_interactions_ts ON interactions (ts);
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

    def recent(self, limit: int = 50) -> list[dict]:
        with self._lock:
            cur = self._conn.execute(
                "SELECT ts, user_id, kind, text, reply, tool_calls, prompt_tokens, completion_tokens, error"
                " FROM interactions ORDER BY id DESC LIMIT ?", (limit,))
            cols = [c[0] for c in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]
