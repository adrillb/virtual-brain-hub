#!/usr/bin/env bash
# Pasa la wifi de la Pi a 2,4 GHz (llega más lejos que 5 GHz) y le quita el ahorro de energía. Lanzar desde el PC:
#
#   ./scripts/pi-wifi.sh usuario@pi          # cambiar
#   ./scripts/pi-wifi.sh usuario@pi --undo   # volver a que elija sola la banda
#
# El cambio lo hace una tarea en la propia Pi, porque la conexión se corta a mitad. Si en 2,4 GHz no conecta o
# va mal, la tarea vuelve sola a lo que había.
set -euo pipefail

if [[ "${1:-}" == --on-pi ]]; then
  export LC_ALL=C
  mode="$2" dev=wlan0
  con="$(nmcli -g GENERAL.CONNECTION dev show "$dev")"
  [[ -n "$con" ]] || { echo "RESULTADO: $dev no está conectada; no se ha tocado nada"; exit 1; }
  old_band="$(nmcli -g 802-11-wireless.band con show "$con")"
  old_save="$(nmcli -g 802-11-wireless.powersave con show "$con")"
  apply() { nmcli con modify "$con" 802-11-wireless.band "$1" 802-11-wireless.powersave "$2" && nmcli -w 45 con up "$con" ifname "$dev" >/dev/null; }
  healthy() {  # ¿llega al router perdiendo menos del 25 %?
    local gw got
    gw="$(ip -4 route show default dev "$dev" | awk '{print $3; exit}')"
    [[ -n "$gw" ]] || return 1
    got="$(ping -c 20 -i 0.3 -W 2 "$gw" | sed -n 's/.* \([0-9]*\) received.*/\1/p')"
    echo "Router: ${got:-0} de 20 respuestas"
    (( ${got:-0} > 15 ))
  }
  link() { iw dev "$dev" link | awk '/freq|signal|tx bitrate/ {$1=$1; printf "%s · ", $0}'; echo "ahorro: $(iw dev "$dev" get power_save | awk '{print $NF}')"; }
  sleep 3                      # que dé tiempo a cerrar la conexión que lo ha lanzado
  echo "Antes: $(link)"
  if [[ "$mode" == undo ]]; then apply "" 0 || true; echo "Ahora: $(link)"; echo "RESULTADO: deshecho"; exit 0; fi
  if apply bg 2 && sleep 5 && healthy; then
    echo "Ahora: $(link)"; echo "RESULTADO: cambiada a 2,4 GHz"
  else
    for _ in 1 2 3 4 5; do apply "$old_band" "$old_save" && break; sleep 10; done
    echo "Ahora: $(link)"; echo "RESULTADO: en 2,4 GHz no iba bien; se ha vuelto a lo de antes"
  fi
  exit 0
fi

HOST="${1:?Uso: pi-wifi.sh usuario@pi [--undo]}"
MODE=apply; [[ "${2:-}" == --undo ]] && MODE=undo
SSH=(ssh -o ConnectTimeout=10 -o ServerAliveInterval=5 -o ServerAliveCountMax=3)
UNIT="vbh-wifi-$(date +%s)"
"${SSH[@]}" "$HOST" 'cat > ~/.vbh-wifi.sh' < "${BASH_SOURCE[0]}"
echo "==> Contraseña de la Pi (para sudo)"
"${SSH[@]}" -t "$HOST" "sudo systemd-run --quiet --unit=$UNIT bash ~/.vbh-wifi.sh --on-pi $MODE"
echo "==> Cambiando; la Pi se desconecta un momento (hasta 2 o 3 minutos)"
for _ in $(seq 18); do
  sleep 10
  log="$("${SSH[@]}" -o BatchMode=yes "$HOST" "journalctl -u $UNIT -o cat --no-pager" 2>/dev/null)" || continue
  if grep -q RESULTADO <<<"$log"; then
    grep -E '^(Antes|Router|Ahora|RESULTADO)' <<<"$log"
    "${SSH[@]}" -o BatchMode=yes "$HOST" 'rm -f ~/.vbh-wifi.sh' || true
    exit 0
  fi
done
echo "La Pi no ha contestado todavía. Espera un par de minutos y prueba: ping ${HOST#*@}"
exit 1
