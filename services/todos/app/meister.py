"""ToDos enlazados con una tarea de MeisterTask, siempre a través de la API de tasks-svc.

- Al crear la tarea se copian título, nota y lo que falte de la lista de control. La fecha y la hora se eligen en ese
  momento; se proponen la fecha límite y la hora del aviso de ese día. Elegir otras no cambia el ToDo.
- Después, cada vuelta del hilo de avisos (`tick`) manda a la tarea lo que haya cambiado en el ToDo: título, nota,
  fecha (con la hora de su aviso) y si está hecho. Se compara con lo último enviado, así que si MeisterTask no responde se reintenta solo.
- De vuelta solo viene si se ha completado allí. Si la tarea ya no existe, el ToDo se queda y se suelta el enlace.
- Borrar el ToDo no toca la tarea.
"""

from __future__ import annotations

import logging
import threading
import time

import requests

from svc_common import INTERNAL_TOKEN_HEADER, USER_ID_HEADER, ServiceError

from . import config
from . import logic as lg
from . import reminders as rm

logger = logging.getLogger(__name__)

CHECK_S = 300           # cada cuánto se mira si se han completado allí
RETRY_S = 300           # espera tras un fallo antes de volver a intentarlo
LAST_SECTION = "meister_section"
_lock = threading.Lock()        # crear y sincronizar, de uno en uno: un doble toque no crea dos tareas
_next_check = 0.0
_retry_at: dict[int, float] = {}


def _call(method: str, path: str, user_id: str, **kwargs) -> dict:
    if not config.TASKS_URL:
        raise ServiceError("meister_off", "La conexión con Meister no está configurada.", 503)
    try:
        r = requests.request(method, f"{config.TASKS_URL}/api/{path}", timeout=25,
                             headers={INTERNAL_TOKEN_HEADER: config.INTERNAL_TOKEN, USER_ID_HEADER: user_id}, **kwargs)
    except requests.RequestException as exc:
        raise ServiceError("meister_unreachable", "Meister no responde. Inténtalo dentro de un rato.", 502) from exc
    if not r.ok:
        try:
            message = r.json()["error"]["message"]
        except (ValueError, KeyError, TypeError):
            message = f"Meister ha respondido con un error ({r.status_code})."
        raise ServiceError("meister_error", message, r.status_code if r.status_code < 500 else 502)
    return r.json()


def _content(todo: dict) -> dict:
    return {"name": todo["title"], "notes": todo["note"], "due": todo["due_date"], "done": todo["done_at"] is not None}


def _hours(todos: list[dict]) -> dict[int, str]:
    """Hora del aviso de una vez de cada ToDo, si es el mismo día que su fecha límite. Tras enviarse ya no está."""
    days = {t["id"]: t["due_date"] for t in todos}
    out: dict[int, str] = {}
    for r in lg.store.reminders(include_finished=False):
        at = r["next_at"]
        if r["repeat"] == "none" and at and days.get(r["todo_id"]) == at[:10]:
            out.setdefault(r["todo_id"], at[11:16])
    return out


def _slot(day: str | None, hour: str | None) -> str | None:
    return f"{day}T{hour}" if day and hour else day


def _pending(link: dict, hour: str | None) -> tuple[dict, dict]:
    """(lo que hay que mandar a la tarea, lo que quedará apuntado como enviado).

    En lo enviado, `due` y `hour` son los del ToDo, y `time`, la hora que tiene la tarea: así lo elegido al crearla
    se respeta hasta que cambie el ToDo. Que el aviso se envíe o se quite no le quita la hora."""
    sent, content = link["sent"], _content(link)
    changes = {k: v for k, v in content.items() if sent.get(k) != v}
    new_hour = hour is not None and hour != sent.get("hour")
    time_ = hour if new_hour else sent.get("time")
    if "due" in changes or new_hour:
        changes["due"] = _slot(content["due"], time_)
    return changes, {**sent, **content, "hour": hour or sent.get("hour"), "time": time_}


