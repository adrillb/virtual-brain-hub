from datetime import date, datetime

import pytest

from app import logic as lg
from app import people as pp
from app import reminders as rm
from test_todos import call, client, h, post
from test_todos import clean_db  # noqa: F401

D = lambda s: datetime.strptime(s, "%Y-%m-%d %H:%M")  # noqa: E731


@pytest.fixture
def clock(monkeypatch):
    """Fija el día y la hora del servicio."""
    def at(text):
        monkeypatch.setattr(rm, "now_local", lambda: D(text))
        monkeypatch.setattr(lg, "today", lambda: D(text).date())
    at("2026-12-24 12:00")
    return at


def person(**body):
    r = post("people", body)
    assert r.status_code == 200, r.text
    return r.json()["person"]


def run(text, fail=False):
    out = []

    def send(payload):
        if fail:
            raise RuntimeError("sin red")
        out.append(payload)
    pp.tick(D(text), send)
    return out


def test_dates_and_age():
    assert pp.occurrence("02-29", 2027) == date(2027, 2, 28) and pp.occurrence("02-29", 2028) == date(2028, 2, 29)
    assert pp.next_occurrence("12-24", date(2026, 12, 24)) == date(2026, 12, 24)
    assert pp.next_occurrence("01-06", date(2026, 12, 24)) == date(2027, 1, 6)
    assert pp.margin_date(date(2027, 1, 6), "2w") == date(2026, 12, 23)
    assert pp.margin_date(date(2027, 1, 6), "1m") == date(2026, 12, 6)
    assert pp.margin_date(date(2027, 3, 31), "1m") == date(2027, 2, 28)
    # 33 años hoy: el año depende de si ya ha cumplido.
    assert pp.year_from_age("01-06", 33, date(2026, 12, 24)) == 1993
    assert pp.year_from_age("12-28", 33, date(2026, 12, 24)) == 1992
    assert pp.year_from_age("12-24", 33, date(2026, 12, 24)) == 1993   # los cumple hoy


def test_save_list_and_validation(clock):
    p = person(name="  Ana   Uno ", birthday="01-06", birth_year=1993, ideas=[{"title": "Libro"}, {"title": " "}])
    assert p["name"] == "Ana Uno" and p["age"] == 33 and [i["title"] for i in p["ideas"]] == ["Libro"]
    assert p["dates"][0] | {"id": 0} == {"id": 0, "kind": "birthday", "day": "01-06", "next": "2027-01-06",
                                         "days_left": 13, "turns": 34, "greeted": False}
    person(name="Blas", saint="12-26", birthday="06-01")
    assert [q["name"] for q in client.get("/api/people", headers=h()).json()["people"]] == ["Blas", "Ana Uno"]
    # Solo cambia lo enviado; null quita.
    p = person(id=p["id"], margin="1w")
    assert p["margin"] == "1w" and p["birth_year"] == 1993 and p["ideas"]
    p = person(id=p["id"], saint="07-26", birth_year=None, margin=None)
    assert p["age"] is None and p["margin"] is None and len(p["dates"]) == 2
    assert len(person(id=p["id"], birthday=None)["dates"]) == 1
    for bad in ({"id": p["id"], "saint": None}, {"name": "X"}, {"name": " ", "birthday": "01-01"},
                {"name": "X", "birthday": "02-30"}, {"name": "X", "birthday": "01-01", "birth_year": 2030},
                {"name": "X", "birthday": "01-01", "margin": "9d"}):
        assert post("people", bad).status_code == 422, bad
    assert post("people", {"name": "X", "birthday": "01-01"}, user="2").status_code == 403
    assert post("people/delete", {"id": p["id"]}).status_code == 200
    assert post("people", {"id": p["id"], "name": "X"}).status_code == 404


def test_day_notice_and_single_nudge(clock):
    a = person(name="Ana", birthday="12-28", birth_year=1996)
    b = person(name="Blas", birthday="12-28", saint="12-28")
    assert run("2026-12-27 23:59") == []
    (msg,) = run("2026-12-28 00:00")
    assert msg["text"] == "Hoy:\n🎂 Ana cumple 30\n🎂 Es el cumpleaños de Blas\n⛪ Es el santo de Blas"
    assert [x["text"] for x in msg["buttons"]] == ["✅ Felicitado: Ana", "✅ Felicitado: Blas"]   # uno por persona
    assert "regalo" not in msg["text"]
    assert run("2026-12-28 00:01") == [] and run("2026-12-28 17:59") == []
    btn = msg["buttons"][0]
    assert btn["args"] == {"person_id": a["id"], "day": "2026-12-28"}
    clock("2026-12-28 09:00")
    assert call(btn["tool"].removeprefix("todos__"), btn["args"]).json()["result"]["dates"][0]["greeted"] is True
    (nudge,) = run("2026-12-28 18:00")
    assert "Blas" in nudge["text"] and "Ana" not in nudge["text"] and nudge["buttons"][0]["args"]["person_id"] == b["id"]
    assert run("2026-12-28 18:01") == [] and run("2026-12-29 00:00") == []
    assert len(run("2027-12-28 00:00")) == 1        # al año siguiente vuelve, también para Ana
    assert "Ana cumple 31" in run("2027-12-28 18:00")[0]["text"]


def test_late_and_failed(clock):
    person(name="Ana", birthday="12-28")
    assert run("2026-12-28 00:00", fail=True) == []
    assert len(run("2026-12-28 19:00")) == 1        # la Pi volvió de tarde: uno, y no dos seguidos
    assert run("2026-12-28 19:01") == []
    person(name="Blas", birthday="12-30")
    assert run("2026-12-31 00:05") == []            # ya no es su día


