#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

export DEVELOPER_DIR="${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}"

if [ ! -d "$DEVELOPER_DIR" ]; then
  echo "Xcode not found at $DEVELOPER_DIR"
  echo "Install Xcode, then run:"
  echo "  sudo xcode-select -s /Applications/Xcode.app/Contents/Developer"
  exit 1
fi

if ! curl -sf http://localhost:8081/status >/dev/null 2>&1; then
  echo "Starting Metro on http://localhost:8081 ..."
  node node_modules/react-native/cli.js start --port 8081 >/tmp/crecerank-metro.log 2>&1 &
  for _ in $(seq 1 30); do
    curl -sf http://localhost:8081/status >/dev/null 2>&1 && break
    sleep 1
  done
fi

exec node node_modules/react-native/cli.js run-macos "$@"
