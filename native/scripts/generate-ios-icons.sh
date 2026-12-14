#!/usr/bin/env bash
# Generate iOS AppIcon sizes from frontend/public/logo-mark.png
# App Store (90717): icons must be opaque RGB — no alpha channel.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="${1:-$ROOT/../frontend/public/logo-mark.png}"
OUT="$ROOT/ios/CreceRankNative/Images.xcassets/AppIcon.appiconset"
FLAT="$OUT/_src_flat.png"

if [ ! -f "$SRC" ]; then
  echo "Source image not found: $SRC"
  exit 1
fi

mkdir -p "$OUT"

echo "Building opaque 1024 master (CreceRank mint background)..."
python3 - "$SRC" "$FLAT" <<'PY'
import sys
from PIL import Image

src, dst = sys.argv[1], sys.argv[2]
CANVAS = 1024
# CreceRank mint #2afeb7
BG = (42, 254, 183)

logo = Image.open(src).convert("RGBA")
max_logo = int(CANVAS * 0.82)
logo.thumbnail((max_logo, max_logo), Image.LANCZOS)

canvas = Image.new("RGB", (CANVAS, CANVAS), BG)
x = (CANVAS - logo.width) // 2
y = (CANVAS - logo.height) // 2
canvas.paste(logo, (x, y), logo.split()[3])
canvas.save(dst, format="PNG", optimize=True)
PY

gen() {
  local size="$1"
  local name="$2"
  sips -z "$size" "$size" "$FLAT" --out "$OUT/$name" >/dev/null
  python3 - "$OUT/$name" <<'PY'
import sys
from PIL import Image
path = sys.argv[1]
img = Image.open(path)
if img.mode != "RGB":
    img = img.convert("RGB")
img.save(path, format="PNG", optimize=True)
PY
  local alpha
  alpha=$(sips -g hasAlpha "$OUT/$name" 2>/dev/null | awk '/hasAlpha/ {print $2}')
  if [ "$alpha" != "no" ]; then
    echo "ERROR: $name still has alpha" >&2
    exit 1
  fi
  echo "  $name (${size}x${size}, opaque)"
}

echo "Generating icons in $OUT"
gen 40 icon-20@2x.png
gen 60 icon-20@3x.png
gen 58 icon-29@2x.png
gen 87 icon-29@3x.png
gen 80 icon-40@2x.png
gen 120 icon-40@3x.png
gen 120 icon-60@2x.png
gen 180 icon-60@3x.png
cp "$FLAT" "$OUT/icon-1024.png"
echo "  icon-1024.png (1024x1024, opaque)"

rm -f "$FLAT"

cat > "$OUT/Contents.json" <<'EOF'
{
  "images" : [
    { "filename" : "icon-20@2x.png", "idiom" : "iphone", "scale" : "2x", "size" : "20x20" },
    { "filename" : "icon-20@3x.png", "idiom" : "iphone", "scale" : "3x", "size" : "20x20" },
    { "filename" : "icon-29@2x.png", "idiom" : "iphone", "scale" : "2x", "size" : "29x29" },
    { "filename" : "icon-29@3x.png", "idiom" : "iphone", "scale" : "3x", "size" : "29x29" },
    { "filename" : "icon-40@2x.png", "idiom" : "iphone", "scale" : "2x", "size" : "40x40" },
    { "filename" : "icon-40@3x.png", "idiom" : "iphone", "scale" : "3x", "size" : "40x40" },
    { "filename" : "icon-60@2x.png", "idiom" : "iphone", "scale" : "2x", "size" : "60x60" },
    { "filename" : "icon-60@3x.png", "idiom" : "iphone", "scale" : "3x", "size" : "60x60" },
    { "filename" : "icon-1024.png", "idiom" : "ios-marketing", "scale" : "1x", "size" : "1024x1024" }
  ],
  "info" : { "author" : "xcode", "version" : 1 }
}
EOF

echo "OK — all icons opaque (hasAlpha: no)"
