"""Configuración de archive-svc (variables de entorno: .env raíz + services/archive/.env)."""

import os
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parent.parent

TIMEZONE = os.environ.get("TIMEZONE", "Europe/Madrid")
DB_FILE = Path(os.environ.get("ARCHIVE_DB_FILE", SERVICE_DIR / "archive.db"))
# Es personal: solo estos usuarios (IDs de Telegram) lo ven y lo editan.
USER_IDS = {u.strip() for u in os.environ.get("ARCHIVE_USER_IDS", "").split(",") if u.strip()}
