from datetime import datetime, timedelta

import pytest

from app import config
from app import logic as lg
from app import reminders as rm
from test_todos import call, client, h, post  # noqa: F401  (comparte la BD y la limpieza)
from test_todos import clean_db  # noqa: F401

D = lambda s: datetime.strptime(s, "%Y-%m-%d %H:%M")  # noqa: E731


def test_next_after():
    first = D("2026-01-31 09:00")
    assert rm.next_after(first, "none", D("2026-01-30 10:00")) == first
    assert rm.next_after(first, "none", D("2026-01-31 09:00")) is None
    assert rm.next_after(first, "daily", D("2026-02-03 09:00")) == D("2026-02-04 09:00")
    assert rm.next_after(first, "daily", D("2026-02-03 08:59")) == D("2026-02-03 09:00")
    assert rm.next_after(first, "weekly", D("2026-02-01 00:00")) == D("2026-02-07 09:00")
    # Mensual el día 31: en febrero cae el 28 y en marzo vuelve al 31.
    assert rm.next_after(first, "monthly", D("2026-02-01 00:00")) == D("2026-02-28 09:00")
    assert rm.next_after(first, "monthly", D("2026-02-28 09:00")) == D("2026-03-31 09:00")
    assert rm.next_after(D("2024-02-29 08:00"), "yearly", D("2024-03-01 00:00")) == D("2025-02-28 08:00")
    # De lunes a viernes: del viernes salta al lunes; un primer aviso en sábado pasa al lunes.
    assert rm.next_after(D("2026-12-18 07:30"), "weekdays", D("2026-12-18 08:00")) == D("2026-12-21 07:30")
    assert rm.next_after(D("2026-12-19 07:30"), "weekdays", D("2026-12-01 00:00")) == D("2026-12-21 07:30")


def _future(days=1, hour="18:00"):
    return f"{(rm.now_local() + timedelta(days=days)).date()} {hour}"


def test_create_update_delete_and_validation():
    r = post("reminders", {"text": "Llamar al taller", "at": _future(), "repeat": "weekly"}).json()["reminder"]
    assert r["repeat_label"] == "Cada semana" and r["active"] and r["next_at"].endswith("T18:00")
    assert post("reminders", {"text": "x", "at": "2020-01-01 10:00"}).status_code == 422   # ya pasó
    assert post("reminders", {"text": "", "at": _future()}).status_code == 422               # sin texto ni ToDo
    assert post("reminders", {"text": "x", "at": "mañana"}).status_code == 422
    assert post("reminders", {"text": "x", "at": _future(), "repeat": "cada hora"}).status_code == 422
    r2 = post("reminders", {"id": r["id"], "at": _future(2, "09:15")}).json()["reminder"]
    assert r2["next_at"].endswith("T09:15") and r2["text"] == "Llamar al taller"
    assert len(client.get("/api/reminders", headers=h()).json()["reminders"]) == 1
    assert post("reminders/delete", {"id": r["id"]}).status_code == 200
    assert client.get("/api/reminders", headers=h()).json()["reminders"] == []
    assert client.get("/api/reminders", headers=h("2")).status_code == 403


def test_tick_sends_once_repeats_and_skips():
    todo = post("todos", {"title": "Pagar IBI", "horizon": "week", "note": "recibo"}).json()["todo"]
    at = _future(1, "10:00")
    once = post("reminders", {"text": "", "at": at, "todo_id": todo["id"]}).json()["reminder"]
    daily = post("reminders", {"text": "Pastilla", "at": at, "repeat": "daily"}).json()["reminder"]
    sent = []
    when = D(at)

    report = rm.tick(when, send=sent.append)
    assert sorted(report["sent"]) == sorted([once["id"], daily["id"]])
    by_text = {m["text"].splitlines()[0]: m for m in sent}
    assert by_text["⏰ Pagar IBI"]["buttons"][0]["args"] == {"todo_id": todo["id"], "done": True}
    assert "recibo" in by_text["⏰ Pagar IBI"]["text"]
    assert [b["text"] for b in by_text["⏰ Pastilla"]["buttons"]] == ["💤 Aplazar"] and "🔁 Cada día" in by_text["⏰ Pastilla"]["text"]

    # No se repite en la misma vuelta; el puntual queda terminado y el diario pasa a mañana.
    assert rm.tick(when + timedelta(minutes=1), send=sent.append)["sent"] == []
    assert lg.store.reminder(once["id"])["next_at"] is None
    assert lg.store.reminder(daily["id"])["next_at"] == (when + timedelta(days=1)).strftime(rm.FMT)

    # Si el bot falla, se reintenta en la siguiente vuelta.
    def boom(_):
        raise RuntimeError("bot caído")
    tomorrow = when + timedelta(days=1)
    assert rm.tick(tomorrow, send=boom)["failed"] == [daily["id"]]
    assert rm.tick(tomorrow + timedelta(minutes=1), send=sent.append)["sent"] == [daily["id"]]

    # Más de 12 h tarde: se salta y pasa a la siguiente vez.
    assert rm.tick(tomorrow + timedelta(days=1, hours=13), send=sent.append)["skipped"] == [daily["id"]]
    assert lg.store.reminder(daily["id"])["next_at"] == (tomorrow + timedelta(days=2)).strftime(rm.FMT)


