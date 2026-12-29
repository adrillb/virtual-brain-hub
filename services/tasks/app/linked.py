"""Tareas de MeisterTask enlazadas con un ToDo: lo que pide todos-svc para crearlas y tenerlas al día.

No son tools (el bot no las ve): solo la API interna, con los mismos permisos por proyecto y sección.
"""

from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from svc_common import ServiceError

from . import config
from . import meistertask as mt
from . import permissions as perms
from . import search
from .permissions import UserConfig


def destinations(user: UserConfig) -> list[dict]:
    """Proyectos y secciones donde el usuario puede crear tareas."""
    out = []
    for p in mt.get_projects():
        if not user.can(p["id"], write=True):
            continue
        sections = [{"id": s["id"], "name": s["name"]} for s in mt.get_project_sections(p["id"])
                    if user.can(p["id"], s["id"], write=True)]
        if sections:
            out.append({"id": p["id"], "name": p["name"], "sections": sections})
    return out


def _due(value: str | None) -> str | None:
    """'YYYY-MM-DD' tal cual; 'YYYY-MM-DDTHH:MM' (hora local) pasa a UTC, como la quiere MeisterTask."""
    if not value:
        return None
    try:
        when = datetime.strptime(value, "%Y-%m-%dT%H:%M" if "T" in value else "%Y-%m-%d")
    except ValueError:
        raise ServiceError("invalid_arguments", "La fecha de la tarea no es válida.", 422) from None
    if "T" not in value:
        return value
    return when.replace(tzinfo=ZoneInfo(config.TIMEZONE)).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def create(user: UserConfig, section_id: int, name: str, notes: str, due: str | None, checklist: list[str]) -> dict:
    perms._require(user, perms._section_project_id(section_id), section_id, True)
    data: dict[str, Any] = {"name": name}
    if notes:
        data["notes"] = notes
    if due:
        data["due"] = _due(due)
    if user.project_member_id:
        data["assigned_to_id"] = user.project_member_id     # sin asignar no saldría en «mis tareas» ni en su calendario
    if checklist:
        data["checklists"] = [{"name": "Checklist", "items": checklist}]
    task = mt._post(f"/sections/{section_id}/tasks", data)
    search.clear_cache()
    return {"id": task["id"], "token": task.get("token")}


def update(user: UserConfig, task_id: int, changes: dict[str, Any]) -> dict:
    """changes: name, notes, due (None = sin fecha) y done; solo lo que venga."""
    perms._require(user, *perms._task_location_of(task_id), True)
    data = {k: changes[k] for k in ("name", "notes") if k in changes}
    if "due" in changes:
        data["due"] = _due(changes["due"])
    if "done" in changes:
        data["status"] = mt.TASK_COMPLETED if changes["done"] else mt.TASK_OPEN
    if data:
        mt._put(f"/tasks/{task_id}", data)
        search.clear_cache()
    return {"id": task_id}


def states(user: UserConfig, ids: list[int]) -> dict[int, str]:
    """open, completed o gone (en la papelera o borrada) de cada tarea. Las abiertas salen de una sola lista."""
    still_open = {t["id"] for t in mt.iter_open_tasks()}
    out = {}
    for task_id in ids:
        if task_id in still_open:
            out[task_id] = "open"
            continue
        task = mt.find_task(task_id)
        if task and not user.can(task.get("project_id"), task.get("section_id")):
            continue
        status = (task or {}).get("status")
        out[task_id] = {mt.TASK_OPEN: "open", mt.TASK_COMPLETED: "completed", mt.TASK_ARCHIVED: "completed"}.get(status, "gone")
    return out
