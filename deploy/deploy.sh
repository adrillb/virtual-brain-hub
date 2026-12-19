#!/usr/bin/env bash
# Despliegue en la Raspberry: git pull, venvs de lo que cambió y reinicio de lo afectado.
#   ./deploy/deploy.sh          # despliega los cambios desde el último pull
#   ./deploy/deploy.sh --all    # reinstala y reinicia todos los componentes
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

ALL=false
[[ "${1:-}" == "--all" ]] && ALL=true

[[ -f .env ]] || { echo "Falta $ROOT/.env (copia .env.example)"; exit 1; }

OLD="$(git rev-parse HEAD)"
git pull --ff-only
NEW="$(git rev-parse HEAD)"
CHANGED="$(git diff --name-only "$OLD" "$NEW")"

changed_under() {  # ¿hay cambios bajo alguna de las rutas dadas?
  local p
  for p in "$@"; do
    grep -q "^$p" <<<"$CHANGED" && return 0
  done
  return 1
}

# 1. Units systemd
if $ALL || changed_under deploy/systemd/; then
  echo "==> Instalando units systemd"
  for unit in deploy/systemd/*.service; do
    sed -e "s|__USER__|$(id -un)|g" -e "s|__ROOT__|$ROOT|g" "$unit" \
      | sudo tee "/etc/systemd/system/$(basename "$unit")" >/dev/null
  done
  sudo systemctl daemon-reload
fi

# 2. Componentes
while read -r -u 3 dir unit; do
  [[ -f "$dir/.env" ]] || { echo "!! Falta $dir/.env, se omite $dir"; continue; }

  if $ALL || [[ ! -d "$dir/.venv" ]] || changed_under "$dir/requirements.txt" libs/; then
    echo "==> Dependencias de $dir"
    [[ -d "$dir/.venv" ]] || python3 -m venv "$dir/.venv"
    (cd "$dir" && .venv/bin/pip install --quiet --upgrade pip && .venv/bin/pip install --quiet -r requirements.txt)
  fi

  if $ALL || changed_under "$dir/" libs/ deploy/systemd/ || ! systemctl is-active --quiet "$unit"; then
    echo "==> Reiniciando $unit"
    sudo systemctl enable --quiet "$unit"
    sudo systemctl restart "$unit"
  fi
done 3< <(grep -vE '^\s*(#|$)' deploy/components)

echo "==> Desplegado ${NEW:0:7}"