def test_reminder_of_done_todo_is_not_sent():
    todo = post("todos", {"title": "Renovar DNI", "horizon": "month"}).json()["todo"]
    at = _future(1, "08:00")
    r = post("reminders", {"at": at, "todo_id": todo["id"]}).json()["reminder"]
    post("todos/done", {"id": todo["id"]})
    sent = []
    assert rm.tick(D(at), send=sent.append)["skipped"] == [r["id"]] and sent == []


def test_review_frequency_and_next(monkeypatch):
    from app import settings as st
    assert st.get()["review_enabled"] is False          # sin TODOS_REVIEW_TIME no hay repaso
    st.update({"review_enabled": True, "review_frequency": "monthly", "review_next_at": "2027-02-01 09:00"})
    sent = []
    # Sin objetivos ni ToDos a largo plazo no se envía nada, pero se programa el siguiente.
    assert not rm.tick(D("2027-02-01 09:00"), send=sent.append)["review"] and sent == []
    assert st.get()["review_next_at"] == "2027-03-01T09:00"
    post("goals", {"title": "Media maratón", "progress": 40, "target_date": "2027-06-01"})
    post("todos", {"title": "Ordenar trastero", "horizon": "long_term"})
    post("todos", {"title": "Comprar pilas", "horizon": "today"})
    assert not rm.tick(D("2027-03-01 08:59"), send=sent.append)["review"]          # aún no es la hora
    assert rm.tick(D("2027-03-01 09:00"), send=sent.append)["review"]
    assert not rm.tick(D("2027-03-01 10:00"), send=sent.append)["review"]          # una vez
    text = sent[-1]["text"]
    assert text.startswith("🧭 Repaso mensual") and "Media maratón (40%, para el 1/6/2027)" in text
    assert "Ordenar trastero" in text and "Comprar pilas" not in text and len(sent) == 1
    # Semanal: siete días después.
    st.update({"review_frequency": "weekly", "review_next_at": "2027-03-05 10:00"})
    assert rm.tick(D("2027-03-05 10:00"), send=sent.append)["review"]
    assert st.get()["review_next_at"] == "2027-03-12T10:00" and sent[-1]["text"].startswith("🧭 Repaso semanal")
    # Trimestral desde un día 31, con la Pi apagada meses: un solo envío y el siguiente en el futuro.
    st.update({"review_frequency": "quarterly", "review_next_at": "2027-03-31 10:00"})
    before = len(sent)
    assert rm.tick(D("2027-10-01 10:00"), send=sent.append)["review"] and len(sent) == before + 1
    assert st.get()["review_next_at"] == "2027-12-31T10:00"


def test_settings_api_and_validation():
    r = client.get("/api/settings", headers=h())
    assert r.status_code == 200 and r.json()["settings"]["nag_minutes"] == 10
    assert "weekly" in r.json()["review_frequencies"] and "date" not in r.json()["horizons"]
    ok = post("settings", {"nag_minutes": 5, "nag_max_hours": 2, "default_horizon": "week"})
    assert ok.status_code == 200 and ok.json()["settings"]["default_horizon"] == "week"
    for bad in ({"review_frequency": "daily"}, {"review_next_at": "2020-01-01 09:00"}, {"nag_minutes": 0},
                {"default_horizon": "date"}, {"otra": 1}, {"review_enabled": True}):
        assert post("settings", bad).status_code == 422, bad


