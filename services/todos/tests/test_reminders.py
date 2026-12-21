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
    assert by_text["⏰ Pastilla"]["buttons"] == [] and "🔁 Cada día" in by_text["⏰ Pastilla"]["text"]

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


def test_monthly_review(monkeypatch):
    monkeypatch.setattr(config, "REVIEW_DAY", 1)
    monkeypatch.setattr(config, "REVIEW_TIME", "09:00")
    sent = []
    # Sin objetivos ni ToDos a largo plazo no se envía nada (pero cuenta como hecho ese mes).
    assert not rm.tick(D("2027-01-01 09:00"), send=sent.append)["review"]
    post("goals", {"title": "Media maratón", "progress": 40, "target_date": "2027-06-01"})
    post("todos", {"title": "Ordenar trastero", "horizon": "long_term"})
    post("todos", {"title": "Comprar pilas", "horizon": "today"})
    assert not rm.tick(D("2027-02-01 08:59"), send=sent.append)["review"]          # aún no es la hora
    assert rm.tick(D("2027-02-01 09:00"), send=sent.append)["review"]
    assert not rm.tick(D("2027-02-01 10:00"), send=sent.append)["review"]          # una vez al mes
    text = sent[-1]["text"]
    assert "Media maratón (40%, para el 1/6/2027)" in text and "Ordenar trastero" in text
    assert "Comprar pilas" not in text and len(sent) == 1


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
    assert post("todos", {"title": "x", "horizon": "week", "remind_time": "09:00"}).status_code == 422
    assert post("todos", {"title": "x", "horizon": "date", "due_date": _day(1), "remind_time": "25:00"}).status_code == 422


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
    assert first["buttons"] == [{"text": "✅ Hecho", "tool": "todos__ack_reminder", "args": {"reminder_id": r["id"]},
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
    assert [b["text"] for b in sent[-1]["buttons"]] == ["✅ Hecho", "👀 Visto"]
    post("todos/done", {"id": t["id"]})                                      # hecho desde la web
    assert rm.tick(t0 + timedelta(minutes=10), send=sent.append)["nagged"] == []
    assert not rm.get_reminder(r["id"])["waiting"]

    # Límite: como mucho NAG_MAX_HOURS.
    monkeypatch.setattr(config, "NAG_MAX_HOURS", 0.5)                         # 3 insistencias de 10 min
    at = _future(2, "12:00")
    u = post("reminders", {"text": "Pastilla", "at": at, "urgent": True}).json()["reminder"]
    t1 = D(at)
    rm.tick(t1, send=sent.append)
    nags = [rm.tick(t1 + timedelta(minutes=10 * i), send=sent.append)["nagged"] for i in range(1, 6)]
    assert nags == [[u["id"]], [u["id"]], [u["id"]], [], []]
    # Quitar "urgente" o reprogramar también lo para.
    assert post("reminders", {"id": u["id"], "urgent": False}).json()["reminder"]["urgent"] is False
