"""Configuración de web-svc (variables de entorno: .env raíz + web/gateway/.env)."""

import os
from pathlib import Path

GATEWAY_DIR = Path(__file__).resolve().parent.parent

PORT = int(os.environ.get("PORT", "80"))
INTERNAL_TOKEN = os.environ.get("INTERNAL_TOKEN", "")

PASSWORD_HASH = os.environ.get("WEB_PASSWORD_HASH", "")
SESSION_SECRET = os.environ.get("WEB_SESSION_SECRET", "")
SESSION_DAYS = int(os.environ.get("WEB_SESSION_DAYS", "30"))
USER_ID = os.environ.get("WEB_USER_ID", "")

SERVICES = {
    name.strip(): url.strip().rstrip("/")
    for name, _, url in (item.partition("=") for item in os.environ.get("SERVICES", "").split(","))
    if name.strip() and url.strip()
}
SERVICE_TIMEOUT_S = float(os.environ.get("SERVICE_TIMEOUT_S", "30"))

# La SPA compilada (scripts/deploy-web.sh la copia aquí).
SPA_DIR = Path(os.environ.get("WEB_SPA_DIR", GATEWAY_DIR.parent / "spa" / "dist"))

# Apariencia de la web y la app de gastos (colores elegidos en Ajustes). La escribe la propia web.
APPEARANCE_FILE = Path(os.environ.get("WEB_APPEARANCE_FILE", GATEWAY_DIR / "appearance.json"))

# Vigilancia de la Pi (Ajustes > Sistema): ajustes y estado mínimo. Vacío WEB_WATCHDOG=0 la apaga.
WATCHDOG_FILE = Path(os.environ.get("WEB_WATCHDOG_FILE", GATEWAY_DIR / "watchdog.json"))
WATCHDOG = os.environ.get("WEB_WATCHDOG", "1") != "0"
# Gráfica de la conexión (Sistema): fichero con las medidas y a quién se pregunta en internet.
# Vacío WEB_NETWORK_HOST la apaga.
NETWORK_DB = Path(os.environ.get("WEB_NETWORK_DB", GATEWAY_DIR / "network.db"))
NETWORK_HOST = os.environ.get("WEB_NETWORK_HOST", "1.1.1.1")
# Reinicios de la Pi (Sistema): último arranque e historial.
BOOTS_FILE = Path(os.environ.get("WEB_BOOTS_FILE", GATEWAY_DIR / "boots.json"))
TIMEZONE = os.environ.get("TIMEZONE", "Europe/Madrid")

# Demostración con datos inventados (services/demo): dónde está, cuánto dura la sesión y cuánto se espera a que arranque.
DEMO_URL = os.environ.get("WEB_DEMO_URL", "http://127.0.0.1:8105").rstrip("/")
DEMO_HOURS = int(os.environ.get("WEB_DEMO_HOURS", "12"))
DEMO_START_S = float(os.environ.get("WEB_DEMO_START_S", "60"))

# Intentos de login fallidos permitidos por IP antes de bloquearla un rato.
LOGIN_MAX_FAILURES = int(os.environ.get("WEB_LOGIN_MAX_FAILURES", "5"))
LOGIN_LOCK_S = int(os.environ.get("WEB_LOGIN_LOCK_S", "900"))

# La web es de solo lectura salvo estos POST: el resumen diario, lo que edita la app de gastos
# (movimientos, presupuestos, fijos, objetivos, deudas y bucket list), los ToDos y Objetivos, el Archivo y Ajustes.
ALLOWED_POSTS = {
    ("tasks", "daily-summary/send"),
    ("tasks", "settings"),
    ("todos", "settings"),
    ("finances", "settings"),
    ("backups", "settings"),
    ("backups", "run"),
    ("backups", "sd-image"),
    ("todos", "tags"),
    ("todos", "tags/delete"),
    ("finances", "transactions"),
    ("finances", "transactions/delete"),
    ("finances", "import/monefy"),
    ("finances", "plan"),
    ("finances", "debts"),
    ("finances", "debts/delete"),
    ("finances", "debts/payments"),
    ("finances", "debts/payments/delete"),
    ("finances", "goals"),
    ("finances", "goals/delete"),
    ("finances", "payslips"),
    ("finances", "payslips/delete"),
    ("finances", "salaries"),
    ("finances", "salaries/delete"),
    ("finances", "tax-years"),
    ("todos", "todos"),
    ("todos", "todos/done"),
    ("todos", "todos/delete"),
    ("todos", "todos/meister"),
    ("todos", "todos/meister/unlink"),
    ("todos", "goals"),
    ("todos", "goals/done"),
    ("todos", "goals/delete"),
    ("todos", "reminders"),
    ("todos", "reminders/delete"),
    ("todos", "reminders/ack"),
    ("todos", "people"),
    ("todos", "people/delete"),
    ("todos", "people/import"),
    ("archive", "entries"),
    ("archive", "entries/delete"),
    ("archive", "visits"),
    ("archive", "visits/delete"),
    ("archive", "collections"),
    ("archive", "collections/order"),
    ("archive", "collections/delete"),
}