def test_nag_uses_settings():
    from app import settings as st
    st.update({"nag_minutes": 5, "nag_max_hours": 0.5})
    r = post("reminders", {"text": "Sacar la basura", "at": _future(1, "21:00"), "urgent": True}).json()["reminder"]
    at = D(r["next_at"].replace("T", " "))
    sent = []
    rm.tick(at, send=sent.append)
    assert "cada 5 min" in sent[-1]["text"]
    assert rm.tick(at + timedelta(minutes=5), send=sent.append)["nagged"] == [r["id"]]
    # 0,5 h / 5 min = 6 insistencias como mucho.
    for k in range(2, 12):
        rm.tick(at + timedelta(minutes=5 * k), send=sent.append)
    assert len(sent) == 1 + 6


def test_reminder_tools():
    todo = call("add_todo", {"title": "Llamar a mamá", "horizon": "today"}).json()["result"]
    r = call("add_reminder", {"at": _future(1, "19:30"), "todo_id": todo["id"], "repeat": "semanal"}).json()["result"]
    assert r["todo"] == "Llamar a mamá" and r["repeat"] == "Cada semana" and r["when"].startswith("mañana")
    assert [x["id"] for x in call("list_reminders", {}).json()["result"]] == [r["id"]]
    changed = call("update_reminder", {"reminder_id": r["id"], "text": "Llamar a mamá (cumple)"}).json()["result"]
    assert changed["text"] == "Llamar a mamá (cumple)"
    assert call("update_reminder", {"reminder_id": r["id"], "delete": True}).json()["result"] == {"deleted": r["id"]}
    assert call("list_reminders", {}).json()["result"] == []


def test_reactivate_sent_reminder():
    at = _future(1, "10:00")
    r = post("reminders", {"text": "Revisar caldera", "at": at}).json()["reminder"]
    rm.tick(D(at), send=lambda m: None)
    assert lg.store.reminder(r["id"])["next_at"] is None                      # enviado: ya no queda
    assert post("reminders", {"id": r["id"], "text": "otro"}).json()["reminder"]["active"] is False  # sin fecha: sigue igual
    again = post("reminders", {"id": r["id"], "at": _future(2, "11:30")}).json()["reminder"]
    assert again["active"] and again["next_at"].endswith("T11:30") and again["text"] == "otro"
    assert post("reminders", {"id": r["id"], "at": "2020-01-01 10:00"}).status_code == 422


def _day(days):
    return (rm.now_local() + timedelta(days=days)).date().isoformat()


def test_dated_todo_groups_and_validation():
    near = post("todos", {"title": "ITV", "horizon": "date", "due_date": _day(1)}).json()["todo"]
    assert near["horizon"] == "date" and near["due_date"] == _day(1) and near["group"] == "tomorrow"
    far = post("todos", {"title": "Renovar pasaporte", "horizon": "date", "due_date": _day(80)}).json()["todo"]
    assert far["group"] == "long_term" and far["due_date"] == _day(80)          # lejano: en Largo plazo
    assert post("todos", {"title": "x", "horizon": "date"}).status_code == 422   # sin día
    assert post("todos", {"title": "x", "horizon": "date", "due_date": "2020-01-01"}).status_code == 422
    # Solo con el día también vale (pasa a fecha concreta) y se puede volver a una etiqueta normal.
    moved = post("todos", {"id": near["id"], "due_date": _day(3)}).json()["todo"]
    assert moved["horizon"] == "date" and moved["group"] == "next_3_days"
    assert post("todos", {"id": near["id"], "horizon": "week"}).json()["todo"]["horizon"] == "week"
    assert lg.group_for(_day(-1), rm.now_local().date(), "date") == "overdue"


def test_dated_todo_with_reminder_moves_with_it():
    t = post("todos", {"title": "Dentista", "horizon": "date", "due_date": _day(2), "remind_time": "17:30"}).json()["todo"]
    (r,) = [x for x in rm.list_reminders() if x["todo_id"] == t["id"]]
    assert r["next_at"] == f"{_day(2)}T17:30" and r["repeat"] == "none" and r["text"] == ""
    # Cambiar el día mueve el aviso a la misma hora; cambiar la hora lo mueve sin duplicarlo.
    post("todos", {"id": t["id"], "due_date": _day(5)})
    post("todos", {"id": t["id"], "remind_time": "09:00"})
    mine = [x for x in rm.list_reminders() if x["todo_id"] == t["id"]]
    assert len(mine) == 1 and mine[0]["next_at"] == f"{_day(5)}T09:00"
    assert post("todos", {"title": "x", "horizon": "date", "due_date": _day(1), "remind_time": "25:00"}).status_code == 422


def _mine(todo):
    return [x["next_at"] for x in rm.list_reminders() if x["todo_id"] == todo["id"] and x["active"]]


