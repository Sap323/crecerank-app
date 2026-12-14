#!/usr/bin/env bash
# Fix React-hermes build on Xcode 26+ (folly::Expected vs variable name "expected").
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FILES=(
  "$ROOT/node_modules/react-native/ReactCommon/hermes/executor/HermesExecutorFactory.cpp"
  "$ROOT/node_modules/react-native-macos/ReactCommon/hermes/executor/HermesExecutorFactory.cpp"
)

patch_file() {
  local file="$1"
  if [ ! -f "$file" ]; then
    echo "Skip (missing): $file"
    return 0
  fi
  if grep -q 'expected_tid' "$file"; then
    echo "Already patched: $file"
    return 0
  fi
  python3 - "$file" <<'PY'
import sys
from pathlib import Path
path = Path(sys.argv[1])
text = path.read_text()
if '#include <thread>' not in text:
    text = text.replace(
        '#include "HermesExecutorFactory.h"\n',
        '#include "HermesExecutorFactory.h"\n\n#include <thread>\n',
        1,
    )
text = text.replace('std::thread::id expected =', 'std::thread::id expected_tid =')
text = text.replace('expected, this_id, std::memory_order_relaxed', 'expected_tid, this_id, std::memory_order_relaxed')
text = text.replace('} else if (expected == this_id)', '} else if (expected_tid == this_id)')
text = text.replace('expected, std::thread::id(), std::memory_order_relaxed', 'expected_tid, std::thread::id(), std::memory_order_relaxed')
path.write_text(text)
print(f"Patched: {path}")
PY
}

for f in "${FILES[@]}"; do
  patch_file "$f"
done

echo "Hermes Xcode 26 patch done."
