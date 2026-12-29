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
# tasks-svc: crear en MeisterTask la tarea de un ToDo y tenerla al día. Vacío = sin esa opción.
TASKS_URL = os.environ.get("TASKS_URL", "http://127.0.0.1:8101").rstrip("/")
INTERNAL_TOKEN = os.environ.get("INTERNAL_TOKEN", "")

# Repaso mensual de Objetivos y ToDos a largo plazo por Telegram: día del mes y hora local.
# REVIEW_TIME vacío = sin repaso.
REVIEW_DAY = int(os.environ.get("TODOS_REVIEW_DAY", "1"))
REVIEW_TIME = os.environ.get("TODOS_REVIEW_TIME", "09:00").strip()

# Avisos urgentes: se repiten cada NAG_MINUTES hasta que se confirman en Telegram, como mucho NAG_MAX_HOURS
# (por si el botón no llega a pulsarse nunca, que no siga toda la noche).
NAG_MINUTES = int(os.environ.get("TODOS_NAG_MINUTES", "10"))
NAG_MAX_HOURS = float(os.environ.get("TODOS_NAG_MAX_HOURS", "12"))
