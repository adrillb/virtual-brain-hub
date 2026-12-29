"""ToDos enlazados con tareas de MeisterTask, con tasks-svc simulado."""

from datetime import timedelta

import pytest

from app import logic as lg
from app import meister
from app.db import Store
from svc_common import ServiceError
from test_todos import client, h, post
from test_todos import clean_db  # noqa: F401


@pytest.fixture
def tasks(monkeypatch):
    """Lo que se pide a tasks-svc, y lo que responde."""
    class Fake:
        calls, states, down = [], {}, False

        def take(self):
            calls, self.calls = self.calls, []
            return calls

        def __call__(self, method, path, user_id, **kwargs):
            self.calls.append((path, kwargs.get("json") or kwargs.get("params")))
            if self.down:
                raise ServiceError("meister_unreachable", "Meister no responde.", 502)
            if path == "destinations":
                return {"projects": [{"id": 1, "name": "Casa", "sections": [{"id": 11, "name": "Pendiente"}]}]}
            if path == "linked-tasks" and method == "POST":
                return {"id": 700, "token": "abc"}
            return {"states": self.states}
    fake = Fake()
    monkeypatch.setattr(meister, "_call", fake)
    monkeypatch.setattr(meister, "_next_check", 0.0)
    monkeypatch.setattr(meister, "_retry_at", {})
    return fake


def new(**extra):
    return post("todos", {"title": "Caldera", "horizon": "today", **extra}).json()["todo"]


def link(todo, section=11, **extra):
    return post("todos/meister", {"id": todo["id"], "section_id": section, **extra})


def test_create(tasks):
    get = lambda: client.get("/api/meister", headers=h()).json()  # noqa: E731
    assert get()["last_section_id"] is None
    t = new(note="Ojo", items=[{"title": "Llamar", "done": True}, {"title": "Pagar, si toca"}])
    tasks.take()
    linked = link(t).json()["todo"]
    assert linked["mt_task_id"] == 700 and linked["mt_token"] == "abc" and linked["updated_at"] == t["updated_at"]
    assert tasks.take() == [("linked-tasks", {"section_id": 11, "name": "Caldera", "notes": "Ojo", "due": t["due_date"],
                                              "checklist": ["Pagar, si toca"]})]
    assert get()["last_section_id"] == 11
    assert link(t).status_code == 409                                   # un segundo toque no crea otra
    done = new()
    post("todos/done", {"id": done["id"]})
    assert link(done).status_code == 422
    assert client.post("/api/todos/meister", json={"id": t["id"], "section_id": 11}, headers=h("2")).status_code == 403


def test_failed_creation_leaves_the_todo_as_it_was(tasks):
    t = new()
    tasks.down = True
    assert link(t).status_code == 502
    assert lg.get_todo(t["id"])["mt_task_id"] is None


def test_changes_go_to_the_task(tasks):
    t = new()
    link(t)
    meister.tick()
    tasks.take()
    assert meister.tick()["sent"] == 0 and tasks.take() == []           # sin cambios no se pide nada
    post("todos", {"id": t["id"], "horizon": "long_term", "tags": ["casa"]})
    assert meister.tick()["sent"] == 1
    assert tasks.take() == [("linked-tasks/update", {"task_id": 700, "due": None})]
    post("todos/done", {"id": t["id"]})
    meister.tick()
    assert tasks.take() == [("linked-tasks/update", {"task_id": 700, "done": True})]
    post("todos/done", {"id": t["id"], "done": False})
    meister.tick()
    assert tasks.take() == [("linked-tasks/update", {"task_id": 700, "done": False})]
    post("todos/delete", {"id": t["id"]})                               # borrar el ToDo no toca la tarea
    meister.tick()
    assert tasks.take() == []


