#!/usr/bin/env bash
# Re-ejecutar un shard del cron semanal (p. ej. martes shard=1 tras un fallo).
# Uso:
#   export CRON_SECRET=...
#   export BACKEND_URL=https://crecerank.onrender.com
#   ./scripts/run_weekly_cron_shard.sh 1 2
set -euo pipefail

SHARD="${1:-0}"
SHARDS="${2:-2}"
BASE="${BACKEND_URL:-${APP_URL:-}}"
BASE="${BASE%/}"
SECRET="${CRON_SECRET:-}"

if [[ -z "$BASE" ]]; then
  echo "Definí BACKEND_URL (recomendado: https://TU-SERVICIO.onrender.com)" >&2
  exit 1
fi
if [[ -z "$SECRET" ]]; then
  echo "Definí CRON_SECRET (mismo valor que en el servicio web de Render)" >&2
  exit 1
fi

URL="${BASE}/internal/cron/daily-analyses?shard=${SHARD}&shards=${SHARDS}"
echo "POST ${URL}"
curl -fsS -X POST -H "X-Cron-Secret: ${SECRET}" "${URL}" | python3 -m json.tool
