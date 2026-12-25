"""Avisos por Telegram a un día y hora, y el repaso mensual de Objetivos y ToDos a largo plazo.

Un hilo revisa cada 30 s qué avisos tocan (`tick`). Las horas se guardan en hora local ('YYYY-MM-DDTHH:MM'),
así "cada día a las 9:00" sigue a las 9:00 tras el cambio de hora. Si el servicio estuvo parado, los avisos
pendientes se envían al volver si no han pasado más de LATE_LIMIT; si no, se saltan hasta la siguiente vez.
"""

from __future__ import annotations

import calendar
import logging
import threading
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import requests

from svc_common import INTERNAL_TOKEN_HEADER, ServiceError

from . import config
from . import logic as lg
from . import settings as st

logger = logging.getLogger(__name__)

REPEATS = {
    "none": "Una vez",
    "daily": "Cada día",
    "weekdays": "De lunes a viernes",
    "weekly": "Cada semana",
    "monthly": "Cada mes",
    "yearly": "Cada año",
}
REPEAT_ALIASES = {
    "una vez": "none", "once": "none", "no": "none", "diario": "daily", "cada día": "daily", "cada dia": "daily",
    "laborables": "weekdays", "entre semana": "weekdays", "semanal": "weekly", "cada semana": "weekly",
    "mensual": "monthly", "cada mes": "monthly", "anual": "yearly", "cada año": "yearly",
}
FMT = "%Y-%m-%dT%H:%M"
LATE_LIMIT = timedelta(hours=12)
TICK_S = 30
_WEEKDAYS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def now_local() -> datetime:
    return datetime.now(ZoneInfo(config.TIMEZONE)).replace(tzinfo=None, second=0, microsecond=0)


def parse_at(value: str) -> datetime:
    """'2026-12-24 18:00' o '2026-12-24T18:00' (hora local)."""
    try:
        return datetime.strptime(value.strip().replace(" ", "T")[:16], FMT)
    except (ValueError, AttributeError):
        raise ServiceError("invalid_arguments", "La fecha y hora debe ser 'YYYY-MM-DD HH:MM'.", 422)


def clean_repeat(value: str | None) -> str:
    key = (value or "none").strip().lower()
    key = REPEAT_ALIASES.get(key, key)
    if key not in REPEATS:
        raise ServiceError("invalid_arguments", f"Repetición no válida: {value}. Opciones: {', '.join(REPEATS)}", 422)
    return key


def _add_months(d: datetime, months: int, day: int) -> datetime:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    return d.replace(year=year, month=month, day=min(day, calendar.monthrange(year, month)[1]))


def next_after(first: datetime, repeat: str, after: datetime) -> datetime | None:
    """Primera vez estrictamente posterior a `after` (None si un aviso puntual ya pasó)."""
    if first > after:
        if repeat == "weekdays":
            while first.weekday() >= 5:
                first += timedelta(days=1)
        return first
    if repeat == "none":
        return None
    if repeat in ("daily", "weekdays", "weekly"):
        step = 7 if repeat == "weekly" else 1
        n = (after - first).days // step + 1
        candidate = first + timedelta(days=n * step)
        while candidate <= after:
            candidate += timedelta(days=step)
        if repeat == "weekdays":
            while candidate.weekday() >= 5:
                candidate += timedelta(days=1)
        return candidate
    months = 12 if repeat == "yearly" else 1
    n = ((after.year - first.year) * 12 + after.month - first.month) // months
    while True:
        candidate = _add_months(first, n * months, first.day)
        if candidate > after:
            return candidate
        n += 1


def describe(r: dict) -> dict:
    """Aviso con textos listos para la web y el bot."""
    out = dict(r)
    out["repeat_label"] = REPEATS[r["repeat"]]
    out["urgent"] = bool(r.get("urgent"))
    out["waiting"] = r.get("nag_at") is not None   # urgente enviado y sin confirmar: sigue insistiendo
    # next_at es siempre el próximo envío real; series_at, el de la repetición sin contar el aplazado.
    snooze = out.pop("snooze_at", None)
    out["snoozed"] = snooze is not None
    out["series_at"] = r["next_at"]
    out["next_at"] = min(filter(None, (snooze, r["next_at"])), default=None)
    out["active"] = out["next_at"] is not None or out["waiting"]
    if r.get("todo_id"):
        todo = lg.store.todo(r["todo_id"])
        out["todo"] = {"id": todo["id"], "title": todo["title"], "done": todo["done_at"] is not None} if todo else None
    else:
        out["todo"] = None
    return out


