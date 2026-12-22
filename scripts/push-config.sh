#!/usr/bin/env bash
# Copia por SSH la configuración que no está en git (.env, users.json, prompt_rules.txt)
# desde este PC a la Raspberry. Si el repo no existe allí, lo clona primero.
#
#   ./scripts/push-config.sh pi@192.168.1.50             # solo copia la configuración
#   ./scripts/push-config.sh pi@192.168.1.50 --deploy    # copia y ejecuta deploy.sh en la Pi
#   ./scripts/push-config.sh pi@192.168.1.50 --dry-run   # muestra qué copiaría
#
# Variables opcionales: REMOTE_DIR (por defecto ~/Projects/virtual-brain-hub en la Pi, como en el PC).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HOST="${1:?Uso: push-config.sh usuario@host [--deploy|--dry-run]}"
MODE="${2:-}"
REMOTE_DIR="${REMOTE_DIR:-Projects/virtual-brain-hub}"   # relativo al home remoto
REPO_URL="$(git -C "$ROOT" remote get-url origin)"

cd "$ROOT"

# Si la red de la Pi se corta, fallar en menos de un minuto en vez de quedarse esperando.
SSH=(ssh -o ConnectTimeout=15 -o ServerAliveInterval=10 -o ServerAliveCountMax=4)

# Ficheros de configuración local: los que git ignora con estos nombres.
mapfile -t FILES < <(
  git ls-files --others --ignored --exclude-standard \
    | grep -E '(^|/)(\.env|users\.json|prompt_rules\.txt)$' \
    | grep -v -E '(^|/)\.venv/'
)
if [[ ${#FILES[@]} -eq 0 ]]; then
  echo "No hay ficheros de configuración que copiar."; exit 1
fi

echo "==> Ficheros a copiar a $HOST:~/$REMOTE_DIR"
printf '    %s\n' "${FILES[@]}"
if [[ "$MODE" == "--dry-run" ]]; then exit 0; fi

# Clonar el repo si todavía no está en la Pi.
"${SSH[@]}" "$HOST" "test -d ~/$REMOTE_DIR/.git || { mkdir -p ~/$(dirname "$REMOTE_DIR") && git clone --quiet '$REPO_URL' ~/$REMOTE_DIR; }"

# --relative conserva las rutas (bot/.env -> ~/Projects/virtual-brain-hub/bot/.env).
# --chmod: solo el usuario puede leerlos, llevan secretos.
rsync -a --timeout=40 -e "${SSH[*]}" --relative --chmod=F600 "${FILES[@]}" "$HOST:$REMOTE_DIR/"
echo "==> Configuración copiada."

if [[ "$MODE" == "--deploy" ]]; then
  # -t para que sudo pueda pedir la contraseña en esta terminal.
  "${SSH[@]}" -t "$HOST" "cd ~/$REMOTE_DIR && ./deploy/deploy.sh --all"
else
  echo "Siguiente paso: ./scripts/push-config.sh $HOST --deploy"
fi
