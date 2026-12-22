#!/usr/bin/env bash
# Imagen completa de la SD de la Pi: la parte del PC (Windows con WSL). La imagen se pide en la web,
# en Ajustes > Copias de seguridad.
#
#   ./scripts/sd-image.sh install usuario@pi 'C:\carpeta\de\OneDrive' 'C:\carpeta\del\PC'
#                                              # una vez: tarea de Windows que la recoge sola cada 30 min
#   ./scripts/sd-image.sh fetch                # recogerla ahora, sin esperar a la tarea
#   ./scripts/sd-image.sh open [fichero]       # descifrarla para grabar una SD nueva (pide tu clave)
#   ./scripts/sd-image.sh uninstall            # quitar la tarea de Windows
#
# La última imagen queda en la carpeta de OneDrive y la anterior en la del PC. De esas carpetas solo toca los
# ficheros vbh-sd-*.img.zst.age. Cambiar de carpetas: repetir install (y mover a mano las que ya hubiera).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONF="${VBH_SD_CONF:-$HOME/.config/vbh/sd-image.conf}"
TASK="VirtualBrain imagen SD"
REMOTE_DIR="${REMOTE_DIR:-Projects/virtual-brain-hub}"
SSH=(ssh -o BatchMode=yes -o ConnectTimeout=15 -o ServerAliveInterval=10 -o ServerAliveCountMax=4)
PART=".vbh-parcial"       # descarga a medias, dentro de la carpeta del PC
PATTERN='vbh-sd-????-??-??_????.img.zst.age'

load_conf() {
  [[ -f "$CONF" ]] || { echo "Falta configurarlo: ./scripts/sd-image.sh install (ver la ayuda)"; exit 1; }
  # shellcheck disable=SC1090
  . "$CONF"
  : "${HOST:?}" "${CLOUD_DIR:?}" "${PC_DIR:?}"
}
win_env() { wslpath "$(cd /mnt/c && /mnt/c/Windows/System32/cmd.exe /c "echo %$1%" 2>/dev/null | tr -d '\r')"; }
remote() { "${SSH[@]}" "$HOST" "cd ~/$REMOTE_DIR/services/backups && .venv/bin/python -m app.sdimage $1" </dev/null; }
images() { find "$1" -maxdepth 1 -type f -name "$PATTERN" -printf '%f\n' 2>/dev/null | sort; }

