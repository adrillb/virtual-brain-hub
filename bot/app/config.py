"""Configuración del bot (variables de entorno: .env raíz + bot/.env)."""

import os
from pathlib import Path

BOT_DIR = Path(__file__).resolve().parent.parent

# Variable propia, distinta de TELEGRAM_TOKEN, para que el bot nuevo nunca use por
# accidente el token del bot de producción (dos procesos con el mismo token se pisan).
TELEGRAM_TOKEN = os.environ.get("BOT_TELEGRAM_TOKEN", "")

OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
TRANSCRIPTION_MODEL = os.environ.get("TRANSCRIPTION_MODEL", "whisper-1")

TIMEZONE = os.environ.get("TIMEZONE", "Europe/Madrid")
PORT = int(os.environ.get("PORT", "8100"))
INTERNAL_TOKEN = os.environ.get("INTERNAL_TOKEN", "")

# Servicios de dominio: "nombre=url,nombre=url"
SERVICES = {
    name.strip(): url.strip().rstrip("/")
    for name, _, url in (item.partition("=") for item in os.environ.get("SERVICES", "").split(","))
    if name.strip() and url.strip()
}
SERVICE_TIMEOUT_S = float(os.environ.get("SERVICE_TIMEOUT_S", "30"))

MAX_TOOL_ROUNDS = int(os.environ.get("MAX_TOOL_ROUNDS", "10"))
MAX_TOOL_RESULT_CHARS = int(os.environ.get("MAX_TOOL_RESULT_CHARS", "20000"))

USERS_FILE = Path(os.environ.get("BOT_USERS_FILE", BOT_DIR / "users.json"))
DB_FILE = Path(os.environ.get("BOT_DB_FILE", BOT_DIR / "bot.db"))