def test_margin_only_where_active(clock):
    person(name="Ana", birthday="01-06", birth_year=1993, margin="1w", ideas=[{"title": "Libro"}])
    person(name="Blas", birthday="01-06")
    assert run("2026-12-30 09:59") == []
    (msg,) = run("2026-12-30 10:00")
    assert msg["text"] == "📅 En una semana, el miércoles 6 de enero:\n🎂 Ana cumple 34" and msg["buttons"] == []
    assert run("2026-12-30 10:01") == []


def test_saved_late_is_not_sent_late(clock):
    clock("2026-12-28 12:00")
    p = person(name="Ana", birthday="12-28", margin="3d")
    assert run("2026-12-28 12:01") == []            # no llega de golpe el de medianoche
    assert len(run("2026-12-28 18:00")) == 1
    clock("2026-12-29 12:00")
    person(id=p["id"], birthday="01-01")
    assert run("2026-12-29 12:01") == []            # el margen (hoy a las 10) ya había pasado


def test_many_people_split_by_buttons(clock):
    for i in range(10):
        person(name=f"P{i}", birthday="12-28")
    assert [len(m["buttons"]) for m in run("2026-12-28 00:00")] == [8, 2]
    assert run("2026-12-28 00:01") == []


def test_import_is_repeatable(clock):
    person(name="José Uno", birthday="03-01")
    body = {"people": [
        {"ref": "meistertask:1", "name": "Ana", "day": "01-06", "kinds": ["birthday"]},
        {"ref": "meistertask:2", "name": "ana", "day": "07-26", "kinds": ["saint"]},
        {"ref": "meistertask:3", "name": "jose uno", "day": "03-02", "kinds": ["birthday"]}]}   # ya tiene el suyo
    assert post("people/import", body).json() == {"added": 2, "skipped": 1}
    assert post("people/import", body).json() == {"added": 0, "skipped": 3}
    data = client.get("/api/people", headers=h()).json()
    assert data["imported"] == ["meistertask:1", "meistertask:2"] and len(data["people"]) == 2
    assert len(next(p for p in data["people"] if p["name"] == "Ana")["dates"]) == 2
    bad = {"people": [{"ref": "a", "name": "Uno", "day": "01-01", "kinds": ["birthday"]},
                      {"ref": "b", "name": "Dos", "day": "99-01", "kinds": ["birthday"]}]}
    assert post("people/import", bad).status_code == 422
    assert len(client.get("/api/people", headers=h()).json()["people"]) == 2     # nada a medias


def test_bot_tools(clock):
    r = call("save_birthday", {"name": "Ana", "birthday": "01-06", "age": 33, "add_ideas": ["Libro"]}).json()["result"]
    assert r["birth_year"] == 1993 and r["dates"][0]["turns"] == 34
    r = call("save_birthday", {"person_id": r["id"], "add_ideas": ["Taza"], "early_notice": "1w"}).json()["result"]
    assert [i["title"] for i in r["gift_ideas"]] == ["Libro", "Taza"] and r["early_notice"] == "1 semana antes"
    assert call("list_birthdays", {"month": 1}).json()["result"]["total"] == 1
    assert call("list_birthdays", {"month": 2}).json()["result"]["total"] == 0
    assert call("list_birthdays", {"name": "ána"}).json()["result"]["total"] == 1
    assert call("save_birthday", {"person_id": r["id"], "early_notice": "none"}).json()["result"]["early_notice"] is None
    assert call("save_birthday", {"person_id": r["id"], "delete": True}).json()["result"] == {"deleted": r["id"]}


def test_notes(clock):
    p = person(name="Ana", birthday="01-06", note=" Piso 3.º B\nTiene gato ")
    assert p["note"] == "Piso 3.º B\nTiene gato"
    assert person(id=p["id"], margin="1w")["note"] == p["note"]                  # sin enviarla no cambia
    assert person(id=p["id"], note=None)["note"] == "" and person(name="Blas", saint="02-01")["note"] == ""
    assert post("people", {"id": p["id"], "note": "x" * 4001}).status_code == 422

    def bot(**args):
        return call("save_birthday", {"person_id": p["id"], **args}).json()["result"]["note"]
    assert bot(add_note="Piso 3.º B") == "Piso 3.º B"
    assert bot(add_note="Tiene gato") == "Piso 3.º B\nTiene gato"
    assert bot(early_notice="none") == "Piso 3.º B\nTiene gato"
    assert call("save_birthday", {"person_id": p["id"], "add_note": "x" * 4000}).status_code == 422
    # Las notas solo se dan al buscar por nombre; en la lista general, si tiene o no.
    assert call("list_birthdays", {"name": "ana"}).json()["result"]["people"][0]["note"] == "Piso 3.º B\nTiene gato"
    listed = call("list_birthdays", {}).json()["result"]["people"]
    assert [q["has_note"] for q in listed] == [True, False] and all("note" not in q for q in listed)
    assert bot(note="") is None
    # No salen en el aviso del día.
    bot(add_note="Piso 3.º B")
    assert "Piso" not in run("2027-01-06 00:00")[0]["text"]


def test_migration_v10_to_v11(tmp_path):
    from app.db import Store
    path = tmp_path / "t.db"
    s = Store(path)
    pid = s.save_person(None, {"name": "Ana"}, {"birthday": "01-06"}, [{"title": "Libro"}], "2026-01-01T00:00", False)
    s._conn.execute("ALTER TABLE people DROP COLUMN note")
    s._conn.execute("PRAGMA user_version = 10")
    s._conn.commit()
    s._conn.close()
    s = Store(path)
    p = s.people(pid)[0]
    assert p["note"] == "" and p["name"] == "Ana" and p["dates"] and p["ideas"]
    assert s._conn.execute("PRAGMA user_version").fetchone()[0] == 11
