"""Cliente de la API de MeisterTask.

Funciones portadas de virtual-brain/meistertask/*. Diferencias:
- devuelven datos Python (el servicio los serializa) en lugar de cadenas JSON,
- los errores lanzan ServiceError en lugar de devolver "Error <code>: ...",
- todas las peticiones llevan timeout.
"""

from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import requests

from svc_common import ServiceError

from . import config

_session = requests.Session()

# Estados de MeisterTask
TASK_OPEN, TASK_COMPLETED, TASK_TRASHED, TASK_ARCHIVED = 1, 2, 8, 18     # archivada: estaba completada
_ITEM_UNCHECKED, _ITEM_CHECKED = 1, 5


def _request(method: str, path: str, *, params=None, json=None, ok=(200,), missing_ok=False) -> Any:
    """missing_ok: un 404 devuelve None en lugar de lanzar el error."""
    if not config.MT_TOKEN:
        raise ServiceError("misconfigured", "MEISTERTASK_TOKEN no está configurado", 500)
    try:
        resp = _session.request(
            method,
            f"{config.MT_BASE_URL}{path}",
            headers={"Authorization": f"Bearer {config.MT_TOKEN}"},
            params=params,
            json=json,
            timeout=config.MT_TIMEOUT_S,
        )
    except requests.RequestException as exc:
        raise ServiceError("meistertask_unreachable", f"No se pudo contactar con MeisterTask: {exc}", 502)
    if missing_ok and resp.status_code == 404:
        return None
    if resp.status_code not in ok:
        raise ServiceError(
            "meistertask_error",
            f"MeisterTask respondió {resp.status_code}: {resp.text[:300]}",
            502,
        )
    return resp.json() if resp.content else None


def _get(path, params=None):
    return _request("GET", path, params=params)


def _put(path, data):
    return _request("PUT", path, json=data)


def _post(path, data):
    return _request("POST", path, json=data, ok=(200, 201))


def _task_summary(t: dict, *fields: str) -> dict:
    base = {"id": t["id"], "name": t["name"]}
    base.update({f: t.get(f) for f in fields})
    return base


# ---------------------------------------------------------------------------
# Proyectos, secciones, etiquetas, personas
# ---------------------------------------------------------------------------


def get_projects(status="active"):
    return [
        {"id": p["id"], "name": p["name"], "notes": p.get("notes"), "status": p.get("status")}
        for p in _get("/projects", {"status": status})
    ]


def get_project_members(project_id):
    data = _get(f"/projects/{project_id}/members", {"include_persons": "true"})
    return [
        {"id": p["id"], "firstname": p.get("firstname"), "lastname": p.get("lastname"), "email": p.get("email")}
        for p in data.get("persons", [])
    ]


def get_sections(status="active"):
    return [
        {"id": s["id"], "name": s["name"], "project_id": s.get("project_id"), "color": s.get("color")}
        for s in _get("/sections", {"status": status})
    ]


def get_section(section_id) -> dict:
    return _get(f"/sections/{section_id}")


def get_project_sections(project_id):
    return [
        {"id": s["id"], "name": s["name"], "project_id": s.get("project_id", project_id), "color": s.get("color")}
        for s in _get(f"/projects/{project_id}/sections")
    ]


def get_project_labels(project_id):
    return [{"id": lb["id"], "name": lb["name"], "color": lb.get("color")} for lb in _get(f"/projects/{project_id}/labels")]


def get_person(person_id):
    p = _get(f"/persons/{person_id}")
    return {"id": p["id"], "firstname": p.get("firstname"), "lastname": p.get("lastname"), "email": p.get("email")}


# ---------------------------------------------------------------------------
# Tareas: lectura
# ---------------------------------------------------------------------------

_LIST_FIELDS = ("notes", "status", "section_id", "section_name", "project_id", "assigned_to_id", "due")


def get_all_tasks(status="", assigned_to_me="", labels="", items=0, page=0, sort=""):
    params = {k: v for k, v in {
        "status": status, "assigned_to_me": assigned_to_me, "labels": labels, "sort": sort,
    }.items() if v}
    if int(items) > 0:
        params["items"] = int(items)
    if int(page) > 0:
        params["page"] = int(page)
    return [_task_summary(t, *_LIST_FIELDS, "tracked_time") for t in _get("/tasks", params)]


def get_task(task_id):
    return _get(f"/tasks/{task_id}")


def find_task(task_id) -> dict | None:
    """La tarea, o None si ya no existe."""
    return _request("GET", f"/tasks/{task_id}", missing_ok=True)


def get_section_tasks(section_id, status="", sort=""):
    params = {}
    if status:
        params["status"] = status
        if sort:
            params["sort"] = sort
    return [
        _task_summary(t, "notes", "status", "assigned_to_id", "due", "section_id", "project_id")
        for t in _get(f"/sections/{section_id}/tasks", params)
    ]


