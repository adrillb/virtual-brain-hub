from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import import_json
from app import logic as lg
from app.db import VERSION, Store
from app.main import app

client = TestClient(app)


def h(user="1"):
    return {"X-Internal-Token": "test-token", "X-User-Id": user}


def post(path, body, user="1"):
    return client.post(f"/api/{path}", json=body, headers=h(user))


@pytest.fixture(autouse=True)
def clean_db(tmp_path, monkeypatch):
    monkeypatch.setattr(lg, "store", Store(tmp_path / "a.db", lg.DEFAULTS))


def overview():
    return client.get("/api/overview", headers=h()).json()


def collection(name):
    return next(c for c in overview()["collections"] if c["name"] == name)


def field(coll, name):
    return str(next(f["id"] for f in coll["fields"] if f["name"] == name))


def new(coll="Restaurantes", title="Casa Ejemplo", **extra):
    return post("entries", {"collection_id": collection(coll)["id"], "title": title, **extra})


def test_starts_with_its_collections_and_only_for_the_user(tmp_path):
    assert [c["name"] for c in overview()["collections"]] == ["Restaurantes", "Pelis y series", "Libros", "Recetas", "Viajes", "Planes"]
    assert [c["name"] for c in overview()["collections"] if c["holds"]] == ["Viajes"]
    assert client.get("/api/overview", headers=h("2")).status_code == 403
    assert post("entries", {"collection_id": 1, "title": "x"}, "2").status_code == 403
    path = tmp_path / "b.db"
    s = Store(path, lg.DEFAULTS)
    for c in s.collections():
        s.delete_collection(c["id"])
    assert Store(path, lg.DEFAULTS).collections() == []             # las borradas no vuelven al arrancar
    assert s._conn.execute("PRAGMA user_version").fetchone()[0] == VERSION


def test_only_the_name_is_needed():
    e = new().json()["entry"]
    assert e["title"] == "Casa Ejemplo" and e["done"] is False and e["values"] == {} and e["visits"] == []
    assert new(title="  ").status_code == 422
    assert post("entries", {"title": "Sin colección"}).status_code == 422
    changed = post("entries", {"id": e["id"], "note": "Ojo", "tags": ["#cenas", "Cenas", " "]}).json()["entry"]
    assert changed["title"] == "Casa Ejemplo" and changed["note"] == "Ojo" and changed["tags"] == ["cenas"]
    post("entries/delete", {"id": e["id"]})
    assert overview()["entries"] == [] and post("entries", {"id": e["id"], "note": "x"}).status_code == 404


def test_values_by_kind():
    r, city, price, web = collection("Restaurantes"), *(field(collection("Restaurantes"), n) for n in ("Ciudad", "Precio", "Mapa"))
    e = new(values={city: "Villaejemplo", price: "€€", web: "https://example.com/mapa"}).json()["entry"]
    assert e["values"] == {city: "Villaejemplo", price: "€€", web: "https://example.com/mapa"}
    # La ciudad nueva se queda como opción, y se reconoce aunque cambien las mayúsculas.
    assert next(f for f in collection("Restaurantes")["fields"] if f["name"] == "Ciudad")["options"] == ["Villaejemplo"]
    assert new(title="Otro", values={city: "villaejemplo"}).json()["entry"]["values"][city] == "Villaejemplo"
    e = post("entries", {"id": e["id"], "values": {price: ""}}).json()["entry"]
    assert e["values"] == {city: "Villaejemplo", web: "https://example.com/mapa"}       # el resto no se toca
    assert post("entries", {"id": e["id"], "values": {web: "javascript:alert(1)"}}).status_code == 422
    assert post("entries", {"id": e["id"], "values": {"9999": "x"}}).status_code == 422
    assert r["id"]

    rec = collection("Recetas")
    minutes, items = field(rec, "Minutos"), field(rec, "Ingredientes")
    v = new("Recetas", "Sopa", values={minutes: "45", items: [{"title": "Agua", "done": True}, {"title": " "}]}).json()["entry"]["values"]
    assert v == {minutes: 45, items: [{"title": "Agua", "done": True}]}
    for bad in ({minutes: "mucho"}, {minutes: "nan"}, {items: "Agua"}, {items: ["Agua"]}):
        assert new("Recetas", "Mal", values=bad).status_code == 422
    start = field(collection("Viajes"), "Desde")
    assert new("Viajes", "Mal", values={start: "2027-02-31"}).status_code == 422


def test_visits():
    e = new().json()["entry"]
    day = lambda n: (lg.today() - timedelta(days=n)).isoformat()  # noqa: E731
    first = post("visits", {"entry_id": e["id"]}).json()["entry"]
    assert first["done"] and first["visits"][0] == {"id": 1, "day": None, "rating": None, "who": [], "comment": ""}
    post("visits", {"entry_id": e["id"], "day": day(9), "rating": 8, "who": ["Ana", "ana"], "comment": "Repetir"})
    got = post("visits", {"entry_id": e["id"], "day": day(2)}).json()["entry"]["visits"]
    assert [v["day"] for v in got] == [day(2), day(9), None] and got[1]["who"] == ["Ana"]
    changed = post("visits", {"entry_id": e["id"], "id": 1, "rating": 5}).json()["entry"]["visits"]
    assert changed[-1]["rating"] == 5 and len(changed) == 3
    for bad in ({"rating": 11}, {"rating": 0}, {"day": day(-1)}, {"day": "ayer"}):
        assert post("visits", {"entry_id": e["id"], **bad}).status_code == 422
    other = new(title="Otro").json()["entry"]
    assert post("visits", {"entry_id": other["id"], "id": 1, "rating": 1}).status_code == 404   # es de otra ficha
    assert post("visits/delete", {"entry_id": other["id"], "id": 1}).status_code == 404
    left = post("visits/delete", {"entry_id": e["id"], "id": 1}).json()["entry"]
    assert len(left["visits"]) == 2 and left["done"]


