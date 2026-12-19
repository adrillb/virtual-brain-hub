#!/usr/bin/env bash
# Compila la web (React) en este PC y la copia a la Pi. web-svc sirve los ficheros nuevos al momento,
# sin reiniciar. En la Pi no hace falta Node.
#
#   ./scripts/deploy-web.sh usuario@host
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HOST="${1:?Uso: deploy-web.sh usuario@host}"
REMOTE_DIR="${REMOTE_DIR:-Projects/virtual-brain-hub}"

cd "$ROOT/web/spa"
[[ -d node_modules ]] || npm ci
npm run build
# --delete quita los ficheros de builds anteriores (los assets llevan hash en el nombre).
rsync -a --delete dist/ "$HOST:$REMOTE_DIR/web/spa/dist/"
echo "==> Web copiada a $HOST:~/$REMOTE_DIR/web/spa/dist"
