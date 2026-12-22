from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app import logic as lg
from app.main import app

OWNER, OTHER = "1", "2"
client = TestClient(app)


def h(user=OWNER):
    return {"X-Internal-Token": "test-token", "X-User-Id": user}


@pytest.fixture(autouse=True)
def clean_db():
    c = lg.store._conn
    for table in ("reminders", "meta", "todo_items", "todo_tags", "tags", "todos", "milestones", "goals"):
        c.execute(f"DELETE FROM {table}")
    c.commit()


def post(path, body, user=OWNER):
    return client.post(f"/api/{path}", json=body, headers=h(user))


def call(tool, args):
    return client.post(f"/tools/{tool}", json=args, headers=h())


def test_only_owner():
    assert client.get("/api/todos").status_code == 401
    assert client.get("/api/todos", headers=h(OTHER)).status_code == 403
    assert client.get("/tools", headers=h(OTHER)).json()["tools"] == []
    assert len(client.get("/tools", headers=h()).json()["tools"]) == 9   # 5 de ToDos/Objetivos + 4 de avisos


def test_groups_follow_the_date():
    wed = date(2026, 12, 16)
    assert lg.group_for(None, wed) == "long_term"
    assert lg.group_for("2026-12-15", wed) == "overdue"
    assert lg.group_for("2026-12-16", wed) == "today"     # un 'mañana' puesto ayer
    assert lg.group_for("2026-12-17", wed) == "tomorrow"
    assert lg.group_for("2026-12-19", wed) == "next_3_days"
    assert lg.group_for("2026-12-20", wed) == "week"
    assert lg.group_for("2026-12-31", wed) == "month"
    assert lg.group_for("2026-12-20", date(2026, 12, 19)) == "tomorrow"  # 'esta semana' el sábado
    assert lg.group_for("2027-01-02", date(2026, 12, 31)) == "next_3_days"
    assert lg.group_for("2027-01-31", date(2026, 12, 31)) == "month"


def test_notify_only_when_it_becomes_today(monkeypatch):
    sent = []
    monkeypatch.setattr(lg, "notify_today", lambda user, todo: sent.append((user, todo["title"])))
    tid = post("todos", {"title": "Pagar luz", "horizon": "hoy", "tags": ["casa"]}).json()["todo"]["id"]
    assert sent == [("1", "Pagar luz")]
    post("todos", {"id": tid, "note": "antes de las 14"})          # sigue siendo de hoy: no repite
    post("todos", {"id": tid, "horizon": "today"})
    assert len(sent) == 1
    other = post("todos", {"title": "Comprar pan", "horizon": "tomorrow"}).json()["todo"]
    assert other["group"] == "tomorrow" and len(sent) == 1
    post("todos", {"id": other["id"], "horizon": "today"})          # se mueve a hoy: avisa
    assert sent[-1] == ("1", "Comprar pan")
    call("add_todo", {"title": "Desde Telegram", "horizon": "today"})  # el bot ya lo confirma
    assert len(sent) == 2


def test_notify_message(monkeypatch):
    from app import config

    calls = []

    class Resp:
        def raise_for_status(self):
            pass

    class SyncThread:
        def __init__(self, target, daemon):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(config, "BOT_URL", "http://bot")
    monkeypatch.setattr(lg.threading, "Thread", SyncThread)
    monkeypatch.setattr(lg.requests, "post", lambda url, json, headers, timeout: calls.append((url, json)) or Resp())
    post("todos", {"title": "Llamar al taller", "horizon": "today", "tags": ["coche"], "note": "por la tarde"})
    todo_id = lg.list_todos()[0]["id"]
    assert calls == [("http://bot/notify", {"user_id": "1",
                      "text": "📌 ToDo para hoy: Llamar al taller · #coche\npor la tarde",
                      "buttons": [{"text": "✅ Hecho", "tool": "todos__update_todo",
                                   "args": {"todo_id": todo_id, "done": True},
                                   "done_text": "✅ ToDo marcado como hecho"}]})]


def test_due_dates():
    wed = date(2026, 12, 16)
    assert lg.due_for("today", wed) == "2026-12-16"
    assert lg.due_for("tomorrow", wed) == "2026-12-17"
    assert lg.due_for("next_3_days", wed) == "2026-12-19"
    assert lg.due_for("week", wed) == "2026-12-20"            # domingo
    assert lg.due_for("week", date(2026, 12, 20)) == "2026-12-20"  # en domingo, ese mismo día
    assert lg.due_for("month", wed) == "2026-12-31"
    assert lg.due_for("month", date(2027, 2, 3)) == "2027-02-28"
    assert lg.due_for("long_term", wed) is None