def test_a_trip_groups_entries():
    trip = new("Viajes", "Escapada").json()["entry"]
    e = new(parent_id=trip["id"]).json()["entry"]
    assert e["parent_id"] == trip["id"]
    assert new(title="Mal", parent_id=e["id"]).status_code == 422                        # un restaurante no agrupa
    assert new("Viajes", "Mal", parent_id=trip["id"]).status_code == 422                 # ni un viaje dentro de otro
    assert post("entries", {"id": e["id"], "parent_id": None}).json()["entry"]["parent_id"] is None
    post("entries", {"id": e["id"], "parent_id": trip["id"]})
    post("entries/delete", {"id": trip["id"]})
    assert lg.get_entry(e["id"])["parent_id"] is None                                     # lo de dentro se queda


def test_collections_and_fields_are_editable():
    c = post("collections", {"name": "Vinos", "icon": "glass", "todo_label": "Por probar", "done_label": "Probados",
                             "fields": [{"name": "Bodega", "kind": "text"}, {"name": "Año", "kind": "number"}]}).json()["collection"]
    assert [f["name"] for f in c["fields"]] == ["Bodega", "Año"] and overview()["collections"][-1]["name"] == "Vinos"
    winery, year = c["fields"]
    e = new("Vinos", "Tinto", values={str(winery["id"]): "La de prueba", str(year["id"]): 2020}).json()["entry"]
    # Cambiar el nombre, quitar uno, añadir otro y reordenar; el tipo de uno que existe no cambia.
    c = post("collections", {"id": c["id"], "fields": [{"name": "Uva", "kind": "choice", "options": ["Mencía", "mencía"]},
                                                       {"id": winery["id"], "name": "Productor", "kind": "number"}]}).json()["collection"]
    assert [(f["name"], f["kind"], f["options"]) for f in c["fields"]] == [("Uva", "choice", ["Mencía"]), ("Productor", "text", [])]
    assert lg.get_entry(e["id"])["values"][str(winery["id"])] == "La de prueba"
    assert c["name"] == "Vinos" and c["done_label"] == "Probados"
    city = field(collection("Restaurantes"), "Ciudad")
    for bad in ({"name": "vinos"}, {"name": ""}, {"name": "B", "icon": "<b>"}, {"name": "B", "fields": [{"name": "x", "kind": "raro"}]},
                {"name": "B", "fields": [{"name": "x", "kind": "text"}, {"name": "X", "kind": "text"}]},
                {"id": c["id"], "fields": [{"id": int(city), "name": "Ajeno"}]}):
        assert post("collections", bad).status_code == 422, bad

    ids = [x["id"] for x in overview()["collections"]]
    assert [x["id"] for x in post("collections/order", {"ids": ids[::-1]}).json()["collections"]] == ids[::-1]
    assert post("collections/order", {"ids": ids[1:]}).status_code == 422
    post("collections/delete", {"id": c["id"]})
    assert overview()["entries"] == [] and "Vinos" not in [x["name"] for x in overview()["collections"]]
    assert post("entries", {"id": e["id"], "title": "x"}).status_code == 404


def test_deleting_the_trips_collection_frees_what_was_inside():
    trip = new("Viajes", "Escapada").json()["entry"]
    e = new(parent_id=trip["id"]).json()["entry"]
    post("collections/delete", {"id": collection("Viajes")["id"]})
    assert lg.get_entry(e["id"])["parent_id"] is None


def test_import():
    data = [
        {"ref": "o:1", "collection": "restaurantes", "title": "Casa Ejemplo", "done": True, "values": {"ciudad": "Villaejemplo"},
         "visits": [{"day": "2024-12-01"}, {"day": "2024-11-01", "rating": 7}], "parent": "o:2"},
        {"ref": "o:2", "collection": "Viajes", "title": "Escapada", "values": {"Desde": "2024-12-01"}},
        {"ref": "o:3", "collection": "Nada", "title": "Mal"},
        {"ref": "o:4", "collection": "Libros", "title": "Mal", "values": {"Peso": 1}},
    ]
    dry = import_json.run(data, False)
    assert len(dry["new"]) == 2 and len(dry["problems"]) == 2 and overview()["entries"] == []
    assert len(import_json.run(data, True)["new"]) == 2
    trip, e = overview()["entries"]
    assert e["parent_id"] == trip["id"] and [v["day"] for v in e["visits"]] == ["2024-12-01", "2024-11-01"]
    post("entries/delete", {"id": e["id"]})
    again = import_json.run(data, True)                                                   # ni lo borrado vuelve a entrar
    assert again["new"] == [] and again["skipped"] == 2
