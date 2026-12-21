"""Configuración de todos-svc (variables de entorno: .env raíz + services/todos/.env)."""

import os
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parent.parent

TIMEZONE = os.environ.get("TIMEZONE", "Europe/Madrid")
DB_FILE = Path(os.environ.get("TODOS_DB_FILE", SERVICE_DIR / "todos.db"))
# ToDos personales: solo estos usuarios (IDs de Telegram) los ven y los editan.
USER_IDS = {u.strip() for u in os.environ.get("TODOS_USER_IDS", "").split(",") if u.strip()}

# Aviso por Telegram al apuntar un ToDo para hoy desde la web: el bot expone POST /notify.
# Vacío = sin avisos (desarrollo y tests).
BOT_URL = os.environ.get("BOT_URL", "").rstrip("/")
INTERNAL_TOKEN = os.environ.get("INTERNAL_TOKEN", "")

# Repaso mensual de Objetivos y ToDos a largo plazo por Telegram: día del mes y hora local.
# REVIEW_TIME vacío = sin repaso.
REVIEW_DAY = int(os.environ.get("TODOS_REVIEW_DAY", "1"))
REVIEW_TIME = os.environ.get("TODOS_REVIEW_TIME", "09:00").strip()
