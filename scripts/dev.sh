#!/usr/bin/env bash
# Arranca un servicio en local cargando el .env raíz y el suyo, como hace systemd en la Pi.
#   ./scripts/dev.sh tasks
#   ./scripts/dev.sh bot
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SVC="${1:?Uso: dev.sh <servicio|bot>}"
if [[ "$SVC" == "bot" ]]; then DIR="$ROOT/bot"; else DIR="$ROOT/services/$SVC"; fi
set -a; source "$ROOT/.env"; source "$DIR/.env"; set +a
cd "$DIR"
if [[ "$SVC" == "bot" ]]; then
  exec .venv/bin/python -m app.main
fi
exec .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "$PORT" --reload
