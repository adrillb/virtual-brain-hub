"""Restaurar una copia DESDE EL PC (la clave privada nunca va a la Pi). Lo lanza scripts/restore.sh.

    restore.sh copia.tar.gz.age --to-dir carpeta               # solo descifrar y ver qué hay (no toca la Pi)
    restore.sh copia.tar.gz.age usuario@pi [--only finances]   # restaurar en la Pi (todo, o una parte)

Partes: finances, todos, archive, bot (sus BD), settings (ajustes JSON), secrets (.env, users.json, prompt_rules).
En la Pi: para los servicios afectados, aparta lo que había en ~/vbh-restore-<fecha>/antes (no borra
nada), pone lo de la copia y vuelve a arrancarlos. La clave se pide sin mostrarla (o --key fichero).
"""

import argparse
import getpass
import hashlib
import io
import json
import shlex
import subprocess
import sys
import tarfile
from datetime import datetime
from pathlib import Path

import pyrage
from pyrage import x25519

PARTS = {
    "finances": ["db/finances.db"],
    "todos": ["db/todos.db"],
    "archive": ["db/archive.db"],
    "bot": ["db/bot.db"],
    "settings": ["settings/"],
    "secrets": ["secrets/"],
}
DB_TARGETS = {"db/finances.db": "services/finances/finances.db", "db/todos.db": "services/todos/todos.db",
              "db/archive.db": "services/archive/archive.db", "db/bot.db": "bot/bot.db"}


def decrypt(path: Path, key: str) -> dict[str, bytes]:
    """Descifra, abre el .tar.gz y comprueba cada fichero contra el sha256 del manifiesto."""
    identity = x25519.Identity.from_str(key.strip())
    raw = pyrage.decrypt(path.read_bytes(), [identity])
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
        files = {m.name: tar.extractfile(m).read() for m in tar.getmembers() if m.isfile()}
    manifest = json.loads(files["manifest.json"])
    for name, meta in manifest["files"].items():
        if hashlib.sha256(files[name]).hexdigest() != meta["sha256"]:
            raise SystemExit(f"La copia está dañada: {name} no cuadra con el manifiesto")
    return files


def target_of(name: str) -> str | None:
    """Ruta en el repo de la Pi donde va cada fichero de la copia (None = no se restaura, p. ej. logs)."""
    if name in DB_TARGETS:
        return DB_TARGETS[name]
    for prefix in ("settings/", "secrets/"):
        if name.startswith(prefix):
            rel = name[len(prefix):]
            if rel.startswith("/") or ".." in Path(rel).parts:
                raise SystemExit(f"Ruta sospechosa en la copia: {name}")
            return rel
    return None


def unit_of(rel: str) -> list[str]:
    """Servicios que hay que parar para tocar ese fichero."""
    parts = Path(rel).parts
    if parts[0] == "services" and len(parts) > 2:
        return [f"vbh-svc@{parts[1]}"]
    if parts[0] == "bot":
        return ["vbh-bot"]
    if parts[:2] == ("web", "gateway"):
        return ["vbh-web"]
    return ["vbh-bot", "vbh-web", "vbh-svc@tasks", "vbh-svc@finances", "vbh-svc@todos", "vbh-svc@archive",
            "vbh-svc@backups"]  # .env raíz


def select(files: dict[str, bytes], only: list[str] | None) -> dict[str, bytes]:
    prefixes = [p for part in (only or PARTS) for p in PARTS[part]]
    return {name: data for name, data in files.items()
            if target_of(name) and any(name == p or (p.endswith("/") and name.startswith(p)) for p in prefixes)}


