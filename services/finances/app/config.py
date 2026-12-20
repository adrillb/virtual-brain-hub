"""Configuración de finances-svc (variables de entorno: .env raíz + services/finances/.env)."""

import os
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parent.parent

TIMEZONE = os.environ.get("TIMEZONE", "Europe/Madrid")
DB_FILE = Path(os.environ.get("FINANCES_DB_FILE", SERVICE_DIR / "finances.db"))
# Finanzas personales: solo estos usuarios (IDs de Telegram) ven y apuntan movimientos.
USER_IDS = {u.strip() for u in os.environ.get("FINANCES_USER_IDS", "").split(",") if u.strip()}
