#!/usr/bin/env bash
# Llama a un servicio local con el token interno.
#   ./scripts/call.sh tasks GET /health
#   ./scripts/call.sh tasks GET /tools <telegram_id>
#   ./scripts/call.sh tasks POST /tools/get_projects <telegram_id> '{}'
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SVC="${1:?servicio}"; METHOD="${2:?método}"; PATH_="${3:?ruta}"; USER_ID="${4:-}"; BODY="${5:-}"
if [[ "$SVC" == "bot" ]]; then DIR="$ROOT/bot"; else DIR="$ROOT/services/$SVC"; fi
set -a; source "$ROOT/.env"; source "$DIR/.env"; set +a
args=(-s -X "$METHOD" -H "X-Internal-Token: $INTERNAL_TOKEN")
[[ -n "$USER_ID" ]] && args+=(-H "X-User-Id: $USER_ID")
[[ -n "$BODY" ]] && args+=(-H "Content-Type: application/json" -d "$BODY")
curl "${args[@]}" "http://127.0.0.1:$PORT$PATH_" | python3 -m json.tool --no-ensure-ascii