def test_create_tags_and_list():
    r = post("todos", {"title": "  Comprar   pilas ", "horizon": "hoy", "tags": ["Casa", "#compras", "casa"]})
    assert r.status_code == 200, r.text
    t = r.json()["todo"]
    assert t["title"] == "Comprar pilas" and t["horizon"] == "today"
    assert t["due_date"] == lg.today().isoformat() and t["days_left"] == 0 and not t["overdue"]
    assert t["tags"] == ["Casa", "compras"]
    post("todos", {"title": "Renovar DNI", "horizon": "long_term", "tags": ["casa"]})
    data = client.get("/api/todos", headers=h()).json()
    assert [x["title"] for x in data["todos"]] == ["Comprar pilas", "Renovar DNI"]  # sin fecha al final
    assert data["tags"] == [{"name": "Casa", "color": None, "open": 2, "total": 2},
                            {"name": "compras", "color": None, "open": 1, "total": 1}]
    assert post("todos", {"title": "", "horizon": "today"}).status_code == 422
    assert post("todos", {"title": "x", "horizon": "nunca"}).status_code == 422
    assert post("todos", {"title": "x"}).status_code == 422


def test_update_done_and_delete():
    tid = post("todos", {"title": "Llamar al banco", "horizon": "week", "tags": ["papeleo"]}).json()["todo"]["id"]
    t = post("todos", {"id": tid, "horizon": "month", "note": "antes del viernes"}).json()["todo"]
    assert t["due_date"] == lg.due_for("month") and t["tags"] == ["papeleo"] and t["note"] == "antes del viernes"
    assert post("todos", {"id": tid, "tags": []}).json()["todo"]["tags"] == []
    assert post("todos/done", {"id": tid}).json()["todo"]["done_at"]
    assert client.get("/api/todos?done_days=0", headers=h()).json()["todos"] == []
    assert len(client.get("/api/todos", headers=h()).json()["todos"]) == 1  # hecho hoy: sale con done_days=7
    assert post("todos/done", {"id": tid, "done": False}).json()["todo"]["done_at"] is None
    assert post("todos/delete", {"id": tid}).status_code == 200
    assert client.get("/api/todos", headers=h()).json()["todos"] == []
    assert post("todos/done", {"id": tid}).status_code == 404


def test_overdue_and_digest():
    today = lg.today()
    ids = {name: post("todos", {"title": name, "horizon": hz}).json()["todo"]["id"]
           for name, hz in [("A hoy", "today"), ("B tres", "next_3_days"), ("C mes", "month"), ("D largo", "long_term"),
                            ("E mañana", "tomorrow")]}
    # Simula un ToDo de ayer que no se hizo.
    old = (today - timedelta(days=2)).isoformat()
    lg.store._conn.execute("UPDATE todos SET due_date = ? WHERE id = ?", (old, ids["C mes"]))
    lg.store._conn.commit()
    d = client.get("/api/digest", headers=h()).json()
    assert [t["title"] for t in d["overdue"]] == ["C mes"]
    assert [t["title"] for t in d["today"]] == ["A hoy"]
    assert [t["title"] for t in d["tomorrow"]] == ["E mañana"]
    assert "soon" not in d and "B tres" not in d["text"]  # los de 2-3 días ya no van en el resumen
    assert "🌅 Mañana" in d["text"]
    assert "Atrasados" in d["text"] and "D largo" not in d["text"]
    post("todos/done", {"id": ids["A hoy"]})
    post("todos/done", {"id": ids["C mes"]})
    post("todos/done", {"id": ids["E mañana"]})
    assert client.get("/api/digest", headers=h()).json()["text"] == ""


