"""Estado, ajustes, envío al canal de Telegram y programador de las copias.

state.json (en BACKUPS_DIR, junto a las copias):
  settings          {"time": "HH:MM", "channel": bool}
  last              ficha del último intento (ok, at, error, file, bytes, counts, channel…)
  last_ok_at        cuándo salió bien la última copia (la vigilancia avisa si pasan más de 26 h)
  last_daily_date   día de la última copia diaria buena (para no repetirla)
  channel_messages  copias subidas al canal: [{message_id, date, file, at, deleted, stuck}]

Canal: cada copia diaria se sube y se borra la anterior salvo si era de domingo o de día 1 (esas se
quedan). Telegram solo deja borrar mensajes de menos de 48 h: si no se puede, se marca y no se insiste.
"""

import base64
import json
import logging
import re
import threading
import time
from datetime import date, datetime, timedelta

import httpx

from svc_common import INTERNAL_TOKEN_HEADER, ServiceError

from . import backup, config

logger = logging.getLogger(__name__)
TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
RETRY_S = 1800
_lock = threading.Lock()          # una copia cada vez
_state_lock = threading.Lock()


def _state_path():
    return config.BACKUPS_DIR / "state.json"


def load() -> dict:
    try:
        data = json.loads(_state_path().read_text())
    except (OSError, ValueError):
        data = {}
    data.setdefault("settings", {})
    data["settings"] = {"time": config.DEFAULT_TIME, "channel": True, **data["settings"]}
    data.setdefault("channel_messages", [])
    return data


def save(data: dict) -> None:
    config.BACKUPS_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = _state_path().with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    tmp.replace(_state_path())


def update_settings(patch: dict) -> dict:
    if not isinstance(patch, dict):
        raise ServiceError("invalid_arguments", "Se espera un objeto", 422)
    with _state_lock:
        data = load()
        for k, v in patch.items():
            if k == "time":
                if not (isinstance(v, str) and TIME.match(v)):
                    raise ServiceError("invalid_arguments", "La hora va como HH:MM", 422)
                data["settings"]["time"] = v
                # Cambiar la hora a una ya pasada hoy no fuerza otra copia hoy si ya se hizo.
            elif k == "channel":
                data["settings"]["channel"] = bool(v)
            else:
                raise ServiceError("invalid_arguments", f"Ajuste desconocido: {k}", 422)
        save(data)
    return data["settings"]


# --- Canal de Telegram (a través del bot) -----------------------------------------------------

def _bot(path: str, body: dict) -> dict:
    r = httpx.post(f"{config.BOT_URL}{path}", json=body, headers={INTERNAL_TOKEN_HEADER: config.INTERNAL_TOKEN},
                   timeout=60)
    if r.status_code >= 400:
        try:
            detail = r.json().get("error", {}).get("message") or r.text
        except ValueError:
            detail = r.text
        raise RuntimeError(f"{r.status_code}: {detail}"[:300])
    return r.json()


def keeper(d: date) -> bool:
    """Las copias de domingo y de día 1 se quedan en el canal."""
    return d.weekday() == 6 or d.day == 1


def rotate(messages: list[dict], new: dict, delete) -> None:
    """Tras subir `new`, borra del canal la del mismo día y las anteriores que no se quedan."""
    new_date = date.fromisoformat(new["date"])
    for m in messages:
        if m is new or m.get("deleted") or m.get("stuck"):
            continue
        d = date.fromisoformat(m["date"])
        if d == new_date or (d < new_date and not keeper(d)):
            try:
                delete(m["message_id"])
                m["deleted"] = True
            except Exception as exc:
                m["stuck"] = True               # >48 h u otro motivo: se queda, no se insiste
                logger.warning("[Copias] no se pudo borrar del canal la copia del %s: %s", m["date"], exc)


def _bot_delete(message_id: int) -> None:
    r = _bot("/backup/delete", {"message_id": message_id})
    if not r.get("deleted"):
        raise RuntimeError(r.get("error") or "no borrado")