def test_optional_reminder_with_any_deadline():
    # Crear uno para hoy ya no avisa por su cuenta.
    assert _mine(post("todos", {"title": "Pan", "horizon": "today"}).json()["todo"]) == []
    # Sin día, el último del plazo; con día, el elegido.
    month = post("todos", {"title": "Factura", "horizon": "next_3_days", "remind_time": "09:00"}).json()["todo"]
    assert _mine(month) == [f"{_day(3)}T09:00"]
    t = post("todos", {"title": "Trastero", "horizon": "long_term", "remind_time": "10:00", "remind_date": _day(40)}).json()["todo"]
    assert _mine(t) == [f"{_day(40)}T10:00"]
    # Cambiarle el plazo no mueve un aviso puesto para otro día; quitarlo, sí lo quita.
    post("todos", {"id": t["id"], "horizon": "tomorrow"})
    assert _mine(t) == [f"{_day(40)}T10:00"]
    post("todos", {"id": t["id"], "remind_off": True})
    assert _mine(t) == []
    # Un aviso puesto para el día límite se mueve con él.
    m = post("todos", {"title": "Llamar", "horizon": "tomorrow", "remind_time": "11:00"}).json()["todo"]
    post("todos", {"id": m["id"], "horizon": "next_3_days"})
    assert _mine(m) == [f"{_day(3)}T11:00"]


def test_bad_reminder_does_not_create_the_todo():
    n = len(lg.list_todos())
    for bad in ({"horizon": "long_term", "remind_time": "09:00"}, {"horizon": "today", "remind_time": "00:00", "remind_date": _day(-1)}):
        assert post("todos", {"title": "x", **bad}).status_code == 422
    assert len(lg.list_todos()) == n


def test_reminder_can_add_todo():
    r = post("reminders", {"text": "Cumple de Mery", "at": f"{_day(10)} 09:00", "add_todo": True}).json()["reminder"]
    assert r["todo"]["title"] == "Cumple de Mery"
    todo = lg.get_todo(r["todo_id"])
    assert todo["horizon"] == "date" and todo["due_date"] == _day(10)
    assert post("reminders", {"text": "Pastilla", "at": f"{_day(1)} 09:00", "repeat": "daily",
                              "add_todo": True}).status_code == 422
    # Sin la casilla no se crea ToDo.
    plain = post("reminders", {"text": "Sacar la basura", "at": f"{_day(1)} 21:00"}).json()["reminder"]
    assert plain["todo_id"] is None


def test_bot_dated_todo():
    out = call("add_todo", {"title": "Llevar el coche", "horizon": "date", "due_date": _day(4),
                            "remind_time": "08:15"}).json()["result"]
    assert out["fecha_concreta"] and out["due_date"] == _day(4)
    assert [x["next_at"] for x in rm.list_reminders() if x["todo_id"] == out["id"]] == [f"{_day(4)}T08:15"]
    upd = call("update_todo", {"todo_id": out["id"], "due_date": _day(6)}).json()["result"]
    assert upd["due_date"] == _day(6)
    assert [x["next_at"] for x in rm.list_reminders() if x["todo_id"] == out["id"]] == [f"{_day(6)}T08:15"]


def test_urgent_reminder_nags_until_acked():
    at = _future(1, "10:00")
    r = post("reminders", {"text": "Sacar la lasaña del horno", "at": at, "urgent": True}).json()["reminder"]
    assert r["urgent"] and not r["waiting"]
    sent = []
    t0 = D(at)
    rm.tick(t0, send=sent.append)
    first = sent[-1]
    assert first["text"].startswith("🚨") and "cada 10 min" in first["text"]
    assert [o["args"] for o in first["buttons"][1]["options"]][0] == {"reminder_id": r["id"], "minutes": 30}
    assert first["buttons"][:1] == [{"text": "✅ Hecho", "tool": "todos__ack_reminder", "args": {"reminder_id": r["id"]},
                                 "done_text": "✅ Aviso confirmado"}]
    assert rm.get_reminder(r["id"])["waiting"] and rm.get_reminder(r["id"])["active"]
    assert rm.tick(t0 + timedelta(minutes=9), send=sent.append)["nagged"] == []          # aún no
    assert rm.tick(t0 + timedelta(minutes=10), send=sent.append)["nagged"] == [r["id"]]
    assert "aviso nº 2" in sent[-1]["text"]
    assert rm.tick(t0 + timedelta(minutes=20), send=sent.append)["nagged"] == [r["id"]]
    # El botón de Telegram llama a la tool: deja de insistir.
    assert call("ack_reminder", {"reminder_id": r["id"]}).json()["result"]["esperando_confirmacion"] is False
    assert rm.tick(t0 + timedelta(minutes=30), send=sent.append)["nagged"] == []
    assert len(sent) == 3


