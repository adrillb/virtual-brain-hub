"""Reglas de ToDos y Objetivos: plazos, validación, agrupación y el resumen diario."""

from __future__ import annotations

import calendar
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from svc_common import ServiceError

from . import config
from .db import Store

store = Store(config.DB_FILE)

# Etiquetas temporales, en orden. Las cuatro primeras se convierten en fecha límite al ponerlas.
HORIZONS = {
    "today": "Hoy",
    "next_3_days": "Próximos 3 días",
    "week": "Esta semana",
    "month": "Este mes",
    "long_term": "Largo plazo",
}
# Nombres que puede usar el bot o la web además de la clave.
_ALIASES = {
    "hoy": "today", "3 dias": "next_3_days", "3 días": "next_3_days", "proximos 3 dias": "next_3_days",
    "próximos 3 días": "next_3_days", "semana": "week", "esta semana": "week", "mes": "month",
    "este mes": "month", "largo plazo": "long_term", "largo": "long_term",
}
MAX_TAGS = 10


def today() -> date:
    return datetime.now(ZoneInfo(config.TIMEZONE)).date()


def require_user(user_id: str) -> None:
    if user_id not in config.USER_IDS:
        raise ServiceError("forbidden", "Los ToDos son personales y este usuario no tiene acceso.", 403)


def resolve_horizon(value: str) -> str:
    key = value.strip().lower()
    key = _ALIASES.get(key, key)
    if key not in HORIZONS:
        raise ServiceError("invalid_arguments",
                           f"Etiqueta temporal desconocida: {value}. Usa: {', '.join(HORIZONS)}.", 422)
    return key


def due_for(horizon: str, day: date | None = None) -> str | None:
    """Fecha límite de una etiqueta temporal puesta hoy: hoy, +3 días, domingo, fin de mes."""
    d = day or today()
    if horizon == "today":
        due = d
    elif horizon == "next_3_days":
        due = d + timedelta(days=3)
    elif horizon == "week":
        due = d + timedelta(days=6 - d.weekday())
    elif horizon == "month":
        due = d.replace(day=calendar.monthrange(d.year, d.month)[1])
    else:
        return None
    return due.isoformat()


def clean_title(value: str) -> str:
    title = " ".join(value.split())
    if not title:
        raise ServiceError("invalid_arguments", "El título no puede estar vacío.", 422)
    if len(title) > 200:
        raise ServiceError("invalid_arguments", "El título es demasiado largo (máximo 200).", 422)
    return title


def clean_tags(values: list[str]) -> list[str]:
    tags: dict[str, str] = {}
    for v in values:
        name = " ".join(v.strip().lstrip("#").split())[:40]
        if name:
            tags.setdefault(name.lower(), name)
    if len(tags) > MAX_TAGS:
        raise ServiceError("invalid_arguments", f"Máximo {MAX_TAGS} etiquetas por ToDo.", 422)
    return list(tags.values())


