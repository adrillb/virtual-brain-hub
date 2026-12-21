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
