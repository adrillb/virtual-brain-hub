"""Resumen diario de tareas (portado de virtual-brain/bot.send_daily_tasks).

Determinista, sin LLM. Un único job diario recorre los usuarios con daily_summary.enabled
en el momento de dispararse, así que editar users.json no requiere reiniciar.
"""

import logging
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

from svc_common import INTERNAL_TOKEN_HEADER, USER_ID_HEADER

from . import config
from . import meistertask as mt
from . import settings as st
from .permissions import UserConfig, users

logger = logging.getLogger(__name__)


def _service_block(base_url: str, path: str, user_id: str, what: str) -> dict:
    """Bloque de otro servicio, con su "text" ({} si no hay, si no tiene acceso o si el servicio no responde)."""
    if not base_url:
        return {}
    try:
        resp = requests.get(
            f"{base_url}{path}",
            headers={INTERNAL_TOKEN_HEADER: config.INTERNAL_TOKEN, USER_ID_HEADER: user_id},
            timeout=10,
        )
        if resp.status_code == 403:
            return {}
        resp.raise_for_status()
        return resp.json()
    except Exception:
        # Sin ese bloque el resumen debe salir igual.
        logger.exception("[Resumen diario] no se pudieron leer %s de %s", what, user_id)
        return {}


def todos_block(user_id: str, overdue: bool = True, today: bool = True, tomorrow: bool = True) -> dict:
    if not (overdue or today or tomorrow):
        return {}
    query = f"?overdue={str(overdue).lower()}&today={str(today).lower()}&tomorrow={str(tomorrow).lower()}"
    return _service_block(config.TODOS_URL, f"/api/digest{query}", user_id, "los ToDos")


def finances_block(user_id: str) -> str:
    return _service_block(config.FINANCES_URL, "/api/digest", user_id, "las finanzas").get("text", "")


def no_tasks_line(todos: dict) -> str:
    """Saludo cuando no hay tareas de MeisterTask: si hay ToDos, no dice que el día está libre."""
    if not todos.get("text"):
        return "🗓️🚫No hay tareas pendientes para hoy."
    if todos.get("tomorrow") and not (todos.get("today") or todos.get("overdue")):
        return "🎉 Hoy no tienes nada pendiente. Esto es lo de mañana:"
    return "📝 Esto es lo que tienes pendiente:"


def build_summary(user: UserConfig) -> dict:
    """Devuelve {"text", "tasks", "health_tasks", "todos_text", "finances_text"} con los bloques elegidos."""
    tz = ZoneInfo(config.TIMEZONE)
    now = datetime.now(tz)
    daily = user.daily_summary
    blocks = st.get()["blocks"]
    selected = set(daily.get("project_ids", [])) & set(user.projects)

    tasks: list[dict] = []
    health_tasks: list[dict] = []
    names: dict = {}
    if blocks["meistertask"]:
        tasks = [t for t in mt.get_tasks_due_today(config.TIMEZONE) if t.get("project_id") in selected]
        projects = mt.get_projects()
        names = {p["id"]: p["name"] for p in projects}
        if daily.get("include_health"):
            health_ids = {pid for pid, n in names.items() if "health" in n.lower()}
            if not health_ids or set(user.projects) & health_ids:
                health_tasks = mt.get_health_day_tasks(projects, config.TIMEZONE)

    todos = todos_block(user.telegram_id, blocks["todos_overdue"], blocks["todos_today"], blocks["todos_tomorrow"])
    todos_text = todos.get("text", "")
    # Una tarea enlazada con un ToDo que ya sale en su bloque no se repite.
    listed = {t.get("mt_task_id") for part in ("overdue", "today", "tomorrow") for t in todos.get(part) or []}
    tasks = [t for t in tasks if t["id"] not in listed]
    finances_text = finances_block(user.telegram_id) if blocks["finances"] else ""
    extra = "".join(f"\n\n{b}" for b in (todos_text, finances_text) if b)
    result = {"tasks": tasks, "health_tasks": health_tasks, "todos_text": todos_text, "finances_text": finances_text}

    if not tasks and not health_tasks:
        if blocks["meistertask"]:
            text = f"Buenos días!😁\n{no_tasks_line(todos)}" + extra
        else:
            text = "Buenos días!😁" + (extra or "\nHoy no hay nada en tu resumen.")
        return {"text": text, **result}

    lines = [f"📋 Tareas para hoy ({now.strftime('%d/%m/%Y')}):\n"]
    if tasks:
        # get_tasks_due ya las ordena: primero las que tienen hora, luego las de solo fecha.
        by_project: dict[str, list[dict]] = defaultdict(list)
        for t in tasks:
            by_project[names.get(t.get("project_id"), "Sin proyecto")].append(t)
        for project_name in sorted(by_project):
            lines.append(f"📁 {project_name}")
            for t in by_project[project_name]:
                due_time = f" (⏰ {t['due_local_time']})" if t["due_local_time"] else ""
                lines.append(f"  • {t['name']}{due_time}")
            lines.append("")
    if health_tasks:
        lines.append(f"🏃🏼‍➡️🥗 ({now.strftime('%A')})")
        lines.extend(f"  • {t['name']}" for t in health_tasks)

    text = "\n".join(lines).rstrip() + extra
    return {"text": text, **result}


def notify(user_id: str, text: str) -> None:
    """Pide al bot que envíe un mensaje de Telegram."""
    resp = requests.post(
        f"{config.BOT_URL}/notify",
        json={"user_id": user_id, "text": text},
        headers={INTERNAL_TOKEN_HEADER: config.INTERNAL_TOKEN},
        timeout=10,
    )
    resp.raise_for_status()


def send_summary(user: UserConfig) -> dict:
    summary = build_summary(user)
    notify(user.telegram_id, summary["text"])
    logger.info("[Resumen diario] enviado a %s (%d tareas, %d de salud)",
                user.telegram_id, len(summary["tasks"]), len(summary["health_tasks"]))
    return summary


def run_daily_job() -> None:
    for user in users.all().values():
        if not user.daily_summary.get("enabled"):
            continue
        try:
            send_summary(user)
        except Exception:
            # Un usuario con error no debe impedir el resumen de los demás.
            logger.exception("[Resumen diario] fallo para %s", user.telegram_id)