fetch() {
  load_conf
  exec 9>"$(dirname "$CONF")/sd-image.lock"
  flock -n 9 || { echo "Ya se está recogiendo."; exit 0; }
  local info file sha bytes
  info="$(remote pending)" || { echo "No se pudo hablar con la Pi."; exit 1; }
  if [[ "$info" == null ]]; then echo "No hay ninguna imagen por recoger."; exit 0; fi
  read -r file sha bytes < <(python3 -c 'import json,sys; d=json.loads(sys.argv[1]); print(d["file"], d["sha256"], int(d["bytes"]))' "$info")
  # shellcheck disable=SC2053
  [[ "$file" == $PATTERN && "$file" != */* && "$sha" =~ ^[0-9a-f]{64}$ ]] || { echo "Respuesta inesperada de la Pi."; exit 1; }
  mkdir -p "$PC_DIR/$PART" "$CLOUD_DIR"

  if [[ ! -f "$CLOUD_DIR/$file" ]]; then
    find "${PC_DIR:?}/${PART:?}" -maxdepth 1 -type f -name "$PATTERN" ! -name "$file" -delete   # restos de otra a medias
    echo "Recogiendo $file ($((bytes / 1024 / 1024)) MB)"
    # Con mala wifi se corta: sigue por donde iba, aquí o en la siguiente pasada de la tarea.
    local try ok=false
    for try in 1 2 3 4 5 6; do
      if rsync --inplace --partial --append --timeout=60 --info=progress2 -e "${SSH[*]}" "$HOST:vbh-sdimage/$file" "$PC_DIR/$PART/$file"; then
        ok=true; break
      fi
      echo "Se ha cortado (intento $try); se reanuda en unos segundos"
      sleep "${VBH_RETRY_S:-15}"
    done
    $ok || { echo "No se ha podido terminar; la próxima vez sigue por donde iba."; exit 1; }
    echo "Comprobando"
    if ! sha256sum --status -c <<<"$sha  $PC_DIR/$PART/$file"; then
      rm -f "${PC_DIR:?}/${PART:?}/${file:?}"
      echo "La imagen ha llegado dañada: se descarta y se vuelve a empezar en la próxima pasada."; exit 1
    fi
    # La que había en OneDrive pasa al PC y la nueva ocupa su sitio.
    local old
    while read -r old; do
      [[ -z "$old" ]] || mv -f "$CLOUD_DIR/$old" "$PC_DIR/$old"
    done < <(images "$CLOUD_DIR")
    mv "$PC_DIR/$PART/$file" "$CLOUD_DIR/$file"
    rmdir "$PC_DIR/$PART" 2>/dev/null || true
    # En el PC se queda solo la anterior.
    images "$PC_DIR" | head -n -1 | while read -r old; do rm -f "${PC_DIR:?}/${old:?}"; done
  fi
  remote "saved $file"
  echo "Guardada en $CLOUD_DIR/$file"
}

open_image() {
  local dir="$ROOT/services/backups" file="${1:-}" out
  if [[ -z "$file" ]]; then
    load_conf
    file="$CLOUD_DIR/$(images "$CLOUD_DIR" | tail -1)"
  fi
  [[ -f "$file" ]] || { echo "No encuentro la imagen: $file"; exit 1; }
  if [[ ! -x "$dir/.venv/bin/python" ]]; then
    echo "==> Preparando el entorno (una vez)"
    python3 -m venv "$dir/.venv"
    "$dir/.venv/bin/pip" install --quiet -r "$dir/requirements.txt"
  fi
  "$dir/.venv/bin/python" -c "import zstandard" 2>/dev/null || "$dir/.venv/bin/pip" install --quiet zstandard
  out="${VBH_OPEN_DIR:-$(win_env USERPROFILE)/Downloads}/$(basename "$file" .zst.age)"
  "$dir/.venv/bin/python" "$ROOT/scripts/open_sd_image.py" "$file" "$out" ${VBH_KEY_FILE:+--key "$VBH_KEY_FILE"}
  cat <<TXT

Lista para grabar: $(wslpath -w "$out")

  1. Abre Raspberry Pi Imager y elige tu Raspberry Pi 4.
  2. Sistema operativo > Usar personalizado > ese fichero.
  3. Elige la SD nueva (32 GB o más) y graba. Si pregunta por personalizar ajustes, di que NO.
  4. Pon la SD en la Pi y enciéndela.
  5. Sigue con «Con la imagen de la SD» en docs/RECOVERY.md (espacio de la tarjeta y tus datos de hoy).
  6. Borra ese fichero .img al terminar: va sin cifrar, con todas tus claves.
TXT
}

install_task() {
  local host="${1:?Uso: sd-image.sh install usuario@pi 'carpeta de OneDrive' 'carpeta del PC'}" cloud pc
  [[ "$host" =~ ^[A-Za-z0-9._@-]+$ ]] || { echo "Host no válido: $host"; exit 1; }
  if [[ -n "${2:-}" && -n "${3:-}" ]]; then
    cloud="$2"; pc="$3"
    [[ "$cloud" == /* ]] || cloud="$(wslpath -u "$cloud")"
    [[ "$pc" == /* ]] || pc="$(wslpath -u "$pc")"
  elif [[ -f "$CONF" ]]; then
    load_conf; cloud="$CLOUD_DIR"; pc="$PC_DIR"          # reinstalar sin repetir las carpetas
  else
    echo "Faltan las carpetas: sd-image.sh install $host 'carpeta de OneDrive' 'carpeta del PC'"; exit 1
  fi
  [[ -d "$cloud" ]] || { echo "No existe la carpeta: $cloud"; exit 1; }
  [[ -d "$pc" ]] || { echo "No existe la carpeta: $pc"; exit 1; }
  [[ "$cloud" != "$pc" ]] || { echo "Las dos carpetas tienen que ser distintas."; exit 1; }
  mkdir -p "$(dirname "$CONF")"
  { printf 'HOST=%q\n' "$host"; printf 'CLOUD_DIR=%q\n' "$cloud"; printf 'PC_DIR=%q\n' "$pc"; } > "$CONF"
  [[ -z "${VBH_NO_TASK:-}" ]] || return 0
  # conhost --headless: sin ventana cada vez que se ejecuta.
  powershell.exe -NoProfile -Command "
    \$ErrorActionPreference = 'Stop'
    \$a = New-ScheduledTaskAction -Execute 'conhost.exe' -Argument '--headless wsl.exe -d $WSL_DISTRO_NAME -- $ROOT/scripts/sd-image.sh fetch'
    \$t = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 30)
    \$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 6)
    Register-ScheduledTask -TaskName '$TASK' -Action \$a -Trigger \$t -Settings \$s -Force -Description 'Recoge la imagen de la SD de la Raspberry y la deja en OneDrive' | Out-Null" </dev/null
  echo "Tarea «$TASK» creada: mira cada 30 minutos, con el PC encendido y tu sesión iniciada."
}

case "${1:-}" in
  install) install_task "${@:2}" ;;
  uninstall) powershell.exe -NoProfile -Command "Unregister-ScheduledTask -TaskName '$TASK' -Confirm:\$false" </dev/null; echo "Tarea quitada; las imágenes siguen en su sitio." ;;
  fetch) fetch ;;
  open) open_image "${2:-}" ;;
  *) sed -n '2,12p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 1 ;;
esac