def test_goals_progress_and_milestones():
    g = post("goals", {"title": "Media maratón"}).json()["goal"]
    assert g["progress_value"] is None and g["milestones"] == [] and g["target_date"] is None
    g = post("goals", {"id": g["id"], "target_date": "2027-04-01",
                       "milestones": [{"title": "10 km"}, {"title": "15 km"}, {"title": "21 km"}, {"title": "Inscripción"}]}).json()["goal"]
    assert g["progress_value"] == 0 and g["target_date"] == "2027-04-01"
    ms = g["milestones"]
    ms[0]["done"] = True
    g = post("goals", {"id": g["id"], "milestones": ms}).json()["goal"]
    assert g["progress_value"] == 25 and g["milestones"][0]["id"] == ms[0]["id"]
    g = post("goals", {"id": g["id"], "progress": 60}).json()["goal"]
    assert g["progress_value"] == 60                      # el manual manda
    g = post("goals", {"id": g["id"], "progress": None, "target_date": None}).json()["goal"]
    assert g["progress_value"] == 25 and g["target_date"] is None
    assert post("goals/done", {"id": g["id"]}).json()["goal"]["progress_value"] == 100
    assert post("goals", {"id": g["id"], "progress": 150}).status_code == 422
    assert post("goals", {"note": "sin título"}).status_code == 422
    post("goals/delete", {"id": g["id"]})
    assert client.get("/api/goals", headers=h()).json()["goals"] == []


def test_tools():
    r = call("add_todo", {"title": "Pedir cita médico", "horizon": "next_3_days", "tags": ["salud"]})
    assert r.status_code == 200, r.text
    tid = r.json()["result"]["id"]
    out = call("list_todos", {"tag": "#Salud"}).json()["result"]
    assert [t["id"] for t in out["todos"]] == [tid] and out["todos"][0]["when"] == "Próximos 3 días"
    assert call("list_todos", {"horizon": "today"}).json()["result"]["todos"] == []
    assert "salud" in client.get("/prompt-context", headers=h()).json()["text"]
    assert call("update_todo", {"todo_id": tid, "done": True}).json()["result"]["done"] is True
    assert call("update_todo", {"todo_id": tid, "delete": True}).json()["result"] == {"deleted": tid}

    g = call("save_goal", {"title": "Aprender a hacer pan", "add_milestones": ["Masa madre", "Primer pan"]}).json()["result"]
    assert g["progress"] == 0 and len(g["milestones"]) == 2
    g = call("save_goal", {"goal_id": g["id"], "complete_milestones": [g["milestones"][0]["id"]],
                           "add_milestones": ["Pan de centeno"]}).json()["result"]
    assert g["progress"] == 33 and [m["title"] for m in g["milestones"]][-1] == "Pan de centeno"
    assert call("list_goals", {}).json()["result"]["goals"][0]["id"] == g["id"]
    assert client.get("/prompt-context", headers=h(OTHER)).json()["text"] == ""


def test_checklist():
    t = post("todos", {"title": "Maleta", "horizon": "week", "items": [{"title": "Cargador"}, {"title": "DNI"}]}).json()["todo"]
    assert [i["title"] for i in t["items"]] == ["Cargador", "DNI"] and not any(i["done"] for i in t["items"])
    items = t["items"]
    items[1]["done"] = True
    t2 = post("todos", {"id": t["id"], "items": items + [{"title": "Toalla"}]}).json()["todo"]
    assert [(i["title"], i["done"]) for i in t2["items"]] == [("Cargador", False), ("DNI", True), ("Toalla", False)]
    assert t2["items"][1]["id"] == items[1]["id"]                       # conserva el id del que ya existía
    assert post("todos", {"id": t["id"], "note": "x"}).json()["todo"]["items"] == t2["items"]  # sin items: no toca
    assert post("todos", {"id": t["id"], "items": [{"title": ""}]}).status_code == 422
    # Desde el bot
    out = call("update_todo", {"todo_id": t["id"], "check_items": [t2["items"][0]["id"]],
                               "remove_items": [t2["items"][2]["id"]], "add_items": ["Gafas"]}).json()["result"]
    assert [(i["title"], i["done"]) for i in out["checklist"]] == [("Cargador", True), ("DNI", True), ("Gafas", False)]
    new = call("add_todo", {"title": "Compra", "horizon": "today", "checklist": ["Leche", "Pan"]}).json()["result"]
    assert [i["title"] for i in new["checklist"]] == ["Leche", "Pan"]


