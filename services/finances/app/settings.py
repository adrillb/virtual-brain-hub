"""Ajustes de finances-svc, editables desde Ajustes de la web.

- budget_alerts: aviso por Telegram al llegar a cada umbral (%) de una categoría con presupuesto y/o del total.
- log_reminder: aviso si llevas `days` días sin apuntar nada, a la hora `time`.
- split_reminder: aviso semanal (weekday 0 = lunes, a la hora `time`) si quedan gastos por repartir.
- categories: nombres elegidos y qué categoría de gasto va en cada una de las 14 casillas de la app
  (None = casilla vacía; las que no están en ninguna casilla quedan ocultas al apuntar).

Se guardan en la tabla meta (clave "settings", JSON).
"""

import json
import re
import threading

from svc_common import ServiceError

from . import categories
from . import finance as fin

SLOTS = 14
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_lock = threading.Lock()


def _defaults() -> dict:
    return {
        "budget_alerts": {"enabled": True, "thresholds": [80, 100], "categories": True, "total": True},
        "log_reminder": {"enabled": True, "days": 3, "time": "21:00"},
        "split_reminder": {"enabled": True, "weekday": 6, "time": "20:00"},
        "categories": {"names": {}, "slots": [cid for cid, _, _ in categories.EXPENSE]},
    }


def get() -> dict:
    data = _defaults()
    raw = fin.store.get_meta("settings")
    if raw:
        saved = json.loads(raw)
        for key in data:
            if isinstance(saved.get(key), dict):
                data[key].update(saved[key])
    return data


def _bad(msg: str) -> ServiceError:
    return ServiceError("invalid_arguments", msg, 422)


def _check_alerts(value: dict, current: dict) -> dict:
    out = dict(current)
    for k, v in value.items():
        if k in ("enabled", "categories", "total"):
            out[k] = bool(v)
        elif k == "thresholds":
            if (not isinstance(v, list) or not 1 <= len(v) <= 4
                    or not all(isinstance(x, int) and 10 <= x <= 200 for x in v)):
                raise _bad("Umbrales: de 1 a 4 porcentajes entre 10 y 200.")
            out[k] = sorted(set(v))
        else:
            raise _bad(f"Ajuste de alertas desconocido: {k}.")
    return out


def _check_reminder(value: dict, current: dict) -> dict:
    out = dict(current)
    for k, v in value.items():
        if k == "enabled":
            out[k] = bool(v)
        elif k == "days":
            if not (isinstance(v, int) and 1 <= v <= 30):
                raise _bad("El recordatorio va de 1 a 30 días sin apuntar.")
            out[k] = v
        elif k == "time":
            if not (isinstance(v, str) and _TIME.match(v)):
                raise _bad("La hora va como HH:MM.")
            out[k] = v
        else:
            raise _bad(f"Ajuste del recordatorio desconocido: {k}.")
    return out


def _check_split(value: dict, current: dict) -> dict:
    out = dict(current)
    for k, v in value.items():
        if k == "enabled":
            out[k] = bool(v)
        elif k == "weekday" and isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 6:
            out[k] = v
        elif k == "time" and isinstance(v, str) and _TIME.match(v):
            out[k] = v
        else:
            raise _bad(f"Aviso de gastos por repartir no válido: {k}.")
    return out


def _check_categories(value: dict, current: dict) -> dict:
    out = dict(current)
    for k, v in value.items():
        if k == "names":
            if not isinstance(v, dict) or any(cid not in categories.NAMES for cid in v):
                raise _bad("Nombre para una categoría que no existe.")
            names = {}
            for cid, name in v.items():
                name = " ".join(str(name or "").split())[:30]
                if name and name != categories.DEFAULT_NAMES[cid]:
                    names[cid] = name
            out["names"] = names
        elif k == "slots":
            expense = {cid for cid, _, _ in categories.EXPENSE}
            if not isinstance(v, list) or len(v) != SLOTS or any(x is not None and x not in expense for x in v):
                raise _bad(f"Las casillas son {SLOTS}, cada una con una categoría de gasto o vacía.")
            used = [x for x in v if x]
            if len(used) != len(set(used)):
                raise _bad("Una categoría solo puede estar en una casilla.")
            if not used:
                raise _bad("Deja al menos una categoría de gasto visible.")
            out["slots"] = v
        else:
            raise _bad(f"Ajuste de categorías desconocido: {k}.")
    return out


def update(patch: dict) -> dict:
    with _lock:
        data = get()
        for key, value in patch.items():
            if not isinstance(value, dict):
                raise _bad(f"{key} debe ser un objeto.")
            if key == "budget_alerts":
                data[key] = _check_alerts(value, data[key])
            elif key == "log_reminder":
                data[key] = _check_reminder(value, data[key])
            elif key == "split_reminder":
                data[key] = _check_split(value, data[key])
            elif key == "categories":
                data[key] = _check_categories(value, data[key])
            else:
                raise _bad(f"Ajuste desconocido: {key}.")
        fin.store.set_meta("settings", json.dumps(data))
    categories.apply_names(data["categories"]["names"])
    return data


def load() -> None:
    """Al arrancar: aplica los nombres guardados."""
    categories.apply_names(get()["categories"]["names"])
