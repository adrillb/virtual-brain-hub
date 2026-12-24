"""Vigilancia de la Pi: avisa por Telegram (POST /notify del bot) cuando algo va mal y cuando se arregla.

- Servicio caído: no responde a /health durante `minutes` minutos. Aviso al caer y al volver.
- Temperatura por encima de `max_c`; disco usado por encima de `max_pct`; memoria disponible por
  debajo de `min_available_pct`. Aviso al pasar el umbral y al volver (con margen, para no repetir
  avisos si el valor baila alrededor del umbral).
- Coste del bot en el mes por encima de `max_eur`: un aviso al mes.
- Reinicio de la Pi (boots.py): un aviso al volver, diciendo si se apagó de golpe.
- Copias de seguridad (backups-svc): aviso si la última falla o si la última buena tiene más de 26 h.

Los ajustes y el mes del último aviso de coste se guardan en un JSON junto al gateway (fuera de git).
Si el que está caído es el propio bot, el aviso no puede llegar; se reintenta mientras siga caído.
"""

import asyncio
import json
import logging
import os
import tempfile
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from svc_common import INTERNAL_TOKEN_HEADER, USER_ID_HEADER, ServiceError

from . import config, system

logger = logging.getLogger(__name__)
TICK_S = 30
COST_EVERY_S = 1800

DEFAULTS = {
    "services": {"enabled": True, "minutes": 2},
    "temperature": {"enabled": True, "max_c": 75},
    "disk": {"enabled": True, "max_pct": 90},
    "memory": {"enabled": True, "min_available_pct": 10},
    "bot_cost": {"enabled": True, "max_eur": 5},
    "backups": {"enabled": True},
    "reboots": {"enabled": True},
}
BACKUP_LATE_H = 26
# (mínimo, máximo) de cada número editable.
LIMITS = {
    ("services", "minutes"): (1, 60), ("temperature", "max_c"): (40, 95), ("disk", "max_pct"): (50, 99),
    ("memory", "min_available_pct"): (2, 50), ("bot_cost", "max_eur"): (0.5, 500),
}
# Margen para dar por resuelto un aviso.
MARGIN = {"temperature": 5, "disk": 2, "memory": 5}

_lock = threading.Lock()


def _read_file() -> dict:
    try:
        return json.loads(config.WATCHDOG_FILE.read_text())
    except (OSError, ValueError):
        return {}


def _write_file(data: dict) -> None:
    path = config.WATCHDOG_FILE
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".watchdog-", suffix=".json")
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def get() -> dict:
    saved = _read_file().get("settings", {})
    out = json.loads(json.dumps(DEFAULTS))
    for key, block in out.items():
        if isinstance(saved.get(key), dict):
            block.update({k: v for k, v in saved[key].items() if k in block})
    return out


def update(patch) -> dict:
    if not isinstance(patch, dict):
        raise ServiceError("bad_watchdog", "Se espera un objeto", 422)
    with _lock:
        data = get()
        for key, value in patch.items():
            if key not in data or not isinstance(value, dict):
                raise ServiceError("bad_watchdog", f"Ajuste desconocido: {key}", 422)
            for k, v in value.items():
                if k == "enabled":
                    data[key][k] = bool(v)
                elif (key, k) in LIMITS:
                    lo, hi = LIMITS[(key, k)]
                    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
                        raise ServiceError("bad_watchdog", f"{key}.{k} va de {lo} a {hi}", 422)
                    data[key][k] = v
                else:
                    raise ServiceError("bad_watchdog", f"Ajuste desconocido: {key}.{k}", 422)
        file = _read_file()
        file["settings"] = data
        _write_file(file)
    return data


def _headers() -> dict:
    return {INTERNAL_TOKEN_HEADER: config.INTERNAL_TOKEN, USER_ID_HEADER: config.USER_ID}