def when_text(at: str | None) -> str:
    if not at:
        return "ya enviado"
    d = datetime.strptime(at, FMT)
    today = now_local().date()
    day = ("hoy" if d.date() == today else "mañana" if d.date() == today + timedelta(days=1)
           else f"{_WEEKDAYS[d.weekday()]} {d.day}/{d.month}" + (f"/{d.year}" if d.year != today.year else ""))
    return f"{day} a las {d:%H:%M}"


# --- Alta, cambios y borrado ------------------------------------------------------------------

def list_reminders(include_finished: bool = True) -> list[dict]:
    return [describe(r) for r in lg.store.reminders(include_finished)]


def get_reminder(reminder_id: int) -> dict:
    r = lg.store.reminder(reminder_id)
    if r is None:
        raise ServiceError("not_found", f"No existe el aviso {reminder_id}", 404)
    return describe(r)


def save_reminder(reminder_id: int | None, *, user_id: str, text: str | None = None, at: str | None = None,
                  repeat: str | None = None, todo_id: int | None | object = lg._UNSET,
                  source: str = "web", add_todo: bool = False, urgent: bool | None = None) -> dict:
    """Crea o cambia un aviso. add_todo (solo al crear, sin ToDo y sin repetición): crea también un ToDo
    con fecha concreta el día del aviso, ya ligado."""
    current = lg.store.reminder(reminder_id) if reminder_id is not None else None
    if reminder_id is not None and current is None:
        raise ServiceError("not_found", f"No existe el aviso {reminder_id}", 404)
    fields: dict = {}
    if text is not None:
        text = " ".join(text.split())
        if len(text) > 300:
            raise ServiceError("invalid_arguments", "El texto del aviso es demasiado largo (máx. 300).", 422)
        fields["text"] = text
    if todo_id is not lg._UNSET:
        if todo_id is not None:
            lg.get_todo(int(todo_id))   # 404 si no existe
        fields["todo_id"] = todo_id
    if repeat is not None:
        fields["repeat"] = clean_repeat(repeat)
    if urgent is not None:
        fields["urgent"] = int(bool(urgent))
        if not urgent:
            fields.update(nag_at=None, nag_count=0)
    if at is not None:
        fields["first_at"] = parse_at(at).strftime(FMT)

    final_text = fields.get("text", current["text"] if current else "")
    final_todo = fields.get("todo_id", current["todo_id"] if current else None)
    if not final_text and not final_todo:
        raise ServiceError("invalid_arguments", "Escribe qué hay que recordar o elige un ToDo.", 422)
    if current is None:
        if "first_at" not in fields:
            raise ServiceError("invalid_arguments", "Falta el día y la hora del aviso.", 422)
        fields.setdefault("repeat", "none")
        fields.update(user_id=user_id, source=source)

    if {"first_at", "repeat"} & fields.keys() or current is None:
        first = datetime.strptime(fields.get("first_at", current["first_at"] if current else ""), FMT)
        rep = fields.get("repeat", current["repeat"] if current else "none")
        nxt = next_after(first, rep, now_local() - timedelta(minutes=1))
        if nxt is None:
            raise ServiceError("invalid_arguments", "Esa hora ya ha pasado: elige una fecha futura.", 422)
        fields["next_at"] = nxt.strftime(FMT)
        if current is None or fields["next_at"] != current["next_at"]:
            fields["snooze_at"] = None            # con otra hora, el aplazado ya no cuenta
        fields.update(nag_at=None, nag_count=0)   # reprogramado: deja de insistir en el envío anterior
    if add_todo and current is None and not fields.get("todo_id"):
        if fields["repeat"] != "none":
            raise ServiceError("invalid_arguments", "Solo los avisos de una vez pueden crear un ToDo.", 422)
        todo = lg.save_todo(None, title=fields["text"], horizon="date", due_date=fields["next_at"][:10], source=source)
        fields["todo_id"] = todo["id"]
    saved = lg.store.save_reminder(reminder_id, fields)
    return get_reminder(saved)