def destinations(user_id: str) -> dict:
    """Dónde se puede crear la tarea y la última sección que se usó (si sigue estando)."""
    projects = _call("GET", "destinations", user_id)["projects"]
    last = int(lg.store.get_meta(LAST_SECTION) or 0)
    return {"projects": projects, "last_section_id": last if any(s["id"] == last for p in projects for s in p["sections"]) else None}


def create(todo_id: int, section_id: int, user_id: str, due: str | None | object = lg._UNSET) -> dict:
    """due: 'YYYY-MM-DD', 'YYYY-MM-DDTHH:MM' (hora local) o None (sin fecha); sin indicarlo, lo del ToDo."""
    with _lock:
        todo = lg.get_todo(todo_id)
        if todo["mt_task_id"]:
            raise ServiceError("already_linked", "Este ToDo ya tiene su tarea en Meister.", 409)
        if todo["done_at"]:
            raise ServiceError("invalid_arguments", "Este ToDo ya está hecho.", 422)
        content = _content(todo)
        hour = _hours([todo]).get(todo_id)
        if due is lg._UNSET:
            due = _slot(todo["due_date"], hour)
        task = _call("POST", "linked-tasks", user_id, json={
            "section_id": section_id, "name": content["name"], "notes": content["notes"], "due": due,
            "checklist": [i["title"] for i in todo["items"] if not i["done"]]})
        lg.store.link_task(todo_id, task["id"], task.get("token"), user_id,
                           {**content, "hour": hour, "time": due[11:] or None if due else None})
        lg.store.set_meta(LAST_SECTION, str(section_id))
    return lg.get_todo(todo_id)


def unlink(todo_id: int) -> dict:
    """Suelta el enlace: el ToDo y la tarea se quedan, cada uno por su lado."""
    with _lock:
        lg.get_todo(todo_id)
        lg.store.unlink_task(todo_id)
    return lg.get_todo(todo_id)


def tick() -> dict:
    """Pone al día las tareas enlazadas. Sin cambios no hace ninguna petición, salvo la revisión cada CHECK_S."""
    global _next_check
    report = {"sent": 0, "completed": 0, "unlinked": 0}
    if not config.TASKS_URL:
        return report
    now = time.monotonic()
    with _lock:
        waiting: dict[str, list[int]] = {}      # los que hay que mirar allí, por usuario
        current = lg.store.task_links()
        hours = _hours(current)
        for link in current:
            changes, sent = _pending(link, hours.get(link["id"]))
            if not changes:
                if not link["done_at"]:
                    waiting.setdefault(link["mt_user"], []).append(link["id"])
                continue
            if now < _retry_at.get(link["id"], 0):
                waiting.setdefault(link["mt_user"], []).append(link["id"])         # quizá ya no existe
                continue
            try:
                _call("POST", "linked-tasks/update", link["mt_user"], json={"task_id": link["mt_task_id"], **changes})
            except ServiceError as exc:
                logger.warning("[Meister] no se ha podido actualizar la tarea del ToDo %s: %s", link["id"], exc.message)
                _retry_at[link["id"]] = now + RETRY_S
                waiting.setdefault(link["mt_user"], []).append(link["id"])
                continue
            _retry_at.pop(link["id"], None)
            lg.store.set_task_sent(link["id"], sent)
            report["sent"] += 1
        if now < _next_check or not waiting:
            return report
        _next_check = now + CHECK_S
        links = {link["id"]: link for link in lg.store.task_links()}
        for user_id, ids in waiting.items():
            by_task = {links[i]["mt_task_id"]: links[i] for i in ids if i in links}
            states = _call("GET", "linked-tasks", user_id, params={"ids": list(by_task)})["states"]
            for task_id, link in by_task.items():
                state = states.get(str(task_id))
                if state == "gone":
                    lg.store.unlink_task(link["id"])
                    report["unlinked"] += 1
                elif state == "completed":
                    # Primero lo enviado: si algo fallara después, no se volvería a abrir la tarea.
                    lg.store.set_task_sent(link["id"], {**link["sent"], "done": True})
                    if not link["done_at"]:
                        rm.set_todo_done(link["id"], True)
                        report["completed"] += 1
    return report
