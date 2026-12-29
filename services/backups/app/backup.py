"""Copias de seguridad: una copia = un .tar.gz cifrado con age con todo lo que solo vive en la Pi.

Contenido (rutas dentro del .tar.gz):
  manifest.json            fecha, motivo, commit, recuentos y sha256 de cada fichero
  db/<nombre>.db           cada base de datos, copiada con la copia nativa de SQLite y comprobada
  settings/<ruta>          ajustes en JSON (apariencia, vigilancia, resumen diario)
  secrets/<ruta>           .env, users.json y prompt_rules.txt
  logs/journal.txt         logs de systemd de la plataforma de los últimos días

Retención en la Pi: todas las de las últimas 48 horas y, de las anteriores, 7 diarias, 4 semanales y 12
mensuales (la más reciente de cada día, semana y mes).
"""

import hashlib
import io
import json
import logging
import re
import sqlite3
import subprocess
import tarfile
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pyrage
from pyrage import x25519

from svc_common import ServiceError

from . import config

logger = logging.getLogger(__name__)
NAME = re.compile(r"^vbh-backup-(\d{4}-\d{2}-\d{2})_(\d{4})(?:-[a-z-]+)?\.tar\.gz\.age$")
# Con una sola por día, dos despliegues seguidos borrarían la copia previa al primero, que puede ser la buena.
KEEP_ALL_H = 48
KEEP_DAILY, KEEP_WEEKLY, KEEP_MONTHLY = 7, 4, 12


def now_local() -> datetime:
    return datetime.now(ZoneInfo(config.TIMEZONE))


def _recipient():
    if not config.PUBLIC_KEY:
        raise ServiceError("no_key", "Falta BACKUP_PUBLIC_KEY: sin clave no se hacen copias (nunca sin cifrar)", 503)
    try:
        return x25519.Recipient.from_str(config.PUBLIC_KEY)
    except Exception:
        raise ServiceError("bad_key", "BACKUP_PUBLIC_KEY no es una clave pública de age (age1…)", 503)


