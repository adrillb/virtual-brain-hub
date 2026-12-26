#!/usr/bin/env bash
# Arranca un servicio en local cargando el .env raíz y el suyo, como hace systemd en la Pi.
#   ./scripts/dev.sh tasks
#   ./scripts/dev.sh bot
#   ./scripts/dev.sh demo   # la demostración, con datos inventados
#   ./scripts/dev.sh web    # web-svc en el puerto 8080; la SPA con: cd web/spa && npm run dev
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SVC="${1:?Uso: dev.sh <servicio|bot|web|demo>}"
if [[ "$SVC" == "demo" ]]; then  # sin ningún .env: no conoce claves
  cd "$ROOT/services/demo" && exec .venv/bin/python -m app.main
fi
case "$SVC" in
  bot) DIR="$ROOT/bot" ;;
  web) DIR="$ROOT/web/gateway" ;;
  *) DIR="$ROOT/services/$SVC" ;;
esac
set -a; source "$ROOT/.env"; source "$DIR/.env"; set +a
cd "$DIR"
if [[ "$SVC" == "bot" ]]; then
  exec .venv/bin/python -m app.main
fi
if [[ "$SVC" == "web" ]]; then PORT=8080; fi  # el 80 necesita permisos; Vite reenvía aquí
exec .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "$PORT" --reload
