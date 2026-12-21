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

if [[ -z "${VBH_OLD:-}" ]]; then
  OLD="$(git rev-parse HEAD)"
  git pull --ff-only
  # Si el pull trae una versión nueva de este script, relanzarla (con el mismo punto de partida).
  if ! git diff --quiet "$OLD" HEAD -- deploy/deploy.sh; then
    echo "==> deploy.sh ha cambiado, se relanza la versión nueva"
    VBH_OLD="$OLD" exec "$ROOT/deploy/deploy.sh" "$@"
  fi
else
  OLD="$VBH_OLD"
fi
NEW="$(git rev-parse HEAD)"
CHANGED="$(git diff --name-only "$OLD" "$NEW")"

changed_under() {  # ¿hay cambios bajo alguna de las rutas dadas?
  local p
  for p in "$@"; do
    grep -q "^$p" <<<"$CHANGED" && return 0
  done
  return 1
}

# 0. Copia de seguridad antes de tocar nada (por si una migración de base de datos sale mal).
#    Solo en la Pi, sin canal. Si falla se avisa y se sigue: el despliegue puede ser el arreglo.
if [[ -x services/backups/.venv/bin/python && -f services/backups/.env ]]; then
  echo "==> Copia de seguridad antes de desplegar"
  ( set -a; . ./.env; . services/backups/.env; set +a
    cd services/backups && .venv/bin/python -m app.cli pre-deploy ) || echo "!! La copia previa ha fallado; se sigue con el despliegue"
fi

# 1. Units systemd: se instalan si la versión instalada difiere (cambio en el repo o repo movido).
UNITS_CHANGED=false
for unit in deploy/systemd/*.service; do
  target="/etc/systemd/system/$(basename "$unit")"
  rendered="$(sed -e "s|__USER__|$(id -un)|g" -e "s|__ROOT__|$ROOT|g" "$unit")"
  if [[ "$rendered" != "$(cat "$target" 2>/dev/null)" ]]; then
    echo "==> Instalando $(basename "$unit")"
    printf '%s\n' "$rendered" | sudo tee "$target" >/dev/null
    UNITS_CHANGED=true
  fi
done
$UNITS_CHANGED && sudo systemctl daemon-reload

# 2. Componentes
while read -r -u 3 dir unit; do
  [[ -f "$dir/.env" ]] || { echo "!! Falta $dir/.env, se omite $dir"; continue; }

  # Un venv guarda rutas absolutas: si el repo se ha movido, hay que recrearlo.
  REBUILT=false
  if [[ -d "$dir/.venv" ]] && ! head -1 "$dir/.venv/bin/pip" 2>/dev/null | grep -q "^#!$ROOT/$dir/.venv/bin/python"; then
    echo "==> El venv de $dir apunta a otra ruta, se recrea"
    rm -rf "$dir/.venv"
  fi

  if $ALL || [[ ! -d "$dir/.venv" ]] || changed_under "$dir/requirements.txt" libs/; then
    echo "==> Dependencias de $dir"
    REBUILT=true
    [[ -d "$dir/.venv" ]] || python3 -m venv "$dir/.venv"
    (cd "$dir" && .venv/bin/pip install --quiet --upgrade pip && .venv/bin/pip install --quiet -r requirements.txt)
  fi

  if $ALL || $REBUILT || $UNITS_CHANGED || changed_under "$dir/" libs/ || ! systemctl is-active --quiet "$unit"; then
    echo "==> Reiniciando $unit"
    sudo systemctl enable --quiet "$unit"
    sudo systemctl restart "$unit"
  fi
done 3< <(grep -vE '^\s*(#|$)' deploy/components)

echo "==> Desplegado ${NEW:0:7}"
