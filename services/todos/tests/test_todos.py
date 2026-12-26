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
    for table in ("person_notices", "person_ideas", "person_dates", "people", "reminders", "meta", "todo_items", "todo_tags", "tags", "todos", "milestones", "goals"):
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
    assert len(client.get("/tools", headers=h()).json()["tools"]) == 13   # 5 de ToDos/Objetivos + 4 de avisos + 3 de cumpleaños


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


def test_untagged_done_count():
    before = client.get("/api/todos", headers=h()).json()["untagged_done"]
    for tags in ([], ["casa"]):
        t = post("todos", {"title": "Uno", "horizon": "today", "tags": tags}).json()["todo"]
        post("todos/done", {"id": t["id"]})
    assert client.get("/api/todos", headers=h()).json()["untagged_done"] == before + 1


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


def test_checklist_item_can_be_another_todo():
    get = lambda i: lg.get_todo(i)  # noqa: E731
    bag = post("todos", {"title": "Hacer la maleta", "horizon": "week", "items": [{"title": "DNI", "done": True}, {"title": "Ropa"}]}).json()["todo"]
    trip = post("todos", {"title": "Viaje", "horizon": "month", "items": [
        {"title": "Billetes"}, {"title": "x", "linked_id": bag["id"]}]}).json()["todo"]
    item = trip["items"][1]
    assert (item["title"], item["done"], item["linked_id"], item["progress"]) == (
        "Hacer la maleta", False, bag["id"], {"done": 1, "total": 2})
    assert get(bag["id"])["parent"] == {"id": trip["id"], "title": "Viaje"}

    post("todos/done", {"id": bag["id"], "done": True})                        # se marca en los dos sitios
    assert get(trip["id"])["items"][1]["done"] is True
    # Un cliente con la lista antigua (sin linked_id y con el elemento sin marcar) ni lo desenlaza ni lo reabre.
    old = [{"id": i["id"], "title": i["title"], "done": False} for i in trip["items"]]
    kept = post("todos", {"id": trip["id"], "items": old}).json()["todo"]["items"][1]
    assert kept["done"] is True and kept["linked_id"] == bag["id"] and get(bag["id"])["done_at"]
    call("update_todo", {"todo_id": trip["id"], "uncheck_items": [item["id"]]})    # desde el bot, al revés
    assert get(bag["id"])["done_at"] is None and get(trip["id"])["items"][1]["done"] is False

    other = post("todos", {"title": "Otro", "horizon": "week"}).json()["todo"]
    link = lambda parent, child: post("todos", {"id": parent, "items": [{"title": "x", "linked_id": child}]}).status_code  # noqa: E731
    assert link(other["id"], bag["id"]) == 422                                  # ya está en otra lista
    assert link(other["id"], trip["id"]) == 422                                 # ya contiene ToDos: un solo nivel
    assert link(bag["id"], other["id"]) == 422                                  # es parte de otro
    assert link(other["id"], other["id"]) == 422 and link(other["id"], 99999) == 404
    out = call("update_todo", {"todo_id": trip["id"], "link_todos": [other["id"]]}).json()["result"]
    assert [i["title"] for i in out["checklist"]] == ["Billetes", "Hacer la maleta", "Otro"]

    post("todos", {"id": bag["id"], "title": "Maleta"})                         # el nombre es siempre el del ToDo
    post("todos/done", {"id": bag["id"], "done": True})
    post("todos/delete", {"id": bag["id"]})                                     # queda como elemento normal
    item = get(trip["id"])["items"][1]
    assert (item["title"], item["done"], item["linked_id"]) == ("Maleta", True, None)
    items = [{**i, "linked_id": None} for i in get(trip["id"])["items"]]
    post("todos", {"id": trip["id"], "items": items})                           # desenlazar
    assert get(other["id"])["parent"] is None
    post("todos", {"id": trip["id"], "items": [{"title": "x", "linked_id": other["id"]}]})
    post("todos/delete", {"id": trip["id"]})                                    # borrar el que contiene lo deja libre
    assert get(other["id"])["parent"] is None and get(other["id"])["done_at"] is None


def test_migration_v8_to_v9(tmp_path):
    import sqlite3
    from app.db import Store
    path = tmp_path / "t.db"
    s = Store(path)
    tid = s.save_todo(None, {"title": "a", "horizon": "long_term", "due_date": None}, None, "web", [{"title": "i", "done": True}])
    s._conn.execute("ALTER TABLE todo_items DROP COLUMN linked_id")
    s._conn.execute("ALTER TABLE reminders DROP COLUMN snooze_at")
    s._conn.execute("PRAGMA user_version = 8")
    s._conn.commit()
    s._conn.close()
    assert Store(path).todo(tid)["items"][0]["done"] is True
    assert sqlite3.connect(path).execute("PRAGMA user_version").fetchone()[0] == 10


def test_done_filtered_by_several_tags():
    for title, tags in (("A", ["casa"]), ("B", ["Casa", "compras"]), ("C", ["compras"]), ("D", ["coche"]), ("E", [])):
        post("todos/done", {"id": post("todos", {"title": title, "horizon": "today", "tags": tags}).json()["todo"]["id"]})

    def done(query):
        r = client.get(f"/api/todos/done?limit=50&{query}", headers=h()).json()
        assert r["total"] == len(r["todos"])
        return "".join(sorted(t["title"] for t in r["todos"]))
    assert done("") == "ABCDE"
    assert done("tag=casa") == "AB"
    assert done("tag=CASA&tag=compras") == "ABC"
    assert done("tag=casa&tag=compras&match=all") == "B"
    assert done("untagged=true") == "E"
    assert client.get("/api/todos/done?limit=1&tag=casa&tag=compras", headers=h()).json()["total"] == 3


def test_dates_of_each_todo():
    c = lg.store._conn
    old = "2026-01-01T10:00:00+00:00"
    t = post("todos", {"title": "Maleta", "horizon": "long_term", "tags": ["viaje"],
                       "items": [{"title": "Uno"}, {"title": "Dos"}]}).json()["todo"]
    assert t["created_at"] == t["updated_at"] and t["done_at"] is None

    def modified(body):
        c.execute("UPDATE todos SET created_at = ?, updated_at = ? WHERE id = ?", (old, old, t["id"])); c.commit()
        saved = post(body.pop("path", "todos"), {"id": t["id"], **body}).json()["todo"]
        assert saved["created_at"] == old
        return saved["updated_at"] != old
    one, two = t["items"]
    assert not modified({"title": "Maleta", "note": "", "tags": ["Viaje"], "items": [one, two]})     # guardar sin cambios
    assert modified({"note": "La azul"})
    assert modified({"tags": []})
    assert modified({"items": [two, one]})                                                           # reordenar
    assert [i["title"] for i in lg.get_todo(t["id"])["items"]] == ["Dos", "Uno"]
    assert [i["id"] for i in lg.get_todo(t["id"])["items"]] == [two["id"], one["id"]]
    assert modified({"items": [two, {**one, "done": True}]})
    assert not modified({"path": "todos/done"})                                                      # completar tiene su fecha
    assert lg.get_todo(t["id"])["done_at"]
    assert modified({"path": "todos/done", "done": False})
