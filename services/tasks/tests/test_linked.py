"""Tareas enlazadas con un ToDo (API interna que usa todos-svc)."""

from conftest import ADMIN, GUEST, NOBODY, headers

from app import daily


def test_destinations_are_only_the_writable_ones(client):
    get = lambda user: client.get("/api/destinations", headers=headers(user)).json()["projects"]  # noqa: E731
    assert get(ADMIN) == [{"id": 100, "name": "Casa", "sections": [{"id": 11, "name": "S11"}, {"id": 12, "name": "S12"}]}]
    assert get(GUEST) == [] and get(NOBODY) == []


def test_create_and_update(client, fake_mt):
    post = lambda path, body, user=ADMIN: client.post(f"/api/{path}", json=body, headers=headers(user))  # noqa: E731
    body = {"section_id": 11, "name": "Caldera", "notes": "Ojo", "due": "2027-01-10", "checklist": ["Llamar, y pagar"]}
    assert post("linked-tasks", body).json() == {"id": 3001, "token": None}
    # Asignada al usuario (si no, no sale en su calendario) y la lista entera, aunque lleve comas.
    assert fake_mt.created == {"name": "Caldera", "notes": "Ojo", "due": "2027-01-10", "assigned_to_id": 77,
                               "checklists": [{"name": "Checklist", "items": ["Llamar, y pagar"]}]}
    assert post("linked-tasks/update", {"task_id": 3001, "due": None, "done": True}).status_code == 200
    task = fake_mt.tasks[3001]
    assert task["due"] is None and task["status"] == 2 and task["name"] == "Caldera"    # solo lo enviado
    post("linked-tasks/update", {"task_id": 3001, "done": False})
    assert task["status"] == 1

    # Con hora: llega en hora local y MeisterTask la quiere en UTC (invierno +1, verano +2).
    post("linked-tasks/update", {"task_id": 3001, "due": "2027-01-10T09:30"})
    assert task["due"] == "2027-01-10T08:30:00Z"
    post("linked-tasks", {**body, "due": "2027-07-10T09:30"})
    assert fake_mt.created["due"] == "2027-07-10T07:30:00Z"
    assert post("linked-tasks", {**body, "due": "2027-02-31"}).status_code == 422

    assert post("linked-tasks", {**body, "section_id": 21}).status_code == 403          # proyecto de solo lectura
    assert post("linked-tasks", body, GUEST).status_code == 403
    assert post("linked-tasks/update", {"task_id": 1001, "done": True}, GUEST).status_code == 403


def test_states(client, fake_mt):
    fake_mt.done_tasks = {n: {"id": n, "name": "x", "project_id": 100, "section_id": 11, "status": s}
                          for n, s in ((9001, 2), (9002, 8), (9003, 18))}
    r = client.get("/api/linked-tasks?ids=1001&ids=9001&ids=9002&ids=9003&ids=9999", headers=headers(ADMIN)).json()
    assert r["states"] == {"1001": "open", "9001": "completed", "9002": "gone", "9003": "completed", "9999": "gone"}


def test_summary_does_not_repeat_linked_tasks(client, monkeypatch):
    digest = {"text": "✅ ToDos\n📌 Hoy\n  • Pan", "today": [{"id": 5, "mt_task_id": 1001}]}
    monkeypatch.setattr(daily, "todos_block", lambda *a: digest)
    text = client.get("/api/daily-summary", headers=headers(ADMIN)).json()["text"]
    assert "Comprar pan" not in text and "Privada" in text