def test_tags_rename_merge_color_delete():
    post("todos", {"title": "Pilas", "horizon": "today", "tags": ["casa"]})
    post("todos", {"title": "Bombilla", "horizon": "week", "tags": ["Hogar", "compras"]})
    tags = post("tags", {"name": "casa", "color": "#12B886"}).json()["tags"]
    assert {t["name"]: t["color"] for t in tags}["casa"] == "#12b886"
    # Renombrar a una que ya existe: se fusionan y queda una sola.
    tags = post("tags", {"name": "Hogar", "new_name": "casa"}).json()["tags"]
    assert [t["name"] for t in tags] == ["casa", "compras"] and tags[0]["total"] == 2
    tags = post("tags", {"name": "compras", "new_name": "Compras"}).json()["tags"]
    assert "Compras" in [t["name"] for t in tags]
    assert post("tags", {"name": "casa", "color": None}).json()["tags"][0]["color"] is None
    assert post("tags", {"name": "casa", "color": "rojo"}).status_code == 422
    assert post("tags", {"name": "nada", "new_name": "x"}).status_code == 404
    tags = post("tags/delete", {"name": "casa"}).json()["tags"]
    assert [t["name"] for t in tags] == ["Compras"]
    todos = client.get("/api/todos", headers=h()).json()["todos"]
    assert {t["title"]: t["tags"] for t in todos} == {"Pilas": [], "Bombilla": ["Compras"]}


def test_done_pages_and_search_index():
    ids = [post("todos", {"title": f"Hecho {i}", "horizon": "today"}).json()["todo"]["id"] for i in range(5)]
    post("todos", {"title": "Pendiente", "horizon": "week"})
    c = lg.store._conn
    for k, todo_id in enumerate(ids):   # done_at distintos y ordenados
        c.execute("UPDATE todos SET done_at = ? WHERE id = ?", (f"2026-12-0{k + 1}T10:00:00+00:00", todo_id))
    c.commit()
    page = client.get("/api/todos/done?limit=2", headers=h()).json()
    assert [t["title"] for t in page["todos"]] == ["Hecho 4", "Hecho 3"] and page["next_before"]
    page = client.get(f"/api/todos/done?limit=2&before={page['next_before']}", headers=h()).json()
    assert [t["title"] for t in page["todos"]] == ["Hecho 2", "Hecho 1"]
    page = client.get(f"/api/todos/done?limit=2&before={page['next_before']}", headers=h()).json()
    assert [t["title"] for t in page["todos"]] == ["Hecho 0"] and page["next_before"] is None
    index = client.get("/api/search-index", headers=h()).json()
    assert len(index["todos"]) == 6 and index["goals"] == [] and index["reminders"] == []


def test_digest_blocks():
    post("todos", {"title": "Hoy", "horizon": "today"})
    c = lg.store._conn
    c.execute("INSERT INTO todos (title, horizon, due_date, created_at, updated_at) "
              "VALUES ('Viejo', 'today', '2020-01-01', '2020-01-01', '2020-01-01')")
    c.commit()
    both = client.get("/api/digest", headers=h()).json()
    assert len(both["overdue"]) == 1 and len(both["today"]) == 1
    only_overdue = client.get("/api/digest?today=false&tomorrow=false", headers=h()).json()
    assert only_overdue["today"] == [] and "Viejo" in only_overdue["text"] and "📌 Hoy" not in only_overdue["text"]
    assert client.get("/api/digest?today=false&tomorrow=false&overdue=false", headers=h()).json()["text"] == ""
    # Hoy y mañana se eligen por separado.
    post("todos", {"title": "Manyana", "horizon": "tomorrow"})
    only_tomorrow = client.get("/api/digest?today=false&overdue=false", headers=h()).json()
    assert only_tomorrow["text"] == "✅ ToDos\n🌅 Mañana\n  • Manyana"
    only_today = client.get("/api/digest?tomorrow=false&overdue=false", headers=h()).json()
    assert only_today["text"] == "✅ ToDos\n📌 Hoy\n  • Hoy"


def test_done_total():
    a = post("todos", {"title": "Uno", "horizon": "today"}).json()["todo"]
    b = post("todos", {"title": "Dos", "horizon": "today"}).json()["todo"]
    total = lambda: client.get("/api/todos?done_days=0", headers=h()).json()["done_total"]
    assert total() == 0
    post("todos/done", {"id": a["id"], "done": True})
    post("todos/done", {"id": b["id"], "done": True})
    assert total() == 2
    post("todos/delete", {"id": b["id"]})
    assert total() == 1
