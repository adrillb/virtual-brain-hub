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

# Orden seguro por si la red se corta a medias: primero los ficheros nuevos (llevan hash en el nombre, no pisan
# a los que están en uso), luego index.html, que activa la versión, y solo al final se borran los antiguos.
DEST="$HOST:$REMOTE_DIR/web/spa/dist/"
sync() { rsync -az --timeout=40 -e "ssh -o ConnectTimeout=15 -o ServerAliveInterval=10 -o ServerAliveCountMax=4" "$@" "$DEST"; }
copy() { sync --partial --exclude index.html dist/ && sync dist/index.html && sync --delete dist/; }
for try in 1 2 3 4 5; do
  if copy; then
    echo "==> Web copiada a $HOST:~/$REMOTE_DIR/web/spa/dist"
    exit 0
  fi
  echo "!! Copia cortada (intento $try de 5)"
  sleep 5
done
echo "!! No se pudo copiar la web: revisa la conexión de la Pi y repite el comando"
exit 1
