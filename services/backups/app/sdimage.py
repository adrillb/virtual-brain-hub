"""Imagen completa de la SD a demanda: petición, estado y cifrado (la parte sin permisos de administrador).

1. El botón de la web crea SDIMAGE_DIR/request y systemd lanza deploy/sbin/vbh-sdimage como root.
2. Ese script prepara la imagen y la pasa comprimida a `python -m app.sdimage encrypt`, que corre como el
   usuario de siempre y la guarda cifrada con la clave pública de las copias.
3. El PC la recoge (scripts/sd-image.sh), la comprueba, la deja en OneDrive y avisa con `saved`: solo entonces
   se borra de la Pi.

Ficheros en SDIMAGE_DIR: request, image.json + la imagen (pendiente de recoger), saved.json (la última guardada).
"""

import hashlib
import json
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from svc_common import ServiceError

from . import backup, config

NAME = re.compile(r"^vbh-sd-\d{4}-\d{2}-\d{2}_\d{4}\.img\.zst\.age$")
RUNNING = ("copying", "checking", "compressing")
START_GRACE_S = 90            # systemd la lanza al momento; si no, es que falta desplegar la unidad


def _dir() -> Path:
    return config.SDIMAGE_DIR


def _read(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _write(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    tmp.chmod(0o600)
    tmp.replace(path)


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, backup.now_local().tzinfo).isoformat(timespec="seconds")


def _unit_active() -> bool:
    try:
        r = subprocess.run(["systemctl", "is-active", "vbh-sdimage.service"], capture_output=True, text=True, timeout=5)
        return r.stdout.strip() in ("active", "activating", "deactivating")
    except (OSError, subprocess.SubprocessError):
        return False


def status() -> dict:
    """state: idle, requested, copying, checking, compressing, ready (falta que la recoja el PC) o error."""
    out = {"state": "idle", "error": None, "started": None, "image": None, "saved": _read(_dir() / "saved.json")}
    image = _read(_dir() / "image.json")
    if image and (_dir() / image["file"]).is_file():
        out["image"] = image
        out["state"] = "ready"
    root = _read(config.SDIMAGE_STATUS) or {}
    request = _dir() / "request"
    if request.exists():
        age = time.time() - request.stat().st_mtime
        out["state"] = "requested"
        if age > START_GRACE_S and not _unit_active():
            out |= {"state": "error", "error": "La Pi no ha empezado a hacer la imagen (¿falta desplegar?)"}
    elif root.get("stage") in RUNNING:
        out |= {"state": root["stage"], "started": _iso(root["started"])}
        # Un corte de luz deja la fase a medias: sin la tarea en marcha, no está en curso.
        if time.time() - root["at"] > 10 and not _unit_active():
            out |= {"state": "error", "error": "Se interrumpió a medias (¿se reinició la Pi?)"}
    elif root.get("stage") == "error" and not (image and image["ts"] > root["at"]):
        out |= {"state": "error", "error": root.get("error") or "Error desconocido", "started": _iso(root["started"])}
    return out


def request() -> dict:
    if not config.PUBLIC_KEY:
        raise ServiceError("no_key", "Falta la clave de cifrado (BACKUP_PUBLIC_KEY)", 409)
    if status()["state"] in ("requested", *RUNNING):
        raise ServiceError("busy", "Ya se está haciendo una imagen", 409)
    _dir().mkdir(parents=True, exist_ok=True, mode=0o700)
    (_dir() / "request").unlink(missing_ok=True)      # una petición atascada: que cuente como nueva
    (_dir() / "request").touch(mode=0o600)
    return status()


# --- Lo que llama el script de la imagen (por tubería) -------------------------------------------

class _Out:
    """Escribe a disco calculando la huella por el camino."""

    def __init__(self, f):
        self.f, self.sha, self.bytes = f, hashlib.sha256(), 0

    def write(self, data) -> int:
        self.sha.update(data)
        self.bytes += len(data)
        return self.f.write(data)

    def flush(self) -> None:
        self.f.flush()


def _public_key() -> str:
    """La clave pública, también cuando se ejecuta fuera del servicio (sin su entorno)."""
    if config.PUBLIC_KEY:
        return config.PUBLIC_KEY
    for line in (config.SERVICE_DIR / ".env").read_text().splitlines():
        if line.startswith("BACKUP_PUBLIC_KEY="):
            return line.split("=", 1)[1].strip().strip("\"'")
    return ""


def discard() -> None:
    for name in ("image.part", "part.json"):
        (_dir() / name).unlink(missing_ok=True)


def encrypt(reader) -> None:
    import pyrage

    recipient = pyrage.x25519.Recipient.from_str(_public_key())
    _dir().mkdir(parents=True, exist_ok=True, mode=0o700)
    discard()
    with open(_dir() / "image.part", "wb") as f:
        (_dir() / "image.part").chmod(0o600)
        out = _Out(f)
        pyrage.encrypt_io(reader, out, [recipient])
    _write(_dir() / "part.json", {"sha256": out.sha.hexdigest(), "bytes": out.bytes})


def finish(raw_bytes: int) -> dict:
    """La imagen está entera: le pone nombre y quita la anterior que nadie recogió."""
    part = json.loads((_dir() / "part.json").read_text())
    now = backup.now_local()
    name = f"vbh-sd-{now:%Y-%m-%d_%H%M}.img.zst.age"
    (_dir() / "image.part").replace(_dir() / name)
    record = {"file": name, "at": now.isoformat(timespec="seconds"), "ts": time.time(), "raw_bytes": raw_bytes, **part}
    _write(_dir() / "image.json", record)
    discard()
    for path in _dir().iterdir():
        if NAME.match(path.name) and path.name != name:
            path.unlink()
    return record


def saved(name: str) -> dict:
    """El PC la tiene comprobada: se apunta y se borra de la Pi."""
    image = _read(_dir() / "image.json")
    if not NAME.match(name) or not image or image["file"] != name:
        raise ValueError("Esa no es la imagen pendiente")
    record = {**image, "saved_at": backup.now_local().isoformat(timespec="seconds")}
    _write(_dir() / "saved.json", record)
    (_dir() / "image.json").unlink()
    (_dir() / name).unlink(missing_ok=True)
    return record


def main(argv: list[str]) -> int:
    match argv:
        case ["encrypt"]:
            encrypt(sys.stdin.buffer)
        case ["finish", raw]:
            finish(int(raw))
        case ["discard"]:
            discard()
        case ["pending"]:
            image = _read(_dir() / "image.json")
            print(json.dumps(image if image and (_dir() / image["file"]).is_file() else None))
        case ["saved", name]:
            saved(name)
        case _:
            print("Uso: python -m app.sdimage encrypt | finish BYTES | discard | pending | saved FICHERO", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
