"""Reinicios de la Pi: detecta que ha arrancado de nuevo, si se apagó de golpe, y avisa por Telegram.

- Linux da un identificador distinto a cada arranque: si no es el guardado, ha habido un reinicio.
- Al cerrarse, la web deja una marca (`clean_stop`). Si al arrancar no está, la Pi se apagó sin avisar:
  un corte de luz, el cargador o un bloqueo (no se pueden distinguir).
- La hora en que se fue es la marca o, si fue de golpe, la última medida de la conexión (una por minuto).

La Pi no tiene reloj con pila: hasta que sincroniza la hora por internet va atrasada, así que se espera a
eso para calcular cuándo volvió. Se guarda en un JSON junto al gateway (fuera de git).
"""

import asyncio
import json
import logging
import os
import tempfile
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import config, system

logger = logging.getLogger(__name__)
RETRY_S = 30
KEEP = 500                                               # años de reinicios, para el recuento
MONTH_S = 30 * 86400
CLOCK_OK = Path("/run/systemd/timesync/synchronized")    # systemd lo crea al sincronizar; /run se vacía al arrancar


def boot_id() -> str | None:
    return system._read("/proc/sys/kernel/random/boot_id")


def _read() -> dict:
    try:
        data = json.loads(config.BOOTS_FILE.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(data: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=config.BOOTS_FILE.parent, prefix=".boots-", suffix=".json")
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())                             # que un corte de luz no lo deje a medias
    os.replace(tmp, config.BOOTS_FILE)


def started(last_seen: int | None, current: str | None = None) -> None:
    """Al arrancar la web. last_seen: última medida guardada antes de este arranque."""
    current = current or boot_id()
    if not current:
        return
    data = _read()
    if data.get("boot_id") and data["boot_id"] != current:
        clean = data.get("clean_stop")
        data["events"] = [{"boot_id": current, "sudden": clean is None, "off": clean or last_seen, "on": None,
                           "done": False}, *data.get("events", [])][:KEEP]
    data.setdefault("since", int(time.time()))
    data.update(boot_id=current, clean_stop=None)
    _write(data)


def stopping() -> None:
    """Al cerrarse la web con normalidad: por un apagado ordenado o por un despliegue (mismo arranque)."""
    data = _read()
    if data.get("boot_id"):
        data["clean_stop"] = int(time.time())
        _write(data)


def _when(at: int, now: float) -> str:
    tz = ZoneInfo(config.TIMEZONE)
    d = datetime.fromtimestamp(at, tz)
    same_day = d.date() == datetime.fromtimestamp(now, tz).date()
    return f"a las {d:%H:%M}" if same_day else f"el {d.day}/{d.month} a las {d:%H:%M}"


def _lasted(seconds: int) -> str:
    minutes = max(1, round(seconds / 60))
    if minutes < 60:
        return f"{minutes} min"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes} min" if hours < 24 else f"{hours // 24} d {hours % 24} h"


def message(event: dict, now: float) -> str:
    off, on = event["off"], event["on"]
    back = f" y ha vuelto {_when(on, now)}" if on else " y ya está en marcha"
    lasted = f" ({_lasted(on - off)} apagada)" if on and off and on > off else ""
    if event["sudden"]:
        gone = f" {_when(off, now)}, más o menos," if off else ""
        return (f"⚡ La Raspberry se apagó de golpe{gone}{back}{lasted}. "
                "Puede haber sido un corte de luz, el cargador o un bloqueo.")
    gone = f" {_when(off, now)}" if off else ""
    return f"🔄 La Raspberry se apagó con normalidad{gone}{back}{lasted}."


async def settle(send, enabled: bool, now: float | None = None, uptime: int | None = None) -> None:
    """Completa y avisa los reinicios pendientes. Si `send` falla, el resto queda para otra vuelta."""
    now = time.time() if now is None else now
    uptime = system.uptime_s() if uptime is None else uptime
    data = _read()
    pending = [e for e in data.get("events", []) if not e["done"]]
    for event in reversed(pending):                      # del más antiguo al más reciente
        if event["on"] is None and event["boot_id"] == data["boot_id"] and uptime is not None:
            event["on"] = int(now - uptime)
        if enabled:
            await send(message(event, now))
        event["done"] = True
        _write(data)
        logger.info("[Reinicios] %s", message(event, now))


async def run(send, enabled) -> None:
    """Espera a tener la hora buena y al bot, y avisa. Reintenta hasta conseguirlo."""
    while any(not e["done"] for e in _read().get("events", [])):
        if CLOCK_OK.exists():
            try:
                await settle(send, enabled())
                return
            except Exception as exc:
                logger.warning("[Reinicios] no se pudo avisar todavía: %s", exc)
        await asyncio.sleep(RETRY_S)


def history(limit: int = 5) -> dict:
    """Los últimos reinicios y cuántos ha habido (y de golpe) en 30 días y en total."""
    data = _read()
    events = data.get("events", [])
    # Sin ninguna hora (raro: un arranque que ni llegó a sincronizarla) solo cuenta en el total.
    month = [e for e in events if (e["on"] or e["off"] or 0) >= time.time() - MONTH_S]
    count = lambda es: {"all": len(es), "sudden": sum(e["sudden"] for e in es)}  # noqa: E731
    return {"since": data.get("since"), "month": count(month), "total": count(events),
            "events": [{k: e[k] for k in ("sudden", "off", "on")} for e in events[:limit]]}
