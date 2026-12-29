import json
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

# La configuración se lee al importar: fijarla antes de importar la app.
_tmp = Path(tempfile.mkdtemp())
os.environ.update({
    "INTERNAL_TOKEN": "test-token",
    "TASKS_USERS_FILE": str(_tmp / "users.json"),
    "TASKS_SETTINGS_FILE": str(_tmp / "settings.json"),
    "DAILY_SUMMARY_TIME": "",
    "MEISTERTASK_TOKEN": "fake",
    "TIMEZONE": "Europe/Madrid",
})

from fastapi.testclient import TestClient  # noqa: E402

from app import meistertask as mt  # noqa: E402
from app import permissions  # noqa: E402
from app.main import app  # noqa: E402

ADMIN, GUEST, NOBODY, UNKNOWN = "1", "2", "3", "999"

USERS = {"users": {
    ADMIN: {"name": "Adri", "role": "admin", "project_member_id": 77,
            "projects": {"100": "rw", "200": "ro"},
            "daily_summary": {"enabled": True, "project_ids": [100, 200], "include_health": False}},
    GUEST: {"name": "Invitado", "role": "user", "projects": {"100": "ro"},
            "allowed_sections": {"100": [11]}},
    NOBODY: {"name": "Nadie", "role": "user", "projects": {}},
}}


class FakeMeisterTask:
    """Imita las rutas de MeisterTask que usa el servicio."""

    def __init__(self):
        today = datetime.now(ZoneInfo("Europe/Madrid")).date().isoformat()
        self.projects = [{"id": 100, "name": "Casa"}, {"id": 200, "name": "Trabajo"}]
        self.sections = {11: 100, 12: 100, 21: 200}
        self.tasks = {
            1001: {"id": 1001, "name": "Comprar pan", "project_id": 100, "section_id": 11, "due": today},
            1002: {"id": 1002, "name": "Privada", "project_id": 100, "section_id": 12, "due": f"{today}T08:00:00Z"},
            2001: {"id": 2001, "name": "Informe", "project_id": 200, "section_id": 21, "due": ""},
        }
        self.items = {5001: 1001}
        self.done_tasks: dict[int, dict] = {}  # completadas (status=completed)
        self.calls: list[tuple[str, str]] = []

    def __call__(self, method, path, *, params=None, json=None, ok=(200,), missing_ok=False):
        self.calls.append((method, path))
        if method == "GET" and path == "/projects":
            return self.projects
        if method == "GET" and path == "/tasks":
            pool = self.done_tasks if (params or {}).get("status") == "completed" else self.tasks
            return list(pool.values()) if (params or {}).get("page", 1) == 1 else []
        if m := re.fullmatch(r"/sections/(\d+)", path):
            return {"id": int(m[1]), "project_id": self.sections[int(m[1])]}
        if m := re.fullmatch(r"/projects/(\d+)/sections", path):
            return [{"id": s, "name": f"S{s}", "project_id": p} for s, p in self.sections.items() if p == int(m[1])]
        if m := re.fullmatch(r"/tasks/(\d+)", path):
            task = self.tasks.get(int(m[1])) or self.done_tasks.get(int(m[1]))
            if task is None and missing_ok:
                return None
            if method == "PUT":
                task.update(json)
            return task
        if m := re.fullmatch(r"/sections/(\d+)/tasks", path):
            new = {"id": 3001, "name": json["name"], "project_id": self.sections[int(m[1])], "section_id": int(m[1])}
            self.created = json
            self.tasks[3001] = new
            return new
        if m := re.fullmatch(r"/tasks/(\d+)/checklist_items", path):
            return [{"id": i, "name": "leche", "status": 1} for i, t in self.items.items() if t == int(m[1])]
        if m := re.fullmatch(r"/checklist_items/(\d+)", path):
            return {"id": int(m[1]), "name": json.get("name", "leche"), "status": json.get("status", 1)}
        raise AssertionError(f"Ruta no simulada: {method} {path}")


@pytest.fixture
def fake_mt(monkeypatch):
    Path(os.environ["TASKS_USERS_FILE"]).write_text(json.dumps(USERS))
    permissions.users._mtime = None
    permissions.clear_caches()
    fake = FakeMeisterTask()
    monkeypatch.setattr(mt, "_request", fake)
    return fake


@pytest.fixture
def client(fake_mt):
    return TestClient(app, raise_server_exceptions=False)


def headers(user_id: str) -> dict:
    return {"X-Internal-Token": "test-token", "X-User-Id": user_id}
