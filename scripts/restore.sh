#!/usr/bin/env bash
# Restaurar una copia de seguridad desde este PC (la clave privada no sale de aquí).
#
#   ./scripts/restore.sh copia.tar.gz.age --to-dir /tmp/copia            # solo descifrar y mirar
#   ./scripts/restore.sh copia.tar.gz.age usuario@pi                     # restaurar todo en la Pi
#   ./scripts/restore.sh copia.tar.gz.age usuario@pi --only finances     # solo una parte
#
# Partes: finances, todos, archive, bot, settings, secrets. Ver services/backups/app/restore.py.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIR="$ROOT/services/backups"
if [[ ! -x "$DIR/.venv/bin/python" ]]; then
  echo "==> Preparando el entorno de backups (una vez)"
  python3 -m venv "$DIR/.venv"
  "$DIR/.venv/bin/pip" install --quiet -r "$DIR/requirements.txt"
fi
PYTHONPATH="$DIR" exec "$DIR/.venv/bin/python" -m app.restore "$@"
