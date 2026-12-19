#!/usr/bin/env bash
# Arranca un servicio en local cargando el .env raíz y el suyo, como hace systemd en la Pi.
#   ./scripts/dev.sh tasks
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SVC="${1:?Uso: dev.sh <servicio>}"
DIR="$ROOT/services/$SVC"
set -a; source "$ROOT/.env"; source "$DIR/.env"; set +a
cd "$DIR"
exec .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "$PORT" --reload
