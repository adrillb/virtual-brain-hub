#!/usr/bin/env bash
# Despliegue en la Raspberry: git pull, venvs de lo que cambió y reinicio de lo afectado.
#   ./deploy/deploy.sh          # despliega los cambios desde el último pull
#   ./deploy/deploy.sh --all    # reinicia todos los componentes (p. ej. tras cambiar un .env)
#   ./deploy/deploy.sh --deps   # además, reinstala las dependencias de todos
# Las dependencias solo se descargan si han cambiado: con mala conexión, un despliegue normal no toca internet
# más que para el git pull.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

ALL=false
DEPS=false
case "${1:-}" in
  "") ;;
  --all) ALL=true ;;
  --deps) ALL=true; DEPS=true ;;
  *) echo "Opción desconocida: $1 (--all o --deps)"; exit 1 ;;
esac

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

# Huella de lo que define las dependencias de un componente. Se guarda en su venv solo cuando la instalación
# termina bien, así que una instalación cortada a medias se repite en el siguiente despliegue.
deps_hash() { cat "$1/requirements.txt" libs/*/pyproject.toml | sha256sum | cut -d' ' -f1; }

deps_ready() {  # ¿tiene ya el venv de $1 todo lo que pide?
  local stamp="$1/.venv/.deps-hash" want
  want="$(deps_hash "$1")"
  if [[ -f "$stamp" ]]; then
    [[ "$(cat "$stamp")" == "$want" ]]
    return
  fi
  # Venv anterior a la huella: se comprueba sin internet (--no-index falla si falta algo).
  "$1/.venv/bin/python" -c "import svc_common, fastapi" 2>/dev/null \
    && grep -v '^-e' "$1/requirements.txt" | "$1/.venv/bin/pip" install --quiet --no-index -r /dev/stdin >/dev/null 2>&1 \
    && echo "$want" > "$stamp"
}

# 0. Copia de seguridad antes de tocar nada (por si una migración de base de datos sale mal).
#    Va también al canal de Telegram, como la diaria (y sustituye a la de hoy). Si falla se avisa y se sigue: el despliegue puede ser el arreglo.
if [[ -x services/backups/.venv/bin/python && -f services/backups/.env ]]; then
  echo "==> Copia de seguridad antes de desplegar"
  ( set -a; . ./.env; . services/backups/.env; set +a
    cd services/backups && .venv/bin/python -m app.cli pre-deploy ) || echo "!! La copia previa ha fallado; se sigue con el despliegue"
fi

# 1. Units systemd: se instalan si la versión instalada difiere (cambio en el repo o repo movido).
UNITS_CHANGED=false
for unit in deploy/systemd/*.service deploy/systemd/*.path deploy/systemd/*.socket; do
  target="/etc/systemd/system/$(basename "$unit")"
  rendered="$(sed -e "s|__USER__|$(id -un)|g" -e "s|__ROOT__|$ROOT|g" -e "s|__HOME__|$HOME|g" "$unit")"
  if [[ "$rendered" != "$(cat "$target" 2>/dev/null)" ]]; then
    echo "==> Instalando $(basename "$unit")"
    printf '%s\n' "$rendered" | sudo tee "$target" >/dev/null
    UNITS_CHANGED=true
  fi
done
$UNITS_CHANGED && sudo systemctl daemon-reload

# Script de la imagen de la SD: se ejecuta como root, así que se instala como fichero de root.
if ! cmp -s deploy/sbin/vbh-sdimage /usr/local/sbin/vbh-sdimage; then
  echo "==> Instalando vbh-sdimage"
  sudo install -o root -g root -m 755 deploy/sbin/vbh-sdimage /usr/local/sbin/vbh-sdimage
fi
mkdir -p -m 700 "$HOME/vbh-sdimage"
systemctl is-active --quiet vbh-sdimage.path || sudo systemctl enable --quiet --now vbh-sdimage.path

# 2. Componentes
while read -r -u 3 dir unit; do
  # La demostración no lleva .env: no conoce ninguna clave.
  [[ -f "$dir/.env" || "$unit" == *.socket ]] || { echo "!! Falta $dir/.env, se omite $dir"; continue; }

  # Un venv guarda rutas absolutas: si el repo se ha movido, hay que recrearlo.
  REBUILT=false
  if [[ -d "$dir/.venv" ]] && ! head -1 "$dir/.venv/bin/pip" 2>/dev/null | grep -q "^#!$ROOT/$dir/.venv/bin/python"; then
    echo "==> El venv de $dir apunta a otra ruta, se recrea"
    rm -rf "$dir/.venv"
  fi

  if $DEPS || [[ ! -d "$dir/.venv" ]] || ! deps_ready "$dir"; then
    echo "==> Dependencias de $dir (se descargan de internet)"
    REBUILT=true
    rm -f "$dir/.venv/.deps-hash"
    [[ -d "$dir/.venv" ]] || python3 -m venv "$dir/.venv"
    (cd "$dir" && .venv/bin/pip install --quiet --upgrade pip && .venv/bin/pip install --quiet -r requirements.txt)
    deps_hash "$dir" > "$dir/.venv/.deps-hash"
  fi

  # Se enciende sola al usarla. Si está abierta, se cierra: carga el código de todos los servicios y sería el antiguo.
  if [[ "$unit" == *.socket ]] && systemctl is-active --quiet "${unit%.socket}.service"; then
    sudo systemctl stop "${unit%.socket}.service"
  fi

  if $ALL || $REBUILT || $UNITS_CHANGED || changed_under "$dir/" libs/ || ! systemctl is-active --quiet "$unit"; then
    echo "==> Reiniciando $unit"
    sudo systemctl enable --quiet "$unit"
    sudo systemctl restart "$unit"
  fi
done 3< <(grep -vE '^\s*(#|$)' deploy/components)

echo "==> Desplegado ${NEW:0:7}"