def _clean_time(value: str) -> str:
    try:
        return datetime.strptime(value.strip(), "%H:%M").strftime("%H:%M")
    except ValueError:
        raise ServiceError("invalid_arguments", "La hora del aviso debe ser HH:MM.", 422) from None


def _final_due(before: dict | None, horizon: str | None, due_date: str | None) -> str | None:
    """Fecha límite con la que quedará el ToDo, para comprobar el aviso antes de guardar nada."""
    if due_date and horizon is None:
        horizon = "date"
    if horizon is None:
        return before["due_date"] if before else None
    if lg.resolve_horizon(horizon) == "date":
        return lg.check_date(due_date) or (before["due_date"] if before else None)
    return lg.due_for(lg.resolve_horizon(horizon))


def save_todo(todo_id: int | None, *, remind_time: str | None = None, remind_date: str | None = None,
              remind_urgent: bool | None = None, remind_off: bool = False,
              user_id: str | None = None, **kwargs) -> dict:
    """Guarda un ToDo y mantiene su aviso (opcional, con cualquier plazo):
    - remind_time ('HH:MM') y remind_date: crea el aviso, o mueve el que ya tenga (de una vez). Sin
      remind_date vale la fecha límite; un ToDo a largo plazo no tiene, así que ahí hace falta.
    - remind_off: quita sus avisos de una vez pendientes.
    - si cambia la fecha límite, los avisos puestos para ese día se mueven con ella."""
    before = lg.store.todo(todo_id) if todo_id is not None else None
    at = None
    if remind_time and not remind_off:
        day = lg.check_date(remind_date) or _final_due(before, kwargs.get("horizon"), kwargs.get("due_date"))
        if not day:
            raise ServiceError("invalid_arguments", "Elige el día del aviso: este ToDo no tiene fecha.", 422)
        at = f"{day} {_clean_time(remind_time)}"
        if parse_at(at) < now_local():      # antes de guardar: si no, el ToDo se crearía sin su aviso
            raise ServiceError("invalid_arguments", "La hora del aviso ya ha pasado: elige otra.", 422)
    todo = lg.save_todo(todo_id, **kwargs)
    pending = [r for r in lg.store.reminders(include_finished=False)
               if r["todo_id"] == todo["id"] and r["repeat"] == "none"]
    if remind_off:
        for r in pending:
            lg.store.delete_reminder(r["id"])
    elif at:
        if pending:
            save_reminder(pending[0]["id"], user_id=user_id or pending[0]["user_id"], at=at, urgent=remind_urgent)
        else:
            save_reminder(None, user_id=user_id or next(iter(sorted(config.USER_IDS)), ""), at=at,
                          todo_id=todo["id"], source=kwargs.get("source", "web"), urgent=remind_urgent)
    else:
        if remind_urgent is not None and pending:
            save_reminder(pending[0]["id"], user_id=pending[0]["user_id"], urgent=remind_urgent)
        if before and todo["due_date"] and before["due_date"] != todo["due_date"]:
            for r in pending:
                if r["next_at"] is None:        # aplazado: manda la hora que se eligió
                    continue
                moved = f"{todo['due_date']} {r['next_at'][11:16]}"
                if r["next_at"][:10] == before["due_date"] and parse_at(moved) > now_local():
                    save_reminder(r["id"], user_id=r["user_id"], at=moved)
    return lg.get_todo(todo["id"])


def ack_reminder(reminder_id: int) -> dict:
    """Confirma un aviso urgente: deja de repetirse (hasta su próximo envío, si se repite)."""
    r = get_reminder(reminder_id)
    lg.store.set_nag(reminder_id, None, 0)
    lg.store.save_reminder(reminder_id, {"snooze_at": None})
    tidy_messages([r])
    return get_reminder(reminder_id)