def test_urgent_todo_reminder_stops_when_done_and_has_limit(monkeypatch):
    t = post("todos", {"title": "Llamar al seguro", "horizon": "date", "due_date": _day(1),
                       "remind_time": "09:00", "remind_urgent": True}).json()["todo"]
    (r,) = [x for x in rm.list_reminders() if x["todo_id"] == t["id"]]
    assert r["urgent"]
    sent = []
    t0 = D(f"{_day(1)} 09:00")
    rm.tick(t0, send=sent.append)
    assert [b["text"] for b in sent[-1]["buttons"]] == ["✅ Hecho", "👀 Visto", "💤 Aplazar"]
    post("todos/done", {"id": t["id"]})                                      # hecho desde la web
    assert rm.tick(t0 + timedelta(minutes=10), send=sent.append)["nagged"] == []
    assert not rm.get_reminder(r["id"])["waiting"]

    # Límite: como mucho nag_max_hours (de Ajustes).
    from app import settings as st
    st.update({"nag_max_hours": 0.5})                                          # 3 insistencias de 10 min
    at = _future(2, "12:00")
    u = post("reminders", {"text": "Pastilla", "at": at, "urgent": True}).json()["reminder"]
    t1 = D(at)
    rm.tick(t1, send=sent.append)
    nags = [rm.tick(t1 + timedelta(minutes=10 * i), send=sent.append)["nagged"] for i in range(1, 6)]
    assert nags == [[u["id"]], [u["id"]], [u["id"]], [], []]
    # Quitar "urgente" o reprogramar también lo para.
    assert post("reminders", {"id": u["id"], "urgent": False}).json()["reminder"]["urgent"] is False


def test_done_or_seen_tidies_urgent_messages(monkeypatch):
    asked = []
    monkeypatch.setattr(rm, "tidy_messages", lambda rs: asked.append([r["id"] for r in rs if r["urgent"]]))
    todo = lg.save_todo(None, title="Pagar", horizon="long_term")
    at = (rm.now_local() + timedelta(days=1)).strftime("%Y-%m-%d %H:%M")
    urgent = rm.save_reminder(None, user_id="42", at=at, todo_id=todo["id"], urgent=True)
    normal = rm.save_reminder(None, user_id="42", at=at, todo_id=todo["id"], repeat="daily")
    assert rm.reminder_message(lg.store.reminder(urgent["id"]))["group"] == f"reminder:{urgent['id']}"
    assert "group" not in rm.reminder_message(lg.store.reminder(normal["id"]))
    rm.ack_reminder(urgent["id"])
    rm.set_todo_done(todo["id"], True)
    rm.set_todo_done(todo["id"], False)      # reabrirlo no borra nada
    assert asked == [[urgent["id"]], [urgent["id"]]]


@pytest.fixture
def clock(monkeypatch):
    """Reloj que se mueve a mano: lo que se aplaza se cuenta desde esa hora."""
    class Clock:
        now = rm.now_local()
    monkeypatch.setattr(rm, "now_local", lambda: Clock.now)
    return Clock


def test_snooze_urgent_stops_nagging_and_comes_back(clock):
    todo = lg.save_todo(None, title="Llamar", horizon="long_term")
    at = _future(1, "10:00")
    r = rm.save_reminder(None, user_id="42", at=at, todo_id=todo["id"], urgent=True)
    sent = []
    t0 = clock.now = D(at)
    rm.tick(t0, send=sent.append)
    clock.now = t0 + timedelta(minutes=5)
    out = call("snooze_reminder", {"reminder_id": r["id"], "minutes": 60}).json()["result"]
    assert out["button_pending"] and out["button_text"].startswith("💤 Aplazado: ") and out["button_text"].endswith("11:05")
    r = rm.get_reminder(r["id"])
    assert r["snoozed"] and r["active"] and not r["waiting"] and r["next_at"].endswith("T11:05")
    for m in (10, 30, 64):
        report = rm.tick(t0 + timedelta(minutes=m), send=sent.append)
        assert not report["sent"] and not report["nagged"]
    assert rm.tick(t0 + timedelta(minutes=65), send=sent.append)["sent"] == [r["id"]]
    assert "aviso nº" not in sent[-1]["text"] and sent[-1]["buttons"][-1]["text"] == "💤 Aplazar"
    assert rm.tick(t0 + timedelta(minutes=75), send=sent.append)["nagged"] == [r["id"]]      # vuelve a insistir
    assert len(sent) == 3
    # Hecho mientras está aplazado: no vuelve, y ya no se puede aplazar.
    rm.snooze_reminder(r["id"], minutes=30)
    rm.set_todo_done(todo["id"], True)
    assert rm.tick(t0 + timedelta(minutes=120), send=sent.append)["sent"] == [] and len(sent) == 3
    assert not rm.get_reminder(r["id"])["active"]
    assert post("todos/done", {"id": todo["id"]}).status_code == 200
    with pytest.raises(rm.ServiceError):
        rm.snooze_reminder(r["id"], minutes=30)


