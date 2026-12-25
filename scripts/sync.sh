#!/usr/bin/env bash
# Pone este equipo al día con GitHub. Claude Code lo lanza solo al abrir una conversación en esta carpeta
# (.claude/settings.json) y lee lo que escribe; también se puede lanzar a mano.
#
# Solo avanza (--ff-only): nunca mezcla ni pisa cambios. Si no puede, lo dice y no toca nada.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 0
export GIT_TERMINAL_PROMPT=0 LC_ALL=C

before="$(git rev-parse HEAD)"
if ! timeout 25 git fetch --quiet 2>/dev/null; then
  echo "[sync] AVISO: no se ha podido consultar GitHub (¿sin conexión?). Este equipo puede no estar al día: dilo antes de cambiar nada."
  exit 0
fi
if ! up="$(git rev-parse --abbrev-ref '@{upstream}' 2>/dev/null)"; then
  echo "[sync] AVISO: la rama $(git branch --show-current) no está enlazada con GitHub; no se ha traído nada."
  exit 0
fi

if [[ "$(git rev-list --count "HEAD..$up")" -gt 0 ]]; then
  if out="$(git merge --ff-only --quiet "$up" 2>&1)"; then
    echo "[sync] Traídos de GitHub $(git rev-list --count "$before..HEAD") commits:"
    git log --oneline "$before..HEAD" | head -10
  else
    echo "[sync] AVISO: hay cambios en GitHub que no se han podido traer. No cambies nada hasta resolverlo con el usuario:"
    echo "$out" | head -8
  fi
else
  echo "[sync] Este equipo está al día con GitHub."
fi
ahead="$(git rev-list --count "$up..HEAD")"
[[ "$ahead" -gt 0 ]] && echo "[sync] Hay $ahead commits sin subir en este equipo: recuerda al usuario el git push."
[[ -n "$(git status --porcelain --untracked-files=no)" ]] && echo "[sync] Hay cambios sin commit en este equipo: díselo al usuario."
exit 0