def snooze_reminder(reminder_id: int, *, minutes: int | None = None, at: str | None = None,
                    tomorrow_at: str | None = None) -> dict:
    """Aplaza un aviso: deja de insistir y vuelve a enviarse, entero, a la hora elegida. Si se repite, la serie sigue igual."""
    r = get_reminder(reminder_id)
    if r["todo_id"] and (r["todo"] is None or r["todo"]["done"]):
        raise ServiceError("invalid_arguments", "Ese ToDo ya está hecho o borrado.", 422)
    now = now_local()
    if sum(v is not None for v in (minutes, at, tomorrow_at)) != 1:
        raise ServiceError("invalid_arguments", "Indica hasta cuándo: minutes, at o tomorrow_at.", 422)
    if minutes is not None:
        if not 1 <= int(minutes) <= 366 * 24 * 60:
            raise ServiceError("invalid_arguments", "Los minutos deben estar entre 1 y un año.", 422)
        until = now + timedelta(minutes=int(minutes))
    elif at is not None:
        until = parse_at(at)
    else:
        until = parse_at(f"{now.date() + timedelta(days=1)} {_clean_time(tomorrow_at)}")
    if until <= now:
        raise ServiceError("invalid_arguments", "Esa hora ya ha pasado: elige una fecha futura.", 422)
    fields = {"snooze_at": until.strftime(FMT), "nag_at": None, "nag_count": 0}
    if r["repeat"] == "none":
        fields["next_at"] = None      # de una vez y aún sin enviar: aplazarlo es moverlo
    lg.store.save_reminder(reminder_id, fields)
    return get_reminder(reminder_id)


def recently_sent(r: dict, hours: int = 12) -> bool:
    return bool(r["last_sent_at"]) and datetime.now(UTC) - datetime.fromisoformat(r["last_sent_at"]) < timedelta(hours=hours)


def set_todo_done(todo_id: int, done: bool) -> dict:
    """Marca el ToDo y, si tenía avisos urgentes, deja en Telegram solo el último mensaje de cada uno."""
    todo = lg.set_done(todo_id, done)
    if done:
        tidy_messages([r for r in lg.store.reminders() if r["todo_id"] == todo_id])
    return todo


def _grouped(r: dict) -> bool:
    """Avisos que pueden dejar varios mensajes de lo mismo: los urgentes y los aplazados de una sola vez.
    Uno normal que se repite no: el de ayer y el de hoy son cosas distintas."""
    return bool(r.get("urgent")) or r["repeat"] == "none"


def message_group(reminder_id: int) -> str:
    return f"reminder:{reminder_id}"


def tidy_messages(reminders: list[dict]) -> None:
    """Pide al bot que borre las repeticiones. En segundo plano: completar no espera a Telegram ni falla por él."""
    pending = [r for r in reminders if _grouped(r)]
    if pending and config.BOT_URL:
        threading.Thread(target=_post_tidy, args=(pending,), daemon=True).start()


def _post_tidy(reminders: list[dict]) -> None:
    for r in reminders:
        try:
            requests.post(f"{config.BOT_URL}/notify/tidy", json={"user_id": r["user_id"], "group": message_group(r["id"])},
                          headers={INTERNAL_TOKEN_HEADER: config.INTERNAL_TOKEN}, timeout=30).raise_for_status()
        except Exception:
            logger.exception("[Avisos] no se pudieron borrar las repeticiones del aviso %s", r["id"])


def delete_reminder(reminder_id: int) -> None:
    get_reminder(reminder_id)
    lg.store.delete_reminder(reminder_id)


# --- Envío ----------------------------------------------------------------------------------

def _post_notify(payload: dict) -> None:
    requests.post(f"{config.BOT_URL}/notify", json=payload,
                  headers={INTERNAL_TOKEN_HEADER: config.INTERNAL_TOKEN}, timeout=10).raise_for_status()


def done_button(todo_id: int) -> dict:
    """Botón de Telegram que marca el ToDo como hecho (lo ejecuta el bot como el usuario)."""
    return {"text": "✅ Hecho", "tool": "todos__update_todo", "args": {"todo_id": todo_id, "done": True},
            "done_text": "✅ ToDo marcado como hecho"}


def ack_button(reminder_id: int, text: str = "✅ Hecho") -> dict:
    """Botón que confirma un aviso urgente: deja de insistir."""
    return {"text": text, "tool": "todos__ack_reminder", "args": {"reminder_id": reminder_id},
            "done_text": "✅ Aviso confirmado"}


SNOOZE_OPTIONS = [("30 min", {"minutes": 30}), ("1 hora", {"minutes": 60}), ("3 horas", {"minutes": 180}),
                  ("Mañana a las 9:00", {"tomorrow_at": "09:00"})]


