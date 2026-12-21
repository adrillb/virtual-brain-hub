"""Configuración de finances-svc (variables de entorno: .env raíz + services/finances/.env)."""

import os
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parent.parent

TIMEZONE = os.environ.get("TIMEZONE", "Europe/Madrid")
DB_FILE = Path(os.environ.get("FINANCES_DB_FILE", SERVICE_DIR / "finances.db"))
# Finanzas personales: solo estos usuarios (IDs de Telegram) ven y apuntan movimientos.
USER_IDS = {u.strip() for u in os.environ.get("FINANCES_USER_IDS", "").split(",") if u.strip()}

# Avisos por Telegram (alertas de presupuesto y recordatorio de apuntar): el bot expone POST /notify.
# Vacío = sin avisos (desarrollo y tests).
BOT_URL = os.environ.get("BOT_URL", "").rstrip("/")
INTERNAL_TOKEN = os.environ.get("INTERNAL_TOKEN", "")