def get_my_tasks():
    tasks = _get("/tasks", {"assigned_to_me": "true", "status": "open"})
    return [_task_summary(t, *_LIST_FIELDS) for t in tasks]


def search_tasks(query, status="open"):
    q = query.lower()
    tasks = _get("/tasks", {"status": status} if status else None)
    return [
        _task_summary(t, *_LIST_FIELDS)
        for t in tasks
        if q in t.get("name", "").lower() or q in (t.get("notes") or "").lower()
    ]


def iter_open_tasks(page_size: int = 500):
    """Recorre todas las tareas abiertas paginando."""
    yield from iter_tasks("open", page_size)


def iter_tasks(status: str, page_size: int = 500):
    """Recorre todas las tareas con ese estado ("open", "completed"...) paginando."""
    page = 1
    while True:
        batch = _get("/tasks", {"status": status, "items": page_size, "page": page})
        if page == 1 and not batch:
            # Salvaguarda heredada de virtual-brain por si la API pagina desde 0.
            batch = _get("/tasks", {"status": status, "items": page_size, "page": 0})
            yield from batch
            return
        yield from batch
        if len(batch) < page_size:
            return
        page += 1


def _local_due(due: str, tz: ZoneInfo) -> tuple[date | None, str | None]:
    """(fecha local, "HH:MM" local o None). Las fechas con hora vienen en UTC."""
    if not due:
        return None, None
    try:
        if "T" in due:
            local = datetime.fromisoformat(due.replace("Z", "+00:00")).astimezone(tz)
            return local.date(), local.strftime("%H:%M")
        return date.fromisoformat(due[:10]), None
    except ValueError:
        return None, None


