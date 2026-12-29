"""Prepara un entorno aislado y carga en él el código real de los servicios.

Todo cuelga de una carpeta temporal con la misma forma que el repo (así también funcionan de verdad las copias de
seguridad). El entorno se vacía antes de cargar nada: ni un .env ni una variable heredada pueden colarse, y todas
las direcciones apuntan a la propia demostración.
"""

import importlib
import importlib.util
import os
import secrets
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
USER_ID = "1"
FRIEND_ID = "2"
NAMES = {USER_ID: "Álex", FRIEND_ID: "Sam"}
TIMEZONE = "Europe/Madrid"
# Servicios que se ven en Sistema, con una memoria creíble (en realidad comparten un solo proceso).
SERVICES = {"tasks": 58.4, "finances": 52.7, "todos": 55.1, "archive": 44.6, "backups": 49.8, "bot": 71.3}
KEEP_ENV = {"PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "VIRTUAL_ENV", "LISTEN_FDS", "LISTEN_PID",
            "VBH_DEMO_PORT", "VBH_DEMO_FD", "VBH_DEMO_IDLE_S"}

root: Path | None = None


def prepare(port: int) -> Path:
    """Crea la carpeta temporal y fija el entorno. Hay que llamarla antes de cargar ningún servicio."""
    global root
    import pyrage

    root = Path(tempfile.mkdtemp(prefix="vbh-demo-"))
    for folder in ("services/finances", "services/todos", "services/archive", "services/tasks", "bot", "web/gateway", "backups", "sdimage"):
        (root / folder).mkdir(parents=True)
    base = f"http://127.0.0.1:{port}"
    for name in set(os.environ) - KEEP_ENV:
        del os.environ[name]
    os.environ.update({
        "TIMEZONE": TIMEZONE,
        "INTERNAL_TOKEN": secrets.token_hex(16),        # propio: no sirve para hablar con los servicios de verdad
        "BOT_URL": f"{base}/svc/bot",
        "TODOS_URL": f"{base}/svc/todos",
        "TASKS_URL": f"{base}/svc/tasks",
        "FINANCES_URL": f"{base}/svc/finances",
        "SERVICES": ",".join(f"{n}={base}/svc/{n}" for n in SERVICES),
        # finances, todos y archive
        "FINANCES_DB_FILE": str(root / "services/finances/finances.db"), "FINANCES_USER_IDS": USER_ID,
        "TODOS_DB_FILE": str(root / "services/todos/todos.db"), "TODOS_USER_IDS": USER_ID,
        "ARCHIVE_DB_FILE": str(root / "services/archive/archive.db"), "ARCHIVE_USER_IDS": USER_ID,
        # tasks
        "MEISTERTASK_TOKEN": "demo", "MEISTERTASK_BASE_URL": f"{base}/meister",
        "TASKS_USERS_FILE": str(root / "services/tasks/users.json"),
        "TASKS_SETTINGS_FILE": str(root / "services/tasks/settings.json"),
        # backups: la clave se crea aquí y se olvida
        "VBH_ROOT": str(root), "BACKUPS_DIR": str(root / "backups"), "BACKUP_LOG_DAYS": "",
        "BACKUP_PUBLIC_KEY": str(pyrage.x25519.Identity.generate().to_public()),
        "VBH_SDIMAGE_DIR": str(root / "sdimage"), "VBH_SDIMAGE_STATUS": str(root / "sdimage-status.json"),
        # bot
        "BOT_DB_FILE": str(root / "bot/bot.db"), "BOT_USERS_FILE": str(root / "bot/users.json"),
        # web (la contraseña la comprueba la web de verdad; aquí solo tiene que haber algo)
        "WEB_PASSWORD_HASH": "demo", "WEB_SESSION_SECRET": "demo", "WEB_USER_ID": USER_ID,
        "WEB_APPEARANCE_FILE": str(root / "web/gateway/appearance.json"),
        "WEB_WATCHDOG_FILE": str(root / "web/gateway/watchdog.json"),
        "WEB_BOOTS_FILE": str(root / "web/gateway/boots.json"),
        "WEB_NETWORK_DB": str(root / "web/gateway/network.db"), "WEB_NETWORK_HOST": "",
        "WEB_SPA_DIR": str(root / "sin-web"),
    })
    return root


def clean() -> None:
    if root:
        shutil.rmtree(root, ignore_errors=True)


def load(folder: str, module: str):
    """Carga `<folder>/app/<module>.py`. Todos los paquetes se llaman `app`: aquí cada uno lleva su propio nombre."""
    alias = "vbh_" + folder.replace("/", "_")
    if alias not in sys.modules:
        path = REPO / folder / "app"
        spec = importlib.util.spec_from_file_location(alias, path / "__init__.py", submodule_search_locations=[str(path)])
        package = importlib.util.module_from_spec(spec)
        sys.modules[alias] = package
        spec.loader.exec_module(package)
    return importlib.import_module(f"{alias}.{module}")
