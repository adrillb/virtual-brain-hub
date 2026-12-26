"""Reglas de ToDos y Objetivos: plazos, validación, agrupación y el resumen diario."""

from __future__ import annotations

import calendar
import re
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from svc_common import ServiceError

from . import config
from .db import Store

store = Store(config.DB_FILE)

# Etiquetas temporales, en orden. Todas menos largo plazo se convierten en fecha límite al ponerlas.
HORIZONS = {
    "today": "Hoy",
    "tomorrow": "Mañana",
    "next_3_days": "Próximos 3 días",
    "week": "Esta semana",
    "month": "Este mes",
    "date": "Fecha concreta",
    "long_term": "Largo plazo",
}
# Nombres que puede usar el bot o la web además de la clave.
_ALIASES = {
    "hoy": "today", "mañana": "tomorrow", "manana": "tomorrow", "3 dias": "next_3_days", "3 días": "next_3_days", "proximos 3 dias": "next_3_days",
    "próximos 3 días": "next_3_days", "semana": "week", "esta semana": "week", "mes": "month",
    "este mes": "month", "largo plazo": "long_term", "largo": "long_term", "fecha": "date",
    "fecha concreta": "date", "dia": "date", "día": "date",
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
    """Fecha límite de una etiqueta temporal puesta hoy: hoy, mañana, +3 días, domingo, fin de mes."""
    d = day or today()
    if horizon == "today":
        due = d
    elif horizon == "tomorrow":
        due = d + timedelta(days=1)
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

def group_for(due: str | None, day: date, horizon: str | None = None) -> str:
    """Grupo en que se muestra un ToDo según lo que le queda HOY, no la etiqueta con que se puso:
    uno de 'mañana' puesto ayer sale hoy en Hoy; uno de 'esta semana' a un día del domingo, en Mañana.
    Uno de fecha concreta va bajando de sección según se acerca; más allá de este mes, en Largo plazo."""
    if due is None:
        return "long_term"
    left = (date.fromisoformat(due) - day).days
    if left < 0:
        return "overdue"
    for h in ("today", "tomorrow", "next_3_days", "week", "month"):
        if due <= due_for(h, day):
            return h
    # Fecha concreta lejana; o una semana puesta a final de mes cuyo domingo cae ya en el siguiente.
    return "long_term" if horizon == "date" else "month"


def with_status(todo: dict, day: date | None = None) -> dict:
    """Añade overdue, days_left (días hasta la fecha límite; negativo si está atrasado) y group."""
    d = day or today()
    due = todo.get("due_date")
    days_left = (date.fromisoformat(due) - d).days if due else None
    group = group_for(due, d, todo.get("horizon"))
    if todo.get("done_at") and group == "overdue":
        group = todo["horizon"]
    return {**todo, "days_left": days_left, "group": group,
            "overdue": todo.get("done_at") is None and days_left is not None and days_left < 0}


def list_todos(include_done_days: int = 0) -> list[dict]:
    since = None
    if include_done_days:
        # done_at se guarda en UTC (ISO), así que se compara en UTC.
        since = (datetime.now(UTC) - timedelta(days=include_done_days)).isoformat(timespec="seconds")
    d = today()
    return [with_status(t, d) for t in store.todos(include_done_since=since)]


def done_page(before: str = "", limit: int = 50, tags: list[str] | None = None, match_all: bool = False,
              untagged: bool = False) -> dict:
    """Hechos del más reciente al más antiguo, de limit en limit. next_before = cursor de la siguiente página.
    total = cuántos hay en todas las páginas con ese filtro de etiquetas."""
    by_tag = {"tags": tags, "match_all": match_all, "untagged": untagged}
    d = today()
    rows = [with_status(t, d) for t in store.todos(done_before=before, limit=limit + 1, **by_tag)]
    more = len(rows) > limit
    rows = rows[:limit]
    return {"todos": rows, "next_before": rows[-1]["done_at"] if more and rows else None,
            "total": store.done_total(**by_tag)}


def search_index() -> dict:
    """Todo lo buscable (pendientes y hechos) para el buscador de la web."""
    d = today()
    return {"todos": [with_status(t, d) for t in store.todos(everything=True)], "goals": list_goals()}


# --- Etiquetas ----------------------------------------------------------------------------

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def update_tag(name: str, new_name: str | None = None, color: object = ...) -> list[dict]:
    """Renombra (si el nombre nuevo ya existe, fusiona las dos) y/o cambia el color (None = sin color)."""
    if store.tag_id(name) is None:
        raise ServiceError("not_found", f"No existe la etiqueta {name}.", 404)
    if new_name is not None:
        cleaned = clean_tags([new_name])
        if not cleaned:
            raise ServiceError("invalid_arguments", "El nombre de la etiqueta no puede quedar vacío.", 422)
        new_name = cleaned[0]
    if color is not ... and color is not None and not (isinstance(color, str) and _HEX.match(color)):
        raise ServiceError("invalid_arguments", "El color va como #rrggbb.", 422)
    store.update_tag(name, new_name, color.lower() if isinstance(color, str) else None, color is not ...)
    return store.tags()


def delete_tag(name: str) -> list[dict]:
    if store.tag_id(name) is None:
        raise ServiceError("not_found", f"No existe la etiqueta {name}.", 404)
    store.delete_tag(name)
    return store.tags()


def get_todo(todo_id: int) -> dict:
    todo = store.todo(todo_id)
    if not todo:
        raise ServiceError("not_found", f"No existe el ToDo {todo_id}.", 404)
    return with_status(todo)


def save_todo(todo_id: int | None, *, title: str | None = None, note: str | None = None,
              horizon: str | None = None, tags: list[str] | None = None, source: str = "web",
              items: list[dict] | None = None, due_date: str | None = None) -> dict:
    fields: dict = {}
    before = get_todo(todo_id) if todo_id is not None else None
    if before is None and (not title or not horizon):
        raise ServiceError("invalid_arguments", "Un ToDo nuevo necesita título y etiqueta temporal.", 422)
    if title is not None:
        fields["title"] = clean_title(title)
    if note is not None:
        fields["note"] = note.strip()[:2000]
    if due_date and horizon is None:
        horizon = "date"   # dar un día es poner fecha concreta
    if horizon is not None:
        # Cambiar la etiqueta recalcula la fecha límite desde hoy (en fecha concreta, el día elegido).
        fields["horizon"] = resolve_horizon(horizon)
        if fields["horizon"] == "date":
            chosen = check_date(due_date) or (before["due_date"] if before and before["horizon"] == "date" else None)
            if not chosen:
                raise ServiceError("invalid_arguments", "Con 'Fecha concreta' hay que elegir el día (YYYY-MM-DD).", 422)
            if chosen < today().isoformat() and chosen != (before or {}).get("due_date"):
                raise ServiceError("invalid_arguments", "Esa fecha ya ha pasado.", 422)
            fields["due_date"] = chosen
        else:
            fields["due_date"] = due_for(fields["horizon"])
    if items is not None:
        if len(items) > 50:
            raise ServiceError("invalid_arguments", "Máximo 50 elementos en la lista de control.", 422)
        items = [{**it, "title": clean_title(it.get("title", ""))} for it in items]
        _check_links(before, items)
    saved = store.save_todo(todo_id, fields, clean_tags(tags) if tags is not None else None, source, items)
    todo = get_todo(saved)
    return todo


def _check_links(parent: dict | None, items: list[dict]) -> None:
    """Un elemento puede ser otro ToDo, con un solo nivel y cada ToDo en una sola lista."""
    links = [it["linked_id"] for it in items if it.get("linked_id")]
    had = {it["linked_id"] for it in (parent or {}).get("items", []) if it["linked_id"]}
    if len(links) != len(set(links)):
        raise ServiceError("invalid_arguments", "Ese ToDo ya está en esta lista de control.", 422)
    for linked_id in set(links) - had:
        child = store.todo(linked_id)
        if child is None:
            raise ServiceError("not_found", "El ToDo enlazado ya no existe: quítalo de la lista de control.", 404)
        if parent and linked_id == parent["id"]:
            raise ServiceError("invalid_arguments", "Un ToDo no puede estar en su propia lista de control.", 422)
        if parent and parent["parent"]:
            raise ServiceError("invalid_arguments", f"Este ToDo ya es parte de «{parent['parent']['title']}»: "
                               "no puede contener otros ToDos.", 422)
        if child["parent"]:
            raise ServiceError("invalid_arguments", f"«{child['title']}» ya es parte de «{child['parent']['title']}».", 422)
        if any(it["linked_id"] for it in child["items"]):
            raise ServiceError("invalid_arguments", f"«{child['title']}» ya contiene otros ToDos: solo hay un nivel.", 422)


def set_done(todo_id: int, done: bool) -> dict:
    get_todo(todo_id)
    store.set_todo_done(todo_id, done)
    return get_todo(todo_id)


def delete_todo(todo_id: int) -> None:
    get_todo(todo_id)
    store.delete_todo(todo_id)


def digest(include_overdue: bool = True, include_today: bool = True, include_tomorrow: bool = True) -> dict:
    """Para el resumen diario: atrasados, los de hoy y los de mañana (pendientes), según los bloques elegidos."""
    todos = list_todos()
    overdue = [t for t in todos if t["overdue"]] if include_overdue else []
    due_today = [t for t in todos if t["days_left"] == 0] if include_today else []
    tomorrow = [t for t in todos if t["days_left"] == 1] if include_tomorrow else []
    if not (overdue or due_today or tomorrow):
        return {"text": "", "overdue": [], "today": [], "tomorrow": []}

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
    if tomorrow:
        lines.append("🌅 Mañana")
        lines += [line(t) for t in tomorrow]
    return {"text": "\n".join(lines), "overdue": overdue, "today": due_today, "tomorrow": tomorrow}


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
