#!/usr/bin/env bash
# Despierta el web (plan Free) y reintenta la cola global. Mismo secret que los crons semanales.
#
#   export CRON_SECRET=...
#   export BACKEND_URL=https://crecerank.onrender.com
#   ./scripts/wake_scan_queue.sh

set -euo pipefail

SECRET="${CRON_SECRET:-}"
BASE="${BACKEND_URL:-${APP_URL:-https://crecerank.onrender.com}}"
BASE="${BASE%/}"

if [[ -z "$SECRET" || -z "$BASE" ]]; then
  echo "Definí CRON_SECRET y BACKEND_URL (o APP_URL)." >&2
  exit 1
fi

curl -fsS -X POST \
  -H "X-Cron-Secret:$SECRET" \
  "$BASE/internal/cron/scan-queue/wake"

echo
