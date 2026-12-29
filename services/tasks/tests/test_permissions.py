from conftest import ADMIN, GUEST, NOBODY, UNKNOWN, headers


def call(client, user, tool, **args):
    return client.post(f"/tools/{tool}", json=args, headers=headers(user))


def tool_names(client, user):
    return {t["name"] for t in client.get("/tools", headers=headers(user)).json()["tools"]}


def test_tool_visibility(client):
    assert len(tool_names(client, ADMIN)) == 27
    guest = tool_names(client, GUEST)
    assert "get_task" in guest and "create_task" not in guest
    assert tool_names(client, UNKNOWN) == set()


def test_unknown_user_is_rejected(client):
    r = call(client, UNKNOWN, "get_projects")
    assert r.status_code == 403 and r.json()["error"]["code"] == "unknown_user"


def test_lists_are_filtered(client):
    assert [p["id"] for p in call(client, GUEST, "get_projects").json()["result"]] == [100]
    assert [t["id"] for t in call(client, GUEST, "get_all_tasks").json()["result"]] == [1001]
    assert {t["id"] for t in call(client, ADMIN, "get_all_tasks").json()["result"]} == {1001, 1002, 2001}
    secs = call(client, GUEST, "get_project_sections", project_id=100).json()["result"]
    assert [s["id"] for s in secs] == [11]


def test_user_without_projects_sees_nothing(client):
    # En virtual-brain un usuario sin proyectos recibía las listas sin filtrar.
    assert call(client, NOBODY, "get_projects").json()["result"] == []
    assert call(client, NOBODY, "get_all_tasks").json()["result"] == []


def test_section_restriction_on_single_task(client):
    assert call(client, GUEST, "get_task", task_id=1001).status_code == 200
    assert call(client, GUEST, "get_task", task_id=1002).status_code == 403


def test_write_requires_rw(client):
    assert call(client, GUEST, "complete_task", task_id=1001).status_code == 403
    assert call(client, ADMIN, "complete_task", task_id=2001).status_code == 403
    assert call(client, ADMIN, "complete_task", task_id=1001).json()["result"]["result"] == "completed"
    assert call(client, ADMIN, "create_task", section_id=21, name="x").status_code == 403
    assert call(client, ADMIN, "create_task", section_id=11, name="x").status_code == 200


def test_move_checks_source_and_destination(client, fake_mt):
    assert call(client, ADMIN, "move_task", task_id=1001, section_id=21).status_code == 403
    assert call(client, ADMIN, "move_task", task_id=2001, section_id=11).status_code == 403
    assert call(client, ADMIN, "move_task", task_id=1001, section_id=12).status_code == 200
    # Tras mover, la ubicación cacheada se olvida y se vuelve a consultar.
    assert call(client, ADMIN, "update_task", task_id=1001, section_id=21).status_code == 403
    assert fake_mt.tasks[1001]["section_id"] == 12


def test_checklist_item_needs_prior_lookup(client):
    r = call(client, ADMIN, "update_checklist_item", checklist_item_id=5001, checked="true")
    assert r.status_code == 409
    call(client, ADMIN, "get_task_checklist_items", task_id=1001)
    r = call(client, ADMIN, "update_checklist_item", checklist_item_id=5001, checked="true")
    assert r.status_code == 200 and r.json()["result"]["checked"] is True


def test_prompt_context(client):
    text = client.get("/prompt-context", headers=headers(GUEST)).json()["text"]
    assert "Casa (ID: 100) -> solo lectura (solo secciones: 11)" in text
    assert "no tiene permisos de escritura" in text
    assert "Adri -> person_id: 77" in text
    assert client.get("/prompt-context", headers=headers(UNKNOWN)).json()["text"] == ""


def test_daily_summary_preview(client):
    r = client.get("/api/daily-summary", headers=headers(ADMIN))
    body = r.json()
    # 1002 tiene hora y va primero; 2001 no vence hoy.
    assert [t["id"] for t in body["tasks"]] == [1002, 1001]
    assert "📁 Casa" in body["text"] and "📁 Trabajo" not in body["text"]
    # 08:00Z en Madrid: 09:00 en invierno, 10:00 en verano.
    assert "⏰ 09:00" in body["text"] or "⏰ 10:00" in body["text"]


def test_meistertask_error_is_reported(client, fake_mt, monkeypatch):
    from app import meistertask as mt
    from svc_common import ServiceError

    def boom(*a, **k):
        raise ServiceError("meistertask_error", "MeisterTask respondió 500: x", 502)

    monkeypatch.setattr(mt, "_request", boom)
    r = call(client, ADMIN, "get_projects")
    assert r.status_code == 502 and r.json()["error"]["code"] == "meistertask_error"