def snooze_button(reminder_id: int) -> dict:
    """Botón que abre las opciones para aplazar, en el mismo mensaje."""
    return {"text": "💤 Aplazar", "options": [
        {"text": label, "tool": "todos__snooze_reminder", "args": {"reminder_id": reminder_id, **args},
         "done_text": "💤 Aviso aplazado"} for label, args in SNOOZE_OPTIONS]}


def reminder_message(r: dict, nag: int = 0) -> dict | None:
    """Texto y botones del aviso (nag = número de insistencia de un urgente; 0 = el envío normal).
    None si su ToDo ya está hecho o borrado (no tiene sentido avisar)."""
    lines, buttons = [], []
    icon = "🚨" if r.get("urgent") else "⏰"
    if r["todo_id"]:
        todo = lg.store.todo(r["todo_id"])
        if todo is None or todo["done_at"]:
            return None
        lines.append(f"{icon} {r['text'] or todo['title']}")
        if r["text"]:
            lines.append(f"📌 ToDo: {todo['title']}")
        if todo["note"]:
            lines.append(todo["note"])
        buttons.append(done_button(todo["id"]))
        if r.get("urgent"):
            buttons.append(ack_button(r["id"], "👀 Visto"))
    else:
        lines.append(f"{icon} {r['text']}")
        if r.get("urgent"):
            buttons.append(ack_button(r["id"]))
    buttons.append(snooze_button(r["id"]))
    if r["repeat"] != "none" and not nag:
        lines.append(f"🔁 {REPEATS[r['repeat']]}")
    if r.get("urgent"):
        lines.append(f"Urgente: te lo repito cada {st.get()['nag_minutes']} min hasta que lo confirmes"
                     + (f" (aviso nº {nag + 1})." if nag else "."))
    message = {"user_id": r["user_id"], "text": "\n".join(lines), "buttons": buttons}
    if _grouped(r):
        message["group"] = message_group(r["id"])
    return message


def review_message(frequency: str = "monthly") -> str | None:
    goals = [g for g in lg.list_goals() if not g["done_at"]]
    long_term = [t for t in lg.list_todos() if t["group"] == "long_term"]
    if not goals and not long_term:
        return None
    lines = [f"🧭 Repaso {st.REVIEW_TITLES.get(frequency, 'mensual')}",
             "Buen momento para revisar tus Objetivos y los ToDos a largo plazo."]
    if goals:
        lines += ["", "🎯 Objetivos"]
        for g in goals:
            extra = []
            if g["progress"] is not None:
                extra.append(f"{g['progress']}%")
            if g["target_date"]:
                d = date.fromisoformat(g["target_date"])
                extra.append(f"para el {d.day}/{d.month}/{d.year}")
            lines.append(f"  • {g['title']}" + (f" ({', '.join(extra)})" if extra else ""))
    if long_term:
        lines += ["", "🗂 ToDos a largo plazo"]
        lines += [f"  • {t['title']}" for t in long_term]
    lines += ["", "¿Alguno ya está hecho, se puede concretar con fecha o sobra? Dímelo aquí o en la web."]
    return "\n".join(lines)


