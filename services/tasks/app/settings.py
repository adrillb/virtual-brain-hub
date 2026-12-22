"""Ajustes del resumen diario, editables desde Ajustes de la web: hora y bloques.

Se guardan en settings.json junto al servicio (fuera de git). DAILY_SUMMARY_TIME solo da la hora inicial.
"""

import json
import os
import re
import tempfile
import threading

from svc_common import ServiceError

from . import config

BLOCKS = {
    "todos_today": "ToDos de hoy",
    "todos_tomorrow": "ToDos de mañana",
    "todos_overdue": "ToDos atrasados",
    "meistertask": "Tareas de MeisterTask",
    "finances": "Finanzas",
}
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_lock = threading.Lock()


def _defaults() -> dict:
    return {"enabled": bool(config.DAILY_SUMMARY_TIME), "time": config.DAILY_SUMMARY_TIME or "06:30",
            "blocks": {k: True for k in BLOCKS}}


def get() -> dict:
    data = _defaults()
    try:
        saved = json.loads(config.SETTINGS_FILE.read_text())
    except (OSError, ValueError):
        return data
    data.update({k: saved[k] for k in ("enabled", "time") if k in saved})
    blocks = dict(saved.get("blocks") or {})
    if "todos_upcoming" in blocks:  # antes hoy y mañana eran un solo bloque: los dos heredan su valor
        old = blocks.pop("todos_upcoming")
        blocks = {"todos_today": old, "todos_tomorrow": old, **blocks}
    data["blocks"].update({k: bool(v) for k, v in blocks.items() if k in BLOCKS})
    return data


def update(patch: dict) -> dict:
    data = get()
    for key, value in patch.items():
        if key == "enabled":
            data["enabled"] = bool(value)
        elif key == "time":
            if not (isinstance(value, str) and _TIME.match(value)):
                raise ServiceError("invalid_arguments", "La hora va como HH:MM.", 422)
            data["time"] = value
        elif key == "blocks":
            if not isinstance(value, dict) or any(k not in BLOCKS for k in value):
                raise ServiceError("invalid_arguments", f"Bloques: {', '.join(BLOCKS)}.", 422)
            data["blocks"].update({k: bool(v) for k, v in value.items()})
        else:
            raise ServiceError("invalid_arguments", f"Ajuste desconocido: {key}.", 422)
    with _lock:
        fd, tmp = tempfile.mkstemp(dir=config.SETTINGS_FILE.parent, prefix=".settings-", suffix=".json")
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, config.SETTINGS_FILE)
    return data


def public() -> dict:
    return {"settings": get(), "blocks": BLOCKS}