def check_date(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise ServiceError("invalid_arguments", f"Fecha no válida: {value} (usa YYYY-MM-DD).", 422) from None


# --- ToDos -------------------------------------------------------------------------------

def with_status(todo: dict, day: date | None = None) -> dict:
    """Añade overdue y days_left (días hasta la fecha límite; negativo si está atrasado)."""
    d = day or today()
    due = todo.get("due_date")
    days_left = (date.fromisoformat(due) - d).days if due else None
    return {**todo, "days_left": days_left,
            "overdue": todo.get("done_at") is None and days_left is not None and days_left < 0}


def list_todos(include_done_days: int = 0) -> list[dict]:
    since = None
    if include_done_days:
        # done_at se guarda en UTC (ISO), así que se compara en UTC.
        since = (datetime.now(UTC) - timedelta(days=include_done_days)).isoformat(timespec="seconds")
    d = today()
    return [with_status(t, d) for t in store.todos(include_done_since=since)]


def get_todo(todo_id: int) -> dict:
    todo = store.todo(todo_id)
    if not todo:
        raise ServiceError("not_found", f"No existe el ToDo {todo_id}.", 404)
    return with_status(todo)


def save_todo(todo_id: int | None, *, title: str | None = None, note: str | None = None,
              horizon: str | None = None, tags: list[str] | None = None, source: str = "web") -> dict:
    fields: dict = {}
    if todo_id is not None:
        get_todo(todo_id)
    elif not title or not horizon:
        raise ServiceError("invalid_arguments", "Un ToDo nuevo necesita título y etiqueta temporal.", 422)
    if title is not None:
        fields["title"] = clean_title(title)
    if note is not None:
        fields["note"] = note.strip()[:2000]
    if horizon is not None:
        # Cambiar la etiqueta recalcula la fecha límite desde hoy.
        fields["horizon"] = resolve_horizon(horizon)
        fields["due_date"] = due_for(fields["horizon"])
    saved = store.save_todo(todo_id, fields, clean_tags(tags) if tags is not None else None, source)
    return get_todo(saved)


def set_done(todo_id: int, done: bool) -> dict:
    get_todo(todo_id)
    store.set_todo_done(todo_id, done)
    return get_todo(todo_id)


def delete_todo(todo_id: int) -> None:
    get_todo(todo_id)
    store.delete_todo(todo_id)


def digest() -> dict:
    """Para el resumen diario: atrasados, de hoy y de los próximos 3 días (pendientes)."""
    todos = list_todos()
    overdue = [t for t in todos if t["overdue"]]
    due_today = [t for t in todos if t["days_left"] == 0]
    soon = [t for t in todos if t["days_left"] is not None and 0 < t["days_left"] <= 3]
    if not (overdue or due_today or soon):
        return {"text": "", "overdue": [], "today": [], "soon": []}

    def line(t: dict) -> str:
        tags = f" · {', '.join('#' + g for g in t['tags'])}" if t["tags"] else ""
        return f"  • {t['title']}{tags}"

    lines = ["✅ ToDos"]
    if overdue:
        lines.append("⚠️ Atrasados")
        lines += [f"{line(t)} (desde {_short(t['due_date'])})" for t in overdue]
    if due_today:
        lines.append("📌 Hoy")
        lines += [line(t) for t in due_today]
    if soon:
        lines.append("🔜 Próximos 3 días")
        lines += [f"{line(t)} ({_short(t['due_date'])})" for t in soon]
    return {"text": "\n".join(lines), "overdue": overdue, "today": due_today, "soon": soon}


_WEEKDAYS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def _short(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{_WEEKDAYS[d.weekday()]} {d.day}/{d.month}"


# --- Objetivos ---------------------------------------------------------------------------

def with_progress(goal: dict) -> dict:
    """Progreso efectivo: el manual si lo hay; si no, el porcentaje de hitos hechos."""
    ms = goal.get("milestones", [])
    if goal.get("done_at"):
        value = 100
    elif goal.get("progress") is not None:
        value = goal["progress"]
    elif ms:
        value = round(100 * sum(m["done"] for m in ms) / len(ms))
    else:
        value = None
    return {**goal, "progress_value": value}


def list_goals() -> list[dict]:
    return [with_progress(g) for g in store.goals()]


def get_goal(goal_id: int) -> dict:
    goal = store.goal(goal_id)
    if not goal:
        raise ServiceError("not_found", f"No existe el objetivo {goal_id}.", 404)
    return with_progress(goal)


_UNSET = object()


def save_goal(goal_id: int | None, *, title: str | None = None, note: str | None = None,
              target_date=_UNSET, progress=_UNSET, milestones: list[dict] | None = None) -> dict:
    fields: dict = {}
    if goal_id is not None:
        get_goal(goal_id)
    elif not title:
        raise ServiceError("invalid_arguments", "Un objetivo nuevo necesita título.", 422)
    if title is not None:
        fields["title"] = clean_title(title)
    if note is not None:
        fields["note"] = note.strip()[:4000]
    if target_date is not _UNSET:
        fields["target_date"] = check_date(target_date)
    if progress is not _UNSET:
        if progress is not None and not (isinstance(progress, int) and 0 <= progress <= 100):
            raise ServiceError("invalid_arguments", "El progreso va de 0 a 100.", 422)
        fields["progress"] = progress
    if milestones is not None:
        if len(milestones) > 50:
            raise ServiceError("invalid_arguments", "Máximo 50 hitos por objetivo.", 422)
        milestones = [{**m, "title": clean_title(m.get("title", ""))} for m in milestones]
    return get_goal(store.save_goal(goal_id, fields, milestones))


def set_goal_done(goal_id: int, done: bool) -> dict:
    get_goal(goal_id)
    store.set_goal_done(goal_id, done)
    return get_goal(goal_id)


def delete_goal(goal_id: int) -> None:
    get_goal(goal_id)
    store.delete_goal(goal_id)
