"""Índice de tareas para el buscador de la web: todas las abiertas y, si se pide, también las completadas.

Solo API de MeisterTask (sin el modelo). La web descarga el índice una vez y filtra mientras se escribe.
Se guarda unos minutos en memoria porque las completadas pueden ser miles de tareas (varias páginas).
"""

import threading
import time
from zoneinfo import ZoneInfo

from . import config
from . import meistertask as mt
from .permissions import UserConfig, _readable

CACHE_S = 300
_cache: dict[str, tuple[float, list[dict]]] = {}
_lock = threading.Lock()


def _light(t: dict, tz: ZoneInfo, done: bool) -> dict:
    day, hour = mt._local_due(t.get("due") or "", tz)
    finished = None
    if done and t.get("status_updated_at"):
        finished, _ = mt._local_due(t["status_updated_at"], tz)
    return {
        "id": t["id"], "name": t["name"], "notes": (t.get("notes") or "")[:300],
        "project_id": t.get("project_id"), "section_id": t.get("section_id"),
        "section_name": t.get("section_name", ""),
        "due_local_date": day.isoformat() if day else None, "due_local_time": hour,
        "done": done, "done_date": finished.isoformat() if finished else None,
        "token": t.get("token"),
    }


def _fetch(status: str) -> list[dict]:
    now = time.monotonic()
    with _lock:
        hit = _cache.get(status)
        if hit and now - hit[0] < CACHE_S:
            return hit[1]
    tz = ZoneInfo(config.TIMEZONE)
    tasks = [_light(t, tz, status == "completed") for t in mt.iter_tasks(status)]
    with _lock:
        _cache[status] = (now, tasks)
    return tasks


def clear_cache() -> None:
    with _lock:
        _cache.clear()


def search_index(user: UserConfig, include_done: bool, refresh: bool = False) -> dict:
    if refresh:
        clear_cache()
    names = {p["id"]: p["name"] for p in mt.get_projects() if user.can(p["id"])}
    tasks = _fetch("open") + (_fetch("completed") if include_done else [])
    visible = []
    for t in tasks:
        if not _readable(user, t.get("project_id"), t.get("section_id")):
            continue
        visible.append({**t, "project_name": names.get(t.get("project_id"), f"Proyecto {t.get('project_id')}")})
    return {"tasks": visible, "include_done": include_done, "cached_for_s": CACHE_S}