def send_to_channel(record: dict, data: dict, send=None, delete=None) -> dict:
    """Sube la copia al canal y aplica la rotación. Devuelve {ok, message_id | error}."""
    send = send or (lambda body: _bot("/backup/send", body)["message_id"])
    delete = delete or _bot_delete
    content = (config.BACKUPS_DIR / record["file"]).read_bytes()
    try:
        message_id = send({"filename": record["file"], "content_b64": base64.b64encode(content).decode(),
                           "caption": backup.caption(record)})
    except Exception as exc:
        logger.warning("[Copias] no se pudo subir al canal: %s", exc)
        return {"ok": False, "error": str(exc)[:300]}
    new = {"message_id": message_id, "date": record["at"][:10], "file": record["file"], "at": record["at"]}
    data["channel_messages"].append(new)
    rotate(data["channel_messages"], new, delete)
    # Solo se guarda lo reciente o lo que sigue en el canal.
    cutoff = (date.fromisoformat(new["date"]) - timedelta(days=60)).isoformat()
    data["channel_messages"] = [m for m in data["channel_messages"] if not m.get("deleted") or m["date"] >= cutoff]
    return {"ok": True, "message_id": message_id}


# --- Hacer una copia ---------------------------------------------------------------------------

def run(reason: str = "daily", to_channel: bool = True) -> dict:
    """Hace una copia (y la sube al canal si toca). Devuelve la ficha guardada en state.last."""
    if not _lock.acquire(timeout=1):
        raise ServiceError("busy", "Ya se está haciendo una copia", 409)
    try:
        try:
            record = {"ok": True, **backup.create(reason)}
        except Exception as exc:
            logger.exception("[Copias] fallo haciendo la copia")
            record = {"ok": False, "at": backup.now_local().isoformat(timespec="seconds"), "reason": reason,
                      "error": getattr(exc, "message", None) or str(exc) or type(exc).__name__}
        with _state_lock:
            data = load()
            if record["ok"]:
                if to_channel and data["settings"]["channel"] and config.BOT_URL:
                    record["channel"] = send_to_channel(record, data)
                data["last_ok_at"] = record["at"]
                if reason == "daily":
                    data["last_daily_date"] = record["at"][:10]
            data["last"] = record
            save(data)
        return record
    finally:
        _lock.release()


def status() -> dict:
    data = load()
    files = backup.list_files()
    now = backup.now_local()
    hh, mm = map(int, data["settings"]["time"].split(":"))
    nxt = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if data.get("last_daily_date") == now.date().isoformat():
        nxt += timedelta(days=1)
    elif nxt <= now:
        nxt = now                              # toca ya (la hará el programador en menos de un minuto)
    in_channel = [m for m in data["channel_messages"] if not m.get("deleted")]
    return {
        "settings": data["settings"], "last": data.get("last"), "last_ok_at": data.get("last_ok_at"),
        "next_run": nxt.isoformat(timespec="minutes"), "files": files,
        "total_bytes": sum(f["bytes"] for f in files), "channel_configured": bool(config.BOT_URL),
        "channel_count": len(in_channel), "key_configured": bool(config.PUBLIC_KEY),
    }


def due(data: dict, now: datetime, last_attempt: float, mono: float) -> bool:
    """¿Toca la copia diaria? A la hora elegida, si hoy no hay una buena; si falla, se reintenta cada 30 min."""
    if data.get("last_daily_date") == now.date().isoformat():
        return False
    if now.strftime("%H:%M") < data["settings"]["time"]:
        return False
    return mono - last_attempt >= RETRY_S


class Scheduler:
    def __init__(self):
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="backups", daemon=True)
        self._last_attempt = -RETRY_S

    def start(self) -> None:
        self._thread.start()
        s = load()["settings"]
        logger.info("[Copias] en marcha: diaria a las %s, canal %s, en %s", s["time"],
                    "sí" if s["channel"] and config.BOT_URL else "no", config.BACKUPS_DIR)

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        self._stop.wait(30)                    # que arranque el resto tras un reinicio de la Pi
        while not self._stop.is_set():
            try:
                mono = time.monotonic()
                if due(load(), backup.now_local(), self._last_attempt, mono):
                    self._last_attempt = mono
                    run("daily", to_channel=True)
            except Exception:
                logger.exception("[Copias] fallo en el programador")
            self._stop.wait(30)