def test_tasks_due_by_local_date(client, fake_mt):
    from datetime import date, timedelta

    today = date.fromisoformat(fake_mt.tasks[1001]["due"])
    tomorrow = today + timedelta(days=1)
    # 23:30 UTC de hoy ya es mañana en Madrid (UTC+1/+2).
    fake_mt.tasks[1003] = {"id": 1003, "name": "Noche", "project_id": 100, "section_id": 11,
                           "due": f"{today.isoformat()}T23:30:00Z"}
    fake_mt.tasks[1004] = {"id": 1004, "name": "Sin fecha", "project_id": 100, "section_id": 11, "due": None}

    hoy = call(client, ADMIN, "get_tasks_due").json()["result"]
    assert [t["id"] for t in hoy] == [1002, 1001]            # con hora primero
    assert hoy[0]["due_local_time"] in {"09:00", "10:00"} and hoy[1]["due_local_time"] is None

    manana = call(client, ADMIN, "get_tasks_due", date_from=tomorrow.isoformat()).json()["result"]
    assert [t["id"] for t in manana] == [1003]

    rango = call(client, ADMIN, "get_tasks_due", date_from=today.isoformat(),
                 date_to=tomorrow.isoformat()).json()["result"]
    assert [t["id"] for t in rango] == [1002, 1001, 1003]


def test_tasks_due_respects_sections_and_validates(client):
    assert [t["id"] for t in call(client, GUEST, "get_tasks_due").json()["result"]] == [1001]
    assert call(client, ADMIN, "get_tasks_due", date_from="mañana").status_code == 422
    assert call(client, ADMIN, "get_tasks_due", date_from="2026-12-20", date_to="2026-12-19").status_code == 422


def test_dashboard_respects_permissions(client, fake_mt):
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    fake = fake_mt
    today = datetime.now(ZoneInfo("Europe/Madrid")).date()
    yesterday = (today - timedelta(days=1)).isoformat()
    in_three = (today + timedelta(days=3)).isoformat()
    fake.tasks[1003] = {"id": 1003, "name": "Atrasada", "project_id": 100, "section_id": 11, "due": yesterday}
    fake.tasks[1004] = {"id": 1004, "name": "Pronto", "project_id": 100, "section_id": 11, "due": in_three}

    def dash(user):
        r = client.get("/api/dashboard", headers=headers(user))
        assert r.status_code == 200
        return r.json()

    admin = dash(ADMIN)
    assert admin["totals"] == {"open": 5, "overdue": 1, "today": 2, "upcoming": 1}
    assert [t["name"] for t in admin["overdue"]] == ["Atrasada"]
    casa = next(p for p in admin["by_project"] if p["project_id"] == 100)
    assert casa["project_name"] == "Casa" and casa["open"] == 4
    # El invitado solo ve la sección 11 del proyecto 100: no ve "Privada" ni "Trabajo".
    guest = dash(GUEST)
    assert guest["totals"]["open"] == 3
    assert {t["name"] for t in guest["due_today"]} == {"Comprar pan"}
    assert [p["project_id"] for p in guest["by_project"]] == [100]
    assert dash(NOBODY)["totals"]["open"] == 0


def test_daily_summary_includes_todos(client, monkeypatch):
    from app import config, daily

    class Resp:
        def __init__(self, status, body):
            self.status_code, self._body = status, body

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(self.status_code)

        def json(self):
            return self._body

    seen = {}

    def fake_get(url, headers, timeout):
        seen.update(url=url, user=headers["X-User-Id"])
        return Resp(200, {"text": "✅ ToDos\n📌 Hoy\n  • Comprar pilas"})

    monkeypatch.setattr(config, "TODOS_URL", "http://todos")
    monkeypatch.setattr(daily.requests, "get", fake_get)
    body = client.get("/api/daily-summary", headers=headers(ADMIN)).json()
    assert body["text"].endswith("✅ ToDos\n📌 Hoy\n  • Comprar pilas") and "📁 Casa" in body["text"]
    assert seen == {"url": "http://todos/api/digest?overdue=true&today=true&tomorrow=true", "user": ADMIN}

    # Si todos-svc falla o no da acceso, el resumen sale igual, sin ToDos.
    monkeypatch.setattr(daily.requests, "get", lambda *a, **k: Resp(500, {}))
    assert "ToDos" not in client.get("/api/daily-summary", headers=headers(ADMIN)).json()["text"]
    monkeypatch.setattr(daily.requests, "get", lambda *a, **k: Resp(403, {}))
    assert "ToDos" not in client.get("/api/daily-summary", headers=headers(ADMIN)).json()["text"]


