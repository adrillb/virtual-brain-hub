"""Configuración de backups-svc (variables de entorno: .env raíz + services/backups/.env)."""

import os
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parent.parent
# Raíz del repo: de aquí salen las BD, los ajustes y los secretos que entran en la copia.
ROOT = Path(os.environ.get("VBH_ROOT", SERVICE_DIR.parent.parent))

TIMEZONE = os.environ.get("TIMEZONE", "Europe/Madrid")
PUBLIC_KEY = os.environ.get("BACKUP_PUBLIC_KEY", "").strip()
BACKUPS_DIR = Path(os.environ.get("BACKUPS_DIR", Path.home() / "vbh-backups"))
# Imagen completa de la SD (sdimage.py). La unidad de systemd usa esta misma carpeta.
SDIMAGE_DIR = Path(os.environ.get("VBH_SDIMAGE_DIR", Path.home() / "vbh-sdimage"))
SDIMAGE_STATUS = Path(os.environ.get("VBH_SDIMAGE_STATUS", "/var/lib/vbh-sdimage/status.json"))
BOT_URL = os.environ.get("BOT_URL", "").rstrip("/")
INTERNAL_TOKEN = os.environ.get("INTERNAL_TOKEN", "")
DEFAULT_TIME = os.environ.get("BACKUP_TIME", "03:30").strip() or "03:30"
# Días de logs de systemd que entran en la copia. "" en tests: sin journalctl.
LOG_DAYS = os.environ.get("BACKUP_LOG_DAYS", "7").strip()

# Bases de datos (SQLite): nombre en la copia -> ruta. Se copian con la copia nativa de SQLite (están en
# modo WAL: copiar el .db con cp podría dejar fuera lo último escrito).
DATABASES = {
    "finances": ROOT / "services/finances/finances.db",
    "todos": ROOT / "services/todos/todos.db",
    "archive": ROOT / "services/archive/archive.db",
    "bot": ROOT / "bot/bot.db",
}
# Ajustes guardados por la propia plataforma (fuera de git).
SETTINGS_FILES = [
    "web/gateway/appearance.json",
    "web/gateway/watchdog.json",
    "services/tasks/settings.json",
]
# Secretos y configuración local (los mismos que sube push-config.sh).
SECRET_NAMES = {".env", "users.json", "prompt_rules.txt"}
