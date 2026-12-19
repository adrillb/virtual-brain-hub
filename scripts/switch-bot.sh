#!/usr/bin/env bash
# Cambia el token de Telegram que usa el bot nuevo en la Pi (fase 2 del ROADMAP).
#
#   ./scripts/switch-bot.sh usuario@host prod     # el bot nuevo pasa a ser el de producción
#   ./scripts/switch-bot.sh usuario@host test     # vuelta atrás: el bot nuevo vuelve al token de pruebas
#   ./scripts/switch-bot.sh usuario@host status   # muestra qué bot de Telegram está usando
#
# El token de producción se lee de TELEGRAM_TOKEN en el .env raíz. El de pruebas se guarda en
# bot/.env como BOT_TELEGRAM_TOKEN_TEST la primera vez que se pasa a producción.
# Ningún token se imprime: solo el nombre del bot que devuelve Telegram.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HOST="${1:?Uso: switch-bot.sh usuario@host prod|test|status}"
MODE="${2:?Uso: switch-bot.sh usuario@host prod|test|status}"
REMOTE_DIR="${REMOTE_DIR:-Projects/virtual-brain-hub}"
ENV_FILE="$ROOT/bot/.env"
OLD_BOT_PATTERN="${OLD_BOT_PATTERN:-virtual-brain/main.py|python3? main.py}"

get() { grep -E "^$1=" "$2" 2>/dev/null | tail -1 | cut -d= -f2- || true; }
set_key() {  # set_key CLAVE valor fichero: sustituye la línea o la añade
  local tmp; tmp="$(mktemp)"
  grep -v -E "^$1=" "$3" > "$tmp" || true
  printf '%s=%s\n' "$1" "$2" >> "$tmp"
  cat "$tmp" > "$3"; rm -f "$tmp"
}

remote_status() {
  # Pregunta a Telegram el nombre del bot configurado en la Pi, sin sacar el token del servidor.
  ssh "$HOST" "cd ~/$REMOTE_DIR && t=\$(grep -E '^BOT_TELEGRAM_TOKEN=' bot/.env | tail -1 | cut -d= -f2-) \
    && curl -s -m 10 https://api.telegram.org/bot\$t/getMe | python3 -c 'import json,sys; r=json.load(sys.stdin); print(\"Bot en uso: @\" + r[\"result\"][\"username\"] if r.get(\"ok\") else \"Telegram rechaza el token\")'; \
    systemctl is-active vbh-bot | sed 's/^/vbh-bot: /'"
}

case "$MODE" in
  status) remote_status; exit 0 ;;
  prod|test) ;;
  *) echo "Modo desconocido: $MODE (prod|test|status)"; exit 1 ;;
esac

PROD="$(get TELEGRAM_TOKEN "$ROOT/.env")"
CURRENT="$(get BOT_TELEGRAM_TOKEN "$ENV_FILE")"
TEST="$(get BOT_TELEGRAM_TOKEN_TEST "$ENV_FILE")"
[[ -n "$PROD" ]] || { echo "Falta TELEGRAM_TOKEN (producción) en el .env raíz."; exit 1; }

if [[ "$MODE" == "prod" ]]; then
  # Dos procesos no pueden leer mensajes del mismo bot: el viejo tiene que estar parado.
  if ssh "$HOST" "ps -eo pid,args | grep -E '$OLD_BOT_PATTERN' | grep -v -E 'grep|virtual-brain-hub'"; then
    echo "El virtual-brain viejo sigue corriendo en la Pi (arriba). Páralo antes de cambiar el token."
    exit 1
  fi
  if [[ -z "$TEST" && "$CURRENT" != "$PROD" ]]; then
    set_key BOT_TELEGRAM_TOKEN_TEST "$CURRENT" "$ENV_FILE"
  fi
  set_key BOT_TELEGRAM_TOKEN "$PROD" "$ENV_FILE"
else
  [[ -n "$TEST" ]] || { echo "No hay BOT_TELEGRAM_TOKEN_TEST guardado en bot/.env."; exit 1; }
  set_key BOT_TELEGRAM_TOKEN "$TEST" "$ENV_FILE"
fi
chmod 600 "$ENV_FILE"

"$ROOT/scripts/push-config.sh" "$HOST" >/dev/null
echo "==> Configuración copiada. Reiniciando el bot (pedirá la contraseña de sudo)…"
ssh -t "$HOST" "sudo systemctl restart vbh-bot vbh-svc@tasks"
sleep 5
remote_status
ssh "$HOST" "journalctl -u vbh-bot --since '-1 min' --no-pager | grep -E 'Conflict|Traceback| ERROR | CRITICAL ' || echo 'Sin errores en el último minuto.'"

if [[ "$MODE" == "test" ]]; then
  echo "El bot nuevo vuelve al token de pruebas. Para recuperar el viejo, arráncalo a mano en la Pi:"
  echo "  cd ~/Desktop/virtual-brain && .venv/bin/python main.py"
fi