def test_summary_settings_and_blocks(client, monkeypatch):
    from app import config, daily

    class Resp:
        status_code = 200

        def __init__(self, text):
            self._text = text

        def raise_for_status(self):
            pass

        def json(self):
            return {"text": self._text}

    urls = []

    def fake_get(url, headers, timeout):
        urls.append(url)
        return Resp("💶 Finanzas · diciembre" if "finances" in url else "✅ ToDos")

    monkeypatch.setattr(config, "TODOS_URL", "http://todos")
    monkeypatch.setattr(config, "FINANCES_URL", "http://finances")
    monkeypatch.setattr(daily.requests, "get", fake_get)
    s = client.get("/api/settings", headers=headers(ADMIN)).json()
    assert s["settings"]["blocks"] == {"todos_today": True, "todos_tomorrow": True, "todos_overdue": True,
                                       "meistertask": True, "finances": True}
    text = client.get("/api/daily-summary", headers=headers(ADMIN)).json()["text"]
    assert "📁 Casa" in text and text.endswith("✅ ToDos\n\n💶 Finanzas · diciembre")

    # Sin MeisterTask ni ToDos de hoy: solo atrasados y finanzas, sin "No hay tareas".
    r = client.post("/api/settings", headers=headers(ADMIN),
                    json={"time": "07:15", "blocks": {"meistertask": False, "todos_today": False}})
    assert r.status_code == 200 and r.json()["settings"]["time"] == "07:15"
    urls.clear()
    text = client.get("/api/daily-summary", headers=headers(ADMIN)).json()["text"]
    assert "Casa" not in text and "No hay tareas" not in text and "💶 Finanzas" in text
    assert urls[0] == "http://todos/api/digest?overdue=true&today=false&tomorrow=true"
    for bad in ({"time": "25:00"}, {"blocks": {"otro": True}}, {"color": "x"}):
        assert client.post("/api/settings", headers=headers(ADMIN), json=bad).status_code == 422
    client.post("/api/settings", headers=headers(ADMIN), json={"blocks": {"meistertask": True, "todos_today": True}})


def test_summary_settings_migrate_upcoming(tmp_path, monkeypatch):
    from app import config, settings

    path = tmp_path / "settings.json"
    path.write_text('{"time": "07:00", "blocks": {"todos_upcoming": false, "finances": false}}')
    monkeypatch.setattr(config, "SETTINGS_FILE", path)
    blocks = settings.get()["blocks"]
    assert blocks == {"todos_today": False, "todos_tomorrow": False, "todos_overdue": True, "meistertask": True,
                      "finances": False}
    # Al guardar queda el formato nuevo y cada uno va por su lado.
    settings.update({"blocks": {"todos_today": True}})
    assert settings.get()["blocks"]["todos_today"] and not settings.get()["blocks"]["todos_tomorrow"]
    assert "todos_upcoming" not in path.read_text()


def test_search_index(client, fake_mt):
    from app import search

    search.clear_cache()
    fake_mt.done_tasks[2001] = {"id": 2001, "name": "Pagar IBI", "project_id": 100, "section_id": 11,
                                "due": "2026-03-02", "status": 2, "status_updated_at": "2026-03-01T18:30:00Z",
                                "notes": "recibo", "token": "abc"}
    fake_mt.done_tasks[2002] = {"id": 2002, "name": "Privada hecha", "project_id": 100, "section_id": 12,
                                "status": 2}

    def index(user, **params):
        r = client.get("/api/search-index", headers=headers(user), params=params)
        assert r.status_code == 200
        return r.json()["tasks"]

    admin = index(ADMIN)
    done = {t["id"]: t for t in admin if t["done"]}
    assert set(done) == {2001, 2002}
    assert done[2001]["done_date"] == "2026-03-01" and done[2001]["project_name"] == "Casa"
    assert done[2001]["due_local_date"] == "2026-03-02" and done[2001]["token"] == "abc"
    assert not any(t["done"] for t in index(ADMIN, include_done="false"))
    # Mismos permisos que el resto: el invitado no ve la sección 12 ni el proyecto de trabajo.
    guest = index(GUEST)
    assert 2002 not in {t["id"] for t in guest} and 2001 in {t["id"] for t in guest}
    assert all(t["project_id"] == 100 and t["section_id"] == 11 for t in guest)
    # La segunda consulta sale de la caché (no vuelve a pedir las completadas a MeisterTask).
    calls = len(fake_mt.calls)
    index(ADMIN)
    assert not any(path == "/tasks" for _, path in fake_mt.calls[calls:])
    search.clear_cache()


def test_summary_without_tasks_depends_on_todos(client, monkeypatch):
    from app import daily

    monkeypatch.setattr(daily.mt, "get_tasks_due_today", lambda tz: [])
    monkeypatch.setattr(daily.mt, "get_health_day_tasks", lambda projects, tz: [])
    text = lambda digest: (monkeypatch.setattr(daily, "todos_block", lambda *a: digest),  # noqa: E731
                           client.get("/api/daily-summary", headers=headers(ADMIN)).json()["text"])[1]
    assert text({}) == "Buenos días!😁\n🗓️🚫No hay tareas pendientes para hoy."
    for key in ("today", "overdue"):
        assert text({"text": "✅ ToDos", key: [{"id": 1}], "tomorrow": [{"id": 2}]}) == (
            "Buenos días!😁\n📝 Esto es lo que tienes pendiente:\n\n✅ ToDos")
    assert "Hoy no tienes nada pendiente. Esto es lo de mañana:" in text({"text": "✅ ToDos", "today": [], "tomorrow": [{"id": 2}]})