def test_date_and_time(tasks):
    day, other = (lg.today() + timedelta(days=5)).isoformat(), (lg.today() + timedelta(days=9)).isoformat()
    sent = lambda: [c[1]["due"] for c in tasks.take() if "due" in c[1]]  # noqa: E731
    dated = {"horizon": "date", "due_date": day}
    a = new(**dated, remind_time="09:30")
    link(a)
    assert sent() == [f"{day}T09:30"]                                   # la hora sale de su aviso
    meister.tick()
    assert sent() == []
    post("todos", {"id": a["id"], "remind_time": "11:00"})
    meister.tick()
    assert sent() == [f"{day}T11:00"]
    post("todos", {"id": a["id"], "remind_off": True})                  # sin aviso (o ya enviado) la hora se queda
    meister.tick()
    assert sent() == []
    post("todos", {"id": a["id"], "horizon": "date", "due_date": other})
    meister.tick()
    assert sent() == [f"{other}T11:00"]

    b = new(horizon="long_term")                                        # sin fecha: la elegida, y el ToDo no cambia
    link(b, due=f"{day}T17:00")
    meister.tick()
    assert sent() == [f"{day}T17:00"] and lg.get_todo(b["id"])["due_date"] is None
    post("todos", {"id": b["id"], "horizon": "date", "due_date": other})
    meister.tick()
    assert sent() == [f"{other}T17:00"]

    c = new(**dated, remind_time="09:30")                               # quitarle la hora o la fecha también vale
    link(c, due=day)
    d = new(**dated)
    link(d, due=None)
    meister.tick()
    assert sent() == [day, None]
    assert link(new(), due="mañana").status_code == 422


def test_retries_without_insisting(tasks, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(meister.time, "monotonic", lambda: now[0])
    t = new()
    link(t)
    meister.tick()
    post("todos", {"id": t["id"], "title": "Otra"})
    tasks.take()
    tasks.down = True
    meister.tick()
    meister.tick()
    assert len(tasks.take()) == 1                                       # espera antes de repetir
    tasks.down = False
    now[0] += meister.RETRY_S + 1
    assert meister.tick()["sent"] == 1 and lg.store.task_links()[0]["sent"]["name"] == "Otra"


def test_completed_or_gone_in_meister(tasks, monkeypatch):
    a = new()
    link(a)
    tasks.states = {"700": "completed"}
    assert meister.tick()["completed"] == 1 and lg.get_todo(a["id"])["done_at"]
    tasks.take()
    meister.tick()
    assert tasks.take() == []                                           # ni se reenvía ni se vuelve a mirar
    post("todos/done", {"id": a["id"], "done": False})
    monkeypatch.setattr(meister, "_next_check", 0.0)
    tasks.states = {"700": "gone"}
    meister.tick()
    monkeypatch.setattr(meister, "_next_check", 0.0)
    assert meister.tick()["unlinked"] == 1
    left = lg.get_todo(a["id"])
    assert left["mt_task_id"] is None and left["done_at"] is None       # el ToDo se queda


def test_unlink_and_digest(tasks):
    t = new()
    link(t)
    assert client.get("/api/digest", headers=h()).json()["today"][0]["mt_task_id"] == 700
    assert post("todos/meister/unlink", {"id": t["id"]}).json()["todo"]["mt_task_id"] is None
    assert lg.store.task_links() == []


def test_migration_v11_to_v12(tmp_path):
    path = tmp_path / "t.db"
    s = Store(path)
    tid = s.save_todo(None, {"title": "a", "horizon": "long_term", "due_date": None}, ["x"], "web")
    for name in ("mt_task_id", "mt_token", "mt_user", "mt_sent"):
        s._conn.execute(f"ALTER TABLE todos DROP COLUMN {name}")
    for version in (4, 11):         # la 4 vuelve a crear la tabla entera
        s._conn.execute(f"PRAGMA user_version = {version}")
        s._conn.commit()
        s._conn.close()
        s = Store(path)
        t = s.todo(tid)
        assert t["title"] == "a" and t["tags"] == ["x"] and t["mt_task_id"] is None
        assert s._conn.execute("PRAGMA user_version").fetchone()[0] == 12