def test_snooze_normal_survives_failures_and_long_downtime(clock):
    at = _future(1, "10:00")
    r = rm.save_reminder(None, user_id="42", at=at, text="Regar")
    sent = []
    t0 = clock.now = D(at)
    rm.tick(t0, send=sent.append)
    assert not rm.get_reminder(r["id"])["active"]
    assert rm.snooze_reminder(r["id"], tomorrow_at="09:00")["next_at"] == f"{t0.date() + timedelta(days=1)}T09:00"

    def broken(_):
        raise RuntimeError("sin red")
    late = t0 + timedelta(days=3)                       # la Pi apagada más de 12 h: llega igual
    assert rm.tick(late, send=broken)["failed"] == [r["id"]]
    assert rm.tick(late, send=sent.append)["sent"] == [r["id"]]
    assert rm.tick(late, send=sent.append)["sent"] == [] and not rm.get_reminder(r["id"])["active"]


def test_snooze_keeps_the_series(clock):
    at = _future(1, "10:00")
    r = rm.save_reminder(None, user_id="42", at=at, text="Pastilla", repeat="daily")
    sent = []
    t0 = clock.now = D(at)
    rm.tick(t0, send=sent.append)
    s = rm.snooze_reminder(r["id"], minutes=30)
    assert s["next_at"].endswith("T10:30") and s["series_at"] == f"{t0.date() + timedelta(days=1)}T10:00"
    # Cambiar solo el texto (la web reenvía la hora de la serie) no pierde el aplazado.
    assert rm.save_reminder(r["id"], user_id="42", text="Pastillas", at=s["series_at"])["snoozed"]
    rm.tick(t0 + timedelta(minutes=30), send=sent.append)
    s = rm.get_reminder(r["id"])
    assert len(sent) == 2 and not s["snoozed"] and s["next_at"] == s["series_at"]
    # Si el siguiente de la serie llega antes, sustituye al aplazado: no llegan los dos.
    rm.snooze_reminder(r["id"], minutes=60 * 24 + 60)
    assert rm.tick(t0 + timedelta(days=1), send=sent.append)["sent"] == [r["id"]]
    assert rm.tick(t0 + timedelta(days=1, hours=2), send=sent.append)["sent"] == [] and len(sent) == 3


def test_snooze_validation_and_todo_edits(clock):
    todo = lg.save_todo(None, title="Pagar", horizon="date", due_date=_day(1))
    at = f"{_day(1)} 10:00"
    r = rm.save_reminder(None, user_id="42", at=at, todo_id=todo["id"])
    clock.now = D(at)
    rm.tick(clock.now, send=lambda m: None)
    for bad in ({}, {"minutes": 0}, {"minutes": 5, "tomorrow_at": "09:00"}, {"at": "2020-01-01 10:00"}, {"tomorrow_at": "25:00"}):
        with pytest.raises(rm.ServiceError):
            rm.snooze_reminder(r["id"], **bad)
    with pytest.raises(rm.ServiceError):
        rm.snooze_reminder(9999, minutes=5)
    rm.snooze_reminder(r["id"], at=f"{_day(2)} 12:00")
    rm.save_todo(todo["id"], horizon="date", due_date=_day(4))           # mover el ToDo no toca lo aplazado
    assert rm.get_reminder(r["id"])["next_at"] == f"{_day(2)}T12:00"
    rm.save_todo(todo["id"], remind_time="08:00", remind_date=_day(3))   # otra hora de aviso sí lo sustituye
    moved = rm.get_reminder(r["id"])
    assert moved["next_at"] == f"{_day(3)}T08:00" and not moved["snoozed"]