def tick(now: datetime | None = None, send=_post_notify) -> dict:
    """Envía los avisos que tocan y, cuando llega su momento, el repaso. Devuelve qué ha hecho."""
    now = now or now_local()
    now_s = now.strftime(FMT)
    report = {"sent": [], "skipped": [], "failed": [], "review": False}
    cfg = st.get()
    nag_minutes = max(int(cfg["nag_minutes"]), 1)
    for r in lg.store.due_reminders(now_s):
        due = datetime.strptime(r["next_at"], FMT)
        nxt = next_after(datetime.strptime(r["first_at"], FMT), r["repeat"], now)
        nxt_s = nxt.strftime(FMT) if nxt else None
        message = reminder_message(r)
        if message is None or now - due > LATE_LIMIT:
            report["skipped"].append(r["id"])
            lg.store.mark_reminder_sent(r["id"], nxt_s, sent=False)
            continue
        try:
            send(message)
        except Exception:
            # Se reintenta en la siguiente vuelta (hasta LATE_LIMIT).
            logger.exception("[Avisos] no se pudo enviar el aviso %s", r["id"])
            report["failed"].append(r["id"])
            continue
        lg.store.mark_reminder_sent(r["id"], nxt_s, sent=True)
        report["sent"].append(r["id"])
        if r.get("urgent"):
            lg.store.set_nag(r["id"], (now + timedelta(minutes=nag_minutes)).strftime(FMT), 0)

    # Aplazados: se envían como la primera vez. Sin LATE_LIMIT: si la Pi estuvo apagada, llegan al volver.
    for r in lg.store.snoozed_reminders(now_s):
        message = reminder_message(r)
        if message is None:                      # ToDo hecho o borrado mientras tanto
            lg.store.save_reminder(r["id"], {"snooze_at": None})
            report["skipped"].append(r["id"])
            continue
        try:
            send(message)
        except Exception:
            logger.exception("[Avisos] no se pudo enviar el aviso aplazado %s", r["id"])
            report["failed"].append(r["id"])
            continue
        lg.store.mark_reminder_sent(r["id"], r["next_at"], sent=True)
        report["sent"].append(r["id"])
        if r.get("urgent"):
            lg.store.set_nag(r["id"], (now + timedelta(minutes=nag_minutes)).strftime(FMT), 0)

    # Urgentes sin confirmar: se repiten cada nag_minutes (durante nag_max_hours como mucho).
    report["nagged"] = []
    max_nags = int(cfg["nag_max_hours"] * 60 // nag_minutes)
    for r in lg.store.nagging_reminders(now_s):
        message = reminder_message(r, nag=r["nag_count"] + 1)
        if message is None or r["nag_count"] >= max_nags:
            lg.store.set_nag(r["id"], None, 0)   # ToDo hecho por otro lado, o ya se insistió bastante
            continue
        try:
            send(message)
        except Exception:
            logger.exception("[Avisos] no se pudo reenviar el aviso urgente %s", r["id"])
            report["failed"].append(r["id"])
            continue
        lg.store.set_nag(r["id"], (now + timedelta(minutes=nag_minutes)).strftime(FMT), r["nag_count"] + 1)
        report["nagged"].append(r["id"])

    # Repaso: cuando llega review_next_at se envía y se programa el siguiente según la frecuencia.
    if cfg["review_enabled"] and cfg["review_next_at"] and now_s >= cfg["review_next_at"]:
        text = review_message(cfg["review_frequency"])
        try:
            if text:
                for user_id in sorted(config.USER_IDS):
                    send({"user_id": user_id, "text": text, "buttons": []})
            report["review"] = bool(text)
        except Exception:
            logger.exception("[Avisos] no se pudo enviar el repaso")
        else:
            nxt = datetime.strptime(cfg["review_next_at"], FMT)
            while nxt <= now:   # si la Pi estuvo apagada varias veces seguidas, uno solo y al siguiente
                nxt = st.advance(nxt, cfg["review_frequency"], cfg["review_day"])
            st.set_review_next(nxt.strftime(FMT))
    return report


class Scheduler:
    """Hilo que llama a `tick` cada TICK_S segundos mientras el servicio está en marcha."""

    def __init__(self, extra=()):
        self._extra = list(extra)   # otras revisiones en cada vuelta (cumpleaños); si una falla, las demás siguen
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="reminders", daemon=True)

    def start(self) -> None:
        self._thread.start()
        cfg = st.get()
        logger.info("[Avisos] en marcha (cada %s s; próximo repaso %s: %s)", TICK_S,
                    st.REVIEW_TITLES[cfg["review_frequency"]],
                    cfg["review_next_at"] if cfg["review_enabled"] else "desactivado")

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                report = tick()
                if report["sent"] or report["nagged"] or report["review"]:
                    logger.info("[Avisos] enviados %s, insistencias %s%s", report["sent"], report["nagged"],
                                " + repaso" if report["review"] else "")
            except Exception:
                logger.exception("[Avisos] fallo revisando avisos")
            for check in self._extra:
                try:
                    report = check()
                    if any(report.values()):
                        logger.info("[Avisos] %s: %s", check.__module__.rsplit(".", 1)[-1], report)
                except Exception:
                    logger.exception("[Avisos] fallo en %s", check.__module__)
            self._stop.wait(TICK_S)