def _parse_day(value: str, name: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ServiceError("invalid_arguments", f"{name} debe tener formato YYYY-MM-DD", 422)


def get_tasks_due(date_from="", date_to="", tz_name: str | None = None) -> list[dict]:
    """Tareas abiertas que vencen entre date_from y date_to (fechas locales, ambas incluidas).

    Sin date_from: hoy. Sin date_to: el mismo día que date_from.
    """
    tz = ZoneInfo(tz_name or config.TIMEZONE)
    start = _parse_day(date_from, "date_from") if date_from else datetime.now(tz).date()
    end = _parse_day(date_to, "date_to") if date_to else start
    if end < start:
        raise ServiceError("invalid_arguments", "date_to no puede ser anterior a date_from", 422)
    found = [t for t in open_tasks_local(tz_name)
             if t["due_local_date"] and start.isoformat() <= t["due_local_date"] <= end.isoformat()]
    found.sort(key=due_sort_key)
    return found


def open_tasks_local(tz_name: str | None = None) -> list[dict]:
    """Todas las tareas abiertas con su vencimiento en fecha y hora locales (None si no tienen)."""
    tz = ZoneInfo(tz_name or config.TIMEZONE)
    tasks = []
    for t in iter_open_tasks():
        day, time = _local_due(t.get("due") or "", tz)
        tasks.append({
            "id": t["id"], "name": t["name"], "project_id": t.get("project_id"),
            "section_id": t.get("section_id"), "section_name": t.get("section_name", ""),
            "due": t.get("due"), "due_local_date": day.isoformat() if day else None, "due_local_time": time,
        })
    return tasks


def due_sort_key(t: dict) -> tuple:
    """Por día; dentro de cada día, primero las que tienen hora."""
    return (t["due_local_date"] or "", t["due_local_time"] is None, t["due_local_time"] or "")


def get_tasks_due_today(tz_name: str = config.TIMEZONE) -> list[dict]:
    return get_tasks_due(tz_name=tz_name)


HEALTH_SEPARATOR = "➖➖➖➖➖➖➖➖"


def get_health_day_tasks(projects: list[dict], tz_name: str = config.TIMEZONE) -> list[dict]:
    """Tareas abiertas sin fecha de la sección del día de la semana en el proyecto 'health'."""
    health = next((p for p in projects if "health" in p.get("name", "").strip().lower()), None)
    if not health:
        return []
    day_name = datetime.now(ZoneInfo(tz_name)).strftime("%A")
    section = next(
        (s for s in get_project_sections(health["id"]) if str(s.get("name", "")).strip().lower() == day_name.lower()),
        None,
    )
    if not section:
        return []
    return [
        {"id": t["id"], "name": t["name"], "notes": t.get("notes", ""), "section_name": section["name"]}
        for t in _get(f"/sections/{section['id']}/tasks", {"status": "open"})
        if t.get("name", "") != HEALTH_SEPARATOR and not t.get("due")
    ]


# ---------------------------------------------------------------------------
# Tareas: escritura
# ---------------------------------------------------------------------------


def create_task(section_id, name, notes="", assigned_to_id=0, due="", label_ids=""):
    data: dict[str, Any] = {"name": name}
    if notes:
        data["notes"] = notes
    if assigned_to_id and int(assigned_to_id) > 0:
        data["assigned_to_id"] = int(assigned_to_id)
    if due:
        data["due"] = due
    if label_ids:
        data["label_ids"] = [int(x.strip()) for x in str(label_ids).split(",") if x.strip()]
    t = _post(f"/sections/{section_id}/tasks", data)
    return {"id": t["id"], "name": t["name"], "status": "created"}


def create_task_with_checklist(section_id, name, checklist_items, notes="", checklist_name="Checklist"):
    data: dict[str, Any] = {"name": name}
    if notes:
        data["notes"] = notes
    items = [i.strip() for i in checklist_items.split(",") if i.strip()]
    if items:
        data["checklists"] = [{"name": checklist_name, "items": items}]
    t = _post(f"/sections/{section_id}/tasks", data)
    return {"id": t["id"], "name": t["name"], "status": "created"}


def update_task(task_id, name="", notes="", assigned_to_id=-1, due="", status=-1, section_id=0):
    data: dict[str, Any] = {}
    if name:
        data["name"] = name
    if notes:
        data["notes"] = notes
    if int(assigned_to_id) >= 0:
        data["assigned_to_id"] = int(assigned_to_id)
    if due:
        data["due"] = due
    if int(status) >= 0:
        data["status"] = int(status)
    if int(section_id) > 0:
        data["section_id"] = int(section_id)
    if not data:
        raise ServiceError("invalid_arguments", "No se ha indicado ningún campo que actualizar", 422)
    t = _put(f"/tasks/{task_id}", data)
    return {"id": t["id"], "name": t["name"], "status": t.get("status"), "result": "updated"}


def complete_task(task_id):
    return {"id": _put(f"/tasks/{task_id}", {"status": TASK_COMPLETED})["id"], "result": "completed"}


def reopen_task(task_id):
    return {"id": _put(f"/tasks/{task_id}", {"status": TASK_OPEN})["id"], "result": "reopened"}


def move_task(task_id, section_id):
    t = _put(f"/tasks/{task_id}", {"section_id": int(section_id)})
    return {"id": t["id"], "section_id": t["section_id"], "section_name": t.get("section_name"), "result": "moved"}


def assign_task(task_id, person_id):
    t = _put(f"/tasks/{task_id}", {"assigned_to_id": int(person_id)})
    return {"id": t["id"], "assigned_to_id": int(person_id), "result": "assigned"}


def set_task_due_date(task_id, due):
    return {"id": _put(f"/tasks/{task_id}", {"due": due})["id"], "due": due, "result": "due date set"}


def trash_task(task_id):
    return {"id": _put(f"/tasks/{task_id}", {"status": TASK_TRASHED})["id"], "result": "trashed"}


# ---------------------------------------------------------------------------
# Checklists y comentarios
# ---------------------------------------------------------------------------


def _get_or_create_checklist_id(task_id) -> int:
    checklists = _get(f"/tasks/{task_id}/checklists")
    if checklists:
        return checklists[0]["id"]
    return _post(f"/tasks/{task_id}/checklists", {"name": "Checklist"})["id"]


def _item(i: dict, result: str | None = None) -> dict:
    out = {"id": i["id"], "name": i["name"], "checked": i.get("status") == _ITEM_CHECKED}
    if result:
        out["result"] = result
    else:
        out["checklist_id"] = i.get("checklist_id")
    return out


def get_task_checklist_items(task_id):
    return [_item(i) for i in _get(f"/tasks/{task_id}/checklist_items")]


def create_checklist_item(task_id, name, checked="false"):
    checklist_id = _get_or_create_checklist_id(task_id)
    data: dict[str, Any] = {"name": name}
    if str(checked).lower() == "true":
        data["status"] = _ITEM_CHECKED
    return _item(_post(f"/checklists/{checklist_id}/checklist_items", data), "created")


def update_checklist_item(checklist_item_id, name="", checked=""):
    data: dict[str, Any] = {}
    if name:
        data["name"] = name
    if str(checked).lower() == "true":
        data["status"] = _ITEM_CHECKED
    elif str(checked).lower() == "false":
        data["status"] = _ITEM_UNCHECKED
    if not data:
        raise ServiceError("invalid_arguments", "No se ha indicado ningún campo que actualizar", 422)
    return _item(_put(f"/checklist_items/{checklist_item_id}", data), "updated")


def delete_checklist_item(checklist_item_id):
    _request("DELETE", f"/checklist_items/{checklist_item_id}", ok=(200, 204))
    return {"id": checklist_item_id, "result": "deleted"}


def get_task_comments(task_id):
    return [
        {"id": c["id"], "text": c["text"], "person_id": c.get("person_id"), "created_at": c.get("created_at")}
        for c in _get(f"/tasks/{task_id}/comments")
    ]


def create_comment(task_id, text):
    c = _post(f"/tasks/{task_id}/comments", {"text": text})
    return {"id": c["id"], "task_id": c["task_id"], "result": "comment created"}
