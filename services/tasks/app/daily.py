"""Resumen diario de tareas (portado de virtual-brain/bot.send_daily_tasks).

Determinista, sin LLM. Un único job diario recorre los usuarios con daily_summary.enabled
en el momento de dispararse, así que editar users.json no requiere reiniciar.
"""

import logging
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

from svc_common import INTERNAL_TOKEN_HEADER

from . import config
from . import meistertask as mt
from .permissions import UserConfig, users

logger = logging.getLogger(__name__)


def build_summary(user: UserConfig) -> dict:
    """Devuelve {"text", "tasks", "health_tasks"} para el usuario."""
    tz = ZoneInfo(config.TIMEZONE)
    now = datetime.now(tz)
    daily = user.daily_summary
    selected = set(daily.get("project_ids", [])) & set(user.projects)

    tasks = [t for t in mt.get_tasks_due_today(config.TIMEZONE) if t.get("project_id") in selected]
    projects = mt.get_projects()
    names = {p["id"]: p["name"] for p in projects}

    health_tasks: list[dict] = []
    if daily.get("include_health"):
        health_ids = {pid for pid, n in names.items() if "health" in n.lower()}
        if not health_ids or set(user.projects) & health_ids:
            health_tasks = mt.get_health_day_tasks(projects, config.TIMEZONE)

    if not tasks and not health_tasks:
        return {"text": "Buenos días!😁\n🗓️🚫No hay tareas pendientes para hoy.", "tasks": [], "health_tasks": []}

    lines = [f"📋 Tareas para hoy ({now.strftime('%d/%m/%Y')}):\n"]
    if tasks:
        # Primero las que tienen hora, ordenadas; luego las de solo fecha.
        tasks.sort(key=lambda t: (0, t["due"]) if "T" in t["due"] else (1, t["due"]))
        by_project: dict[str, list[dict]] = defaultdict(list)
        for t in tasks:
            by_project[names.get(t.get("project_id"), "Sin proyecto")].append(t)
        for project_name in sorted(by_project):
            lines.append(f"📁 {project_name}")
            for t in by_project[project_name]:
                due_time = ""
                if "T" in t["due"]:
                    try:
                        local = datetime.fromisoformat(t["due"].replace("Z", "+00:00")).astimezone(tz)
                        due_time = f" (⏰ {local.strftime('%H:%M')})"
                    except ValueError:
                        pass
                lines.append(f"  • {t['name']}{due_time}")
            lines.append("")
    if health_tasks:
        lines.append(f"🏃🏼‍➡️🥗 ({now.strftime('%A')})")
        lines.extend(f"  • {t['name']}" for t in health_tasks)

    return {"text": "\n".join(lines).rstrip(), "tasks": tasks, "health_tasks": health_tasks}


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
