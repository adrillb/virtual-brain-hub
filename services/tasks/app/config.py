"""Configuración de tasks-svc (variables de entorno: .env raíz + .env del servicio)."""

import os
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parent.parent

MT_TOKEN = os.environ.get("MEISTERTASK_TOKEN", "")
MT_BASE_URL = os.environ.get("MEISTERTASK_BASE_URL", "https://www.meistertask.com/api")
MT_TIMEOUT_S = float(os.environ.get("MEISTERTASK_TIMEOUT_S", "15"))

TIMEZONE = os.environ.get("TIMEZONE", "Europe/Madrid")
USERS_FILE = Path(os.environ.get("TASKS_USERS_FILE", SERVICE_DIR / "users.json"))

# Resumen diario: hora local "HH:MM". Vacío = desactivado (útil en desarrollo).
DAILY_SUMMARY_TIME = os.environ.get("DAILY_SUMMARY_TIME", "06:30")

# Ajustes del resumen editados desde la web (hora y bloques).
SETTINGS_FILE = Path(os.environ.get("TASKS_SETTINGS_FILE", SERVICE_DIR / "settings.json"))

# El bot expone POST /notify para enviar mensajes de Telegram.
BOT_URL = os.environ.get("BOT_URL", "http://127.0.0.1:8100")
INTERNAL_TOKEN = os.environ.get("INTERNAL_TOKEN", "")

# todos-svc: sus ToDos atrasados, de hoy y de mañana se añaden al resumen diario.
# Vacío = el resumen solo lleva tareas de MeisterTask.
TODOS_URL = os.environ.get("TODOS_URL", "").rstrip("/")

# finances-svc: bloque de Finanzas del resumen diario (vacío = sin ese bloque).
FINANCES_URL = os.environ.get("FINANCES_URL", "").rstrip("/")
