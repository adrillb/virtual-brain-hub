"""Datos de la pantalla de tareas de la web: atrasadas, hoy, próximos días y recuento por proyecto.

Una sola pasada por las tareas abiertas, filtrada con los mismos permisos que las tools.
"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import config
from . import meistertask as mt
from .permissions import UserConfig, _readable


def build_dashboard(user: UserConfig, days: int = 7) -> dict:
    today = datetime.now(ZoneInfo(config.TIMEZONE)).date()
    today_s = today.isoformat()
    until_s = (today + timedelta(days=days - 1)).isoformat()

    names = {p["id"]: p["name"] for p in mt.get_projects() if user.can(p["id"])}
    tasks = [t for t in mt.open_tasks_local(config.TIMEZONE)
             if _readable(user, t.get("project_id"), t.get("section_id"))]
    for t in tasks:
        t["project_name"] = names.get(t.get("project_id"), f"Proyecto {t.get('project_id')}")
    tasks.sort(key=mt.due_sort_key)

    overdue = [t for t in tasks if t["due_local_date"] and t["due_local_date"] < today_s]
    due_today = [t for t in tasks if t["due_local_date"] == today_s]
    upcoming = [t for t in tasks if t["due_local_date"] and today_s < t["due_local_date"] <= until_s]

    by_project: dict[int, dict] = {}
    for t in tasks:
        row = by_project.setdefault(t.get("project_id"), {
            "project_id": t.get("project_id"), "project_name": t["project_name"],
            "open": 0, "overdue": 0, "today": 0, "upcoming": 0, "no_due": 0,
        })
        row["open"] += 1
        d = t["due_local_date"]
        if not d:
            row["no_due"] += 1
        elif d < today_s:
            row["overdue"] += 1
        elif d == today_s:
            row["today"] += 1
        elif d <= until_s:
            row["upcoming"] += 1

    return {
        "today": today_s,
        "until": until_s,
        "overdue": overdue,
        "due_today": due_today,
        "upcoming": upcoming,
        "by_project": sorted(by_project.values(), key=lambda r: (-r["open"], r["project_name"])),
        "totals": {"open": len(tasks), "overdue": len(overdue), "today": len(due_today),
                   "upcoming": len(upcoming)},
    }