def _copy_db(src: Path, dst: Path) -> dict:
    """Copia nativa de SQLite (consistente aunque el servicio esté escribiendo) y comprobación."""
    source = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    target = sqlite3.connect(dst)
    try:
        source.backup(target)
        check = target.execute("PRAGMA integrity_check").fetchone()[0]
        if check != "ok":
            raise ServiceError("corrupt_db", f"{src.name} no pasa integrity_check: {check}", 500)
        tables = [r[0] for r in target.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        return {"tables": len(tables)}
    finally:
        source.close()
        target.close()


def _count(db: Path, sql: str) -> int | None:
    try:
        con = sqlite3.connect(db)
        try:
            return con.execute(sql).fetchone()[0]
        finally:
            con.close()
    except sqlite3.Error:
        return None


COUNTS = {
    "movimientos": ("finances", "SELECT COUNT(*) FROM transactions WHERE deleted_at IS NULL"),
    "todos_pendientes": ("todos", "SELECT COUNT(*) FROM todos WHERE done_at IS NULL AND deleted_at IS NULL"),
    "todos_total": ("todos", "SELECT COUNT(*) FROM todos WHERE deleted_at IS NULL"),
    "avisos": ("todos", "SELECT COUNT(*) FROM reminders WHERE deleted_at IS NULL AND next_at IS NOT NULL"),
    "fichas_archivo": ("archive", "SELECT COUNT(*) FROM entries WHERE deleted_at IS NULL"),
    "mensajes_bot": ("bot", "SELECT COUNT(*) FROM interactions"),
}


def _secret_files() -> list[Path]:
    root = config.ROOT
    out = []
    for path in sorted(root.rglob("*")):
        if path.name in config.SECRET_NAMES and path.is_file():
            rel = path.relative_to(root)
            if not any(part in {".venv", "node_modules", ".git"} for part in rel.parts):
                out.append(path)
    return out


def _journal() -> bytes | None:
    if not config.LOG_DAYS:
        return None
    try:
        r = subprocess.run(["journalctl", "-u", "vbh-*", "--since", f"-{int(config.LOG_DAYS)} days",
                            "--no-pager", "-o", "short-iso"], capture_output=True, timeout=60)
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None


def _git_commit() -> str:
    try:
        return subprocess.run(["git", "-C", str(config.ROOT), "rev-parse", "--short", "HEAD"],
                              capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def create(reason: str = "daily") -> dict:
    """Hace una copia cifrada en BACKUPS_DIR y devuelve su ficha (nombre, tamaño, recuentos…)."""
    recipient = _recipient()
    started = time.monotonic()
    at = now_local()
    files: dict[str, bytes] = {}
    counts: dict[str, int | None] = {}
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        dbs = {}
        for name, path in config.DATABASES.items():
            if not path.exists():
                continue
            dst = tmpdir / f"{name}.db"
            dbs[name] = _copy_db(path, dst)
            files[f"db/{name}.db"] = dst.read_bytes()
        for key, (db, sql) in COUNTS.items():
            if db in dbs:
                counts[key] = _count(tmpdir / f"{db}.db", sql)
    for rel in config.SETTINGS_FILES:
        path = config.ROOT / rel
        if path.is_file():
            files[f"settings/{rel}"] = path.read_bytes()
    for path in _secret_files():
        files[f"secrets/{path.relative_to(config.ROOT)}"] = path.read_bytes()
    if (journal := _journal()) is not None:
        files["logs/journal.txt"] = journal
    if not any(k.startswith("db/") for k in files):
        raise ServiceError("nothing_to_backup", "No se ha encontrado ninguna base de datos que copiar", 500)

    manifest = {
        "created_at": at.isoformat(timespec="seconds"), "reason": reason, "commit": _git_commit(),
        "counts": counts, "files": {k: {"bytes": len(v), "sha256": hashlib.sha256(v).hexdigest()} for k, v in files.items()},
    }
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz", compresslevel=9) as tar:
        for name, data in [("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1).encode()), *files.items()]:
            info = tarfile.TarInfo(name)
            info.size, info.mtime, info.mode = len(data), int(at.timestamp()), 0o600
            tar.addfile(info, io.BytesIO(data))
    encrypted = pyrage.encrypt(buf.getvalue(), [recipient])

    config.BACKUPS_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    suffix = "" if reason == "daily" else f"-{re.sub(r'[^a-z-]', '', reason)[:20]}"
    filename = f"vbh-backup-{at:%Y-%m-%d_%H%M}{suffix}.tar.gz.age"
    path = config.BACKUPS_DIR / filename
    tmp_path = path.with_suffix(".part")
    tmp_path.write_bytes(encrypted)
    tmp_path.chmod(0o600)
    tmp_path.replace(path)
    removed = prune()
    logger.info("[Copias] %s (%d KB, %s) en %.1f s; borradas por antigüedad: %d",
                filename, len(encrypted) // 1024, reason, time.monotonic() - started, len(removed))
    return {"file": filename, "bytes": len(encrypted), "at": manifest["created_at"], "reason": reason,
            "counts": counts, "contents": sorted(files), "removed": removed}


def list_files() -> list[dict]:
    if not config.BACKUPS_DIR.is_dir():
        return []
    out = []
    for path in config.BACKUPS_DIR.iterdir():
        m = NAME.match(path.name)
        if m:
            out.append({"file": path.name, "bytes": path.stat().st_size, "date": m[1],
                        "at": f"{m[1]}T{m[2][:2]}:{m[2][2:]}"})
    return sorted(out, key=lambda f: f["file"], reverse=True)


def keep_set(files: list[dict], now: datetime) -> set[str]:
    """Qué copias conservar: todas las de 48 h y la más reciente de cada uno de los últimos 7 días, 4 semanas y 12 meses."""
    today = now.date()
    newest: dict[tuple, str] = {}
    for f in sorted(files, key=lambda f: f["at"]):            # la última que se ve de cada periodo gana
        d = date.fromisoformat(f["date"])
        newest[("d", d)] = f["file"]
        newest[("w", d.isocalendar()[:2])] = f["file"]
        newest[("m", (d.year, d.month))] = f["file"]
    recent = (now - timedelta(hours=KEEP_ALL_H)).strftime("%Y-%m-%dT%H:%M")
    keep = {f["file"] for f in files if f["at"] >= recent}
    for i in range(KEEP_DAILY):
        keep.add(newest.get(("d", today - timedelta(days=i))))
    for i in range(KEEP_WEEKLY):
        keep.add(newest.get(("w", (today - timedelta(weeks=i)).isocalendar()[:2])))
    y, m = today.year, today.month
    for _ in range(KEEP_MONTHLY):
        keep.add(newest.get(("m", (y, m))))
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    if files:
        keep.add(max(files, key=lambda f: f["at"])["file"])  # la última, siempre
    keep.discard(None)
    return keep


def prune(now: datetime | None = None) -> list[str]:
    files = list_files()
    keep = keep_set(files, now or now_local())
    removed = []
    for f in files:
        if f["file"] not in keep:
            (config.BACKUPS_DIR / f["file"]).unlink(missing_ok=True)
            removed.append(f["file"])
    return removed


def caption(record: dict) -> str:
    c = record["counts"]
    parts = [f"{c[k]} {label}" for k, label in (("movimientos", "movimientos"), ("todos_total", "ToDos"),
                                                ("avisos", "avisos")) if c.get(k) is not None]
    when = datetime.fromisoformat(record["at"])
    kb = max(1, round(record["bytes"] / 1024))
    why = " · antes de desplegar" if record.get("reason") == "pre-deploy" else ""
    return f"🗄️ Copia del {when:%d/%m/%Y %H:%M}{why} · {kb} KB\n" + " · ".join(parts)