class Watchdog:
    """Estado en memoria de lo que está mal ahora. `check` hace una pasada; `run` la repite."""

    def __init__(self, http: httpx.AsyncClient, send=None):
        self.http = http
        self.send = send or self._send
        self.down_since: dict[str, float] = {}
        self.alerted: set[str] = set()
        self.last_cost_check = 0.0
        self.readings: dict = {}

    async def _send(self, text: str) -> None:
        bot = config.SERVICES.get("bot")
        if not bot:
            raise RuntimeError("sin bot en SERVICES")
        r = await self.http.post(f"{bot}/notify", json={"user_id": config.USER_ID, "text": text},
                                 headers=_headers(), timeout=10)
        r.raise_for_status()

    async def _notify(self, key: str, text: str, active: bool) -> None:
        """Avisa al entrar (active) o salir de un problema, una sola vez por cambio."""
        if active == (key in self.alerted):
            return
        try:
            await self.send(text)
        except Exception as exc:
            logger.warning("[Vigilancia] no se pudo avisar (%s): %s", key, exc)
            return
        (self.alerted.add if active else self.alerted.discard)(key)
        logger.info("[Vigilancia] %s", text)

    async def _health(self, name: str, url: str) -> bool:
        try:
            r = await self.http.get(f"{url}/health", headers=_headers(), timeout=5)
            return r.status_code == 200
        except Exception:
            return False

    async def check(self, now: float | None = None, pi: dict | None = None) -> None:
        now = time.time() if now is None else now
        cfg = get()

        # Servicios
        if cfg["services"]["enabled"]:
            names = list(config.SERVICES)
            oks = await asyncio.gather(*(self._health(n, config.SERVICES[n]) for n in names))
            for name, ok in zip(names, oks):
                key = f"service:{name}"
                if ok:
                    since = self.down_since.pop(name, None)
                    if key in self.alerted and since is not None:
                        mins = max(1, round((now - since) / 60))
                        await self._notify(key, f"🟢 {name} vuelve a responder (estuvo caído unos {mins} min).", False)
                    continue
                since = self.down_since.setdefault(name, now)
                if now - since >= cfg["services"]["minutes"] * 60:
                    mins = round((now - since) / 60)
                    await self._notify(key, f"🔴 {name} no responde desde hace {mins} min.", True)
        else:
            self.down_since.clear()
            self.alerted = {k for k in self.alerted if not k.startswith("service:")}

        # Pi
        pi = pi if pi is not None else system.snapshot()
        temp = pi.get("temperature_c")
        mem = pi.get("memory_mb") or {}
        disk = pi.get("disk_gb") or {}
        disk_pct = round(100 * disk["used"] / disk["total"]) if disk.get("total") else None
        mem_pct = round(100 * mem["available"] / mem["total"]) if mem.get("total") else None
        self.readings = {"temperature_c": temp, "disk_pct": disk_pct, "memory_available_pct": mem_pct}

        t = cfg["temperature"]
        if temp is not None and t["enabled"]:
            if temp > t["max_c"]:
                await self._notify("temperature", f"🌡️ La Pi está a {temp:.0f} °C (aviso a partir de {t['max_c']} °C).", True)
            elif temp <= t["max_c"] - MARGIN["temperature"]:
                await self._notify("temperature", f"🌡️ La Pi ha vuelto a {temp:.0f} °C.", False)
        d = cfg["disk"]
        if disk_pct is not None and d["enabled"]:
            if disk_pct > d["max_pct"]:
                await self._notify("disk", f"💾 El disco de la Pi está al {disk_pct} % ({disk['free']} GB libres).", True)
            elif disk_pct <= d["max_pct"] - MARGIN["disk"]:
                await self._notify("disk", f"💾 El disco de la Pi ha vuelto al {disk_pct} %.", False)
        m = cfg["memory"]
        if mem_pct is not None and m["enabled"]:
            if mem_pct < m["min_available_pct"]:
                await self._notify("memory", f"🧠 A la Pi le queda poca memoria: {mem['available']} MB libres ({mem_pct} %).", True)
            elif mem_pct >= m["min_available_pct"] + MARGIN["memory"]:
                await self._notify("memory", f"🧠 La memoria de la Pi vuelve a estar bien ({mem_pct} % libre).", False)
        for key in ("temperature", "disk", "memory"):
            if not cfg[key]["enabled"]:
                self.alerted.discard(key)

        # Copias de seguridad
        if cfg["backups"]["enabled"] and "backups" in config.SERVICES:
            await self.check_backups(now)
        else:
            self.alerted -= {"backup_failed", "backup_late"}

        # Coste del bot (cada media hora)
        if cfg["bot_cost"]["enabled"] and now - self.last_cost_check >= COST_EVERY_S:
            self.last_cost_check = now
            await self.check_cost(cfg["bot_cost"]["max_eur"])

    async def check_backups(self, now: float) -> None:
        try:
            r = await self.http.get(f"{config.SERVICES['backups']}/api/status", headers=_headers(), timeout=10)
            r.raise_for_status()
            st = r.json()
        except Exception:
            return                              # si backups-svc está caído, ya avisa la regla de servicios
        last = st.get("last") or {}
        if last:
            if last.get("ok") is False:
                await self._notify("backup_failed", f"❌ La copia de seguridad ha fallado: {last.get('error', '?')}", True)
            else:
                await self._notify("backup_failed", "✅ Las copias de seguridad vuelven a funcionar.", False)
        ok_at = st.get("last_ok_at")
        if ok_at:
            age_h = (now - datetime.fromisoformat(ok_at).timestamp()) / 3600
            self.readings["backup_age_h"] = round(age_h, 1)
            if age_h > BACKUP_LATE_H:
                when = datetime.fromisoformat(ok_at).strftime("%d/%m %H:%M")
                await self._notify("backup_late", f"⏰ No hay copia de seguridad buena desde el {when}.", True)
            else:
                await self._notify("backup_late", "🗄️ Vuelve a haber copia de seguridad reciente.", False)

    async def month_cost(self) -> float | None:
        bot = config.SERVICES.get("bot")
        if not bot:
            return None
        month = datetime.now(ZoneInfo(config.TIMEZONE)).strftime("%Y-%m")
        r = await self.http.get(f"{bot}/api/activity", params={"days": 31}, headers=_headers(), timeout=10)
        r.raise_for_status()
        return round(sum(d["cost_eur"] for d in r.json()["days"] if d["date"].startswith(month)), 2)

    async def check_cost(self, max_eur: float) -> None:
        try:
            cost = await self.month_cost()
        except Exception as exc:
            logger.warning("[Vigilancia] no se pudo leer el coste del bot: %s", exc)
            return
        self.readings["bot_cost_eur"] = cost
        month = datetime.now(ZoneInfo(config.TIMEZONE)).strftime("%Y-%m")
        if cost is None or cost <= max_eur or _read_file().get("cost_alerted_month") == month:
            return
        try:
            await self.send(f"💸 El bot lleva {cost:.2f} € este mes (aviso a partir de {max_eur:g} €).")
        except Exception as exc:
            logger.warning("[Vigilancia] no se pudo avisar del coste: %s", exc)
            return
        with _lock:
            file = _read_file()
            file["cost_alerted_month"] = month
            _write_file(file)

    def status(self) -> dict:
        labels = {"temperature": "Temperatura", "disk": "Disco", "memory": "Memoria",
                  "backup_failed": "Copia fallida", "backup_late": "Copia atrasada"}
        active = [labels.get(k) or f"{k.split(':', 1)[1]} caído" for k in sorted(self.alerted)]
        return {"readings": self.readings, "active": active, "down": sorted(self.down_since)}

    async def run(self) -> None:
        await asyncio.sleep(20)                 # que arranquen los servicios tras un reinicio de la Pi
        while True:
            try:
                await self.check()
            except Exception:
                logger.exception("[Vigilancia] fallo en una pasada")
            await asyncio.sleep(TICK_S)