def remote_script(stamp: str, targets: list[str], units: list[str]) -> str:
    """Script que corre en la Pi (en la raíz del repo), con lo nuevo ya subido a ~/vbh-restore-<stamp>/nuevo.
    SYSTEMCTL se puede cambiar en los tests."""
    q = " ".join(shlex.quote(t) for t in targets)
    u = " ".join(shlex.quote(x) for x in units)
    return f"""set -euo pipefail
STAGE="$HOME/vbh-restore-{stamp}"
SYSTEMCTL="${{SYSTEMCTL:-sudo systemctl}}"
echo "==> Parando: {' '.join(units)}"
$SYSTEMCTL stop {u}
for t in {q}; do
  for f in "$t" "$t-wal" "$t-shm"; do
    if [[ -e "$f" ]]; then mkdir -p "$STAGE/antes/$(dirname "$f")"; mv "$f" "$STAGE/antes/$f"; fi
  done
  mkdir -p "$(dirname "$t")"
  cp "$STAGE/nuevo/$t" "$t"
  chmod 600 "$t"
  echo "    restaurado $t"
done
echo "==> Arrancando de nuevo"
$SYSTEMCTL start {u}
echo "==> Hecho. Lo que había antes está en $STAGE/antes"
"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Restaurar una copia de virtual-brain-hub")
    ap.add_argument("backup", type=Path, help="fichero .tar.gz.age")
    ap.add_argument("host", nargs="?", help="usuario@pi (si no, usa --to-dir)")
    ap.add_argument("--only", action="append", choices=sorted(PARTS), help="restaurar solo esta parte (repetible)")
    ap.add_argument("--to-dir", type=Path, help="solo descifrar a esta carpeta, sin tocar la Pi")
    ap.add_argument("--key", type=Path, help="fichero con la clave privada (AGE-SECRET-KEY-…)")
    ap.add_argument("--remote-dir", default="Projects/virtual-brain-hub", help="repo en la Pi, relativo al home")
    ap.add_argument("--yes", action="store_true", help="no pedir confirmación")
    a = ap.parse_args(argv)
    if not a.host and not a.to_dir:
        ap.error("indica usuario@pi o --to-dir")

    key = a.key.read_text() if a.key else getpass.getpass("Clave privada de las copias (no se muestra): ")
    files = decrypt(a.backup, key)
    manifest = json.loads(files["manifest.json"])
    print(f"Copia del {manifest['created_at']} ({manifest['reason']}, commit {manifest.get('commit') or '?'})")
    print("  " + ", ".join(f"{k}: {v}" for k, v in manifest["counts"].items() if v is not None))

    if a.to_dir:
        for name, data in files.items():
            out = a.to_dir / name
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
            out.chmod(0o600)
        print(f"Descifrada en {a.to_dir} ({len(files)} ficheros). No se ha tocado la Pi.")
        return 0

    chosen = select(files, a.only)
    if not chosen:
        print("Nada que restaurar con esas partes.")
        return 1
    targets = sorted(target_of(n) for n in chosen)
    units = sorted({u for t in targets for u in unit_of(t)})
    print("Se va a restaurar en", a.host + ":")
    for t in targets:
        print("   ", t)
    print("Servicios que se paran un momento:", ", ".join(units))
    if not a.yes and input("¿Seguir? Lo que hay ahora se aparta, no se borra. [escribe si] ").strip().lower() != "si":
        print("Cancelado.")
        return 1

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for name, data in chosen.items():
            info = tarfile.TarInfo(f"nuevo/{target_of(name)}")
            info.size, info.mode = len(data), 0o600
            tar.addfile(info, io.BytesIO(data))
    stage = f"vbh-restore-{stamp}"
    # 1) subir lo nuevo a ~/vbh-restore-<stamp>/nuevo (sin tocar nada aún)
    subprocess.run(["ssh", a.host, f"umask 077 && mkdir -p ~/{stage} && tar -x -C ~/{stage}"],
                   input=buf.getvalue(), check=True)
    # 2) parar, apartar, poner y arrancar (con -t para que sudo pueda pedir la contraseña)
    script = remote_script(stamp, targets, units)
    subprocess.run(["ssh", "-t", a.host, f"cd ~/{a.remote_dir} && bash -c {shlex.quote(script)}"], check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
