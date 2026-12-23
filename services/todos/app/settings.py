"""Ajustes de todos-svc, editables desde Ajustes de la web: repaso, avisos urgentes y ToDos.

Se guardan en la tabla meta (clave "settings", JSON). Las variables de entorno solo dan los valores
iniciales; desde que se guardan, mandan los de la base de datos (y valen al momento, sin reiniciar).
"""

import json
import threading
from datetime import datetime, timedelta

from svc_common import ServiceError

from . import config
from . import logic as lg

FMT = "%Y-%m-%dT%H:%M"
REVIEW_FREQUENCIES = {"weekly": "Semanal", "biweekly": "Quincenal", "monthly": "Mensual", "quarterly": "Trimestral"}
REVIEW_TITLES = {"weekly": "semanal", "biweekly": "quincenal", "monthly": "mensual", "quarterly": "trimestral"}

_lock = threading.Lock()


def _now() -> datetime:
    from .reminders import now_local  # evita el import circular
    return now_local()


def add_months(d: datetime, months: int, day: int) -> datetime:
    """Suma meses conservando el día de referencia (31 → último día de los meses cortos)."""
    import calendar
    y, m = divmod(d.month - 1 + months, 12)
    y, m = d.year + y, m + 1
    return d.replace(year=y, month=m, day=min(day, calendar.monthrange(y, m)[1]))


def advance(at: datetime, frequency: str, day: int) -> datetime:
    if frequency == "weekly":
        return at + timedelta(days=7)
    if frequency == "biweekly":
        return at + timedelta(days=14)
    return add_months(at, 3 if frequency == "quarterly" else 1, day)


def _initial_review_next() -> str | None:
    """Primer próximo repaso a partir de TODOS_REVIEW_DAY/TIME (y del último enviado, si lo hubo)."""
    if not config.REVIEW_TIME:
        return None
    now = _now()
    hour, minute = (int(x) for x in config.REVIEW_TIME.split(":"))
    base = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    candidate = add_months(base.replace(day=1), 0, config.REVIEW_DAY)
    if candidate <= now or lg.store.get_meta("review_sent") == now.strftime("%Y-%m"):
        candidate = add_months(candidate.replace(day=1), 1, config.REVIEW_DAY)
    return candidate.strftime(FMT)


def _defaults() -> dict:
    next_at = _initial_review_next()
    return {
        "review_enabled": next_at is not None,
        "review_frequency": "monthly",
        "review_next_at": next_at,
        "review_day": config.REVIEW_DAY,     # día de referencia de las frecuencias mensual y trimestral
        "nag_minutes": config.NAG_MINUTES,
        "nag_max_hours": config.NAG_MAX_HOURS,
        "default_horizon": "today",
    }


def get() -> dict:
    with _lock:
        raw = lg.store.get_meta("settings")
        if raw is None:
            data = _defaults()
            lg.store.set_meta("settings", json.dumps(data))
            return data
        # Solo claves vigentes: un ajuste retirado (notify_today) puede seguir guardado.
        known = _static_defaults()
        return {**known, **{k: v for k, v in json.loads(raw).items() if k in known}}


def _static_defaults() -> dict:
    # Para claves nuevas en ajustes ya guardados: sin recalcular el próximo repaso.
    return {"review_enabled": False, "review_frequency": "monthly", "review_next_at": None,
            "review_day": config.REVIEW_DAY, "nag_minutes": config.NAG_MINUTES,
            "nag_max_hours": config.NAG_MAX_HOURS, "default_horizon": "today"}


def _bad(msg: str) -> ServiceError:
    return ServiceError("invalid_arguments", msg, 422)


def update(patch: dict) -> dict:
    """Cambia solo las claves enviadas, validándolas. Devuelve los ajustes completos."""
    current = get()
    data = dict(current)
    for key, value in patch.items():
        if key == "review_enabled":
            data[key] = bool(value)
        elif key == "review_frequency":
            if value not in REVIEW_FREQUENCIES:
                raise _bad(f"Frecuencia desconocida: {value}. Usa: {', '.join(REVIEW_FREQUENCIES)}.")
            data[key] = value
        elif key == "review_next_at":
            try:
                at = datetime.strptime(str(value).replace(" ", "T")[:16], FMT)
            except ValueError:
                raise _bad("La fecha del próximo repaso va como AAAA-MM-DD HH:MM.")
            if at <= _now():
                raise _bad("El próximo repaso tiene que ser en el futuro.")
            data[key] = at.strftime(FMT)
            data["review_day"] = at.day
        elif key == "nag_minutes":
            if not (isinstance(value, int) and 1 <= value <= 240):
                raise _bad("Los urgentes insisten cada 1 a 240 minutos.")
            data[key] = value
        elif key == "nag_max_hours":
            if not (isinstance(value, (int, float)) and 0.5 <= value <= 48):
                raise _bad("Los urgentes insisten durante 0,5 a 48 horas.")
            data[key] = float(value)
        elif key == "default_horizon":
            if value not in lg.HORIZONS or value == "date":
                raise _bad(f"Plazo por defecto desconocido: {value}.")
            data[key] = value
        else:
            raise _bad(f"Ajuste desconocido: {key}.")
    if data["review_enabled"] and not data["review_next_at"]:
        raise _bad("Para activar el repaso, indica cuándo es el próximo.")
    with _lock:
        lg.store.set_meta("settings", json.dumps(data))
    return data


def set_review_next(value: str) -> None:
    """Tras enviar el repaso: programa el siguiente (sin validar que sea futuro, lo calcula el planificador)."""
    with _lock:
        data = {**_static_defaults(), **json.loads(lg.store.get_meta("settings") or "{}")}
        data["review_next_at"] = value
        lg.store.set_meta("settings", json.dumps(data))


def public() -> dict:
    """Los ajustes y las opciones, para la web."""
    return {"settings": get(), "review_frequencies": REVIEW_FREQUENCIES,
            "horizons": {k: v for k, v in lg.HORIZONS.items() if k != "date"}}
