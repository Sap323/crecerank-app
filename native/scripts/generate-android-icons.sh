#!/usr/bin/env bash
# Generate Android launcher + adaptive icons from frontend/public/logo-mark.png
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="${1:-$ROOT/../frontend/public/logo-mark.png}"
RES="$ROOT/android/app/src/main/res"
BG="#2afeb7"

if [ ! -f "$SRC" ]; then
  echo "Source image not found: $SRC"
  exit 1
fi

mkdir -p "$RES/mipmap-anydpi-v26" "$RES/drawable"

python3 - "$SRC" "$RES" "$BG" <<'PY'
import sys
from pathlib import Path
from PIL import Image, ImageDraw

src_path, res_root, bg_hex = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
BG = tuple(int(bg_hex[i : i + 2], 16) for i in (1, 3, 5))
logo_src = Image.open(src_path).convert("RGBA")

DENSITIES = {
    "mipmap-mdpi": (48, 108),
    "mipmap-hdpi": (72, 162),
    "mipmap-xhdpi": (96, 216),
    "mipmap-xxhdpi": (144, 324),
    "mipmap-xxxhdpi": (192, 432),
}


def paste_logo(canvas: Image.Image, logo: Image.Image, max_frac: float) -> None:
    max_side = int(min(canvas.width, canvas.height) * max_frac)
    item = logo.copy()
    item.thumbnail((max_side, max_side), Image.LANCZOS)
    x = (canvas.width - item.width) // 2
    y = (canvas.height - item.height) // 2
    canvas.paste(item, (x, y), item.split()[3])


def round_mask(size: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    draw.ellipse((0, 0, size - 1, size - 1), fill=255)
    return mask


for folder, (legacy_size, fg_size) in DENSITIES.items():
    out_dir = res_root / folder
    out_dir.mkdir(parents=True, exist_ok=True)

    legacy = Image.new("RGB", (legacy_size, legacy_size), BG)
    paste_logo(legacy, logo_src, 0.82)
    legacy.save(out_dir / "ic_launcher.png", format="PNG", optimize=True)

    round_icon = legacy.copy()
    mask = round_mask(legacy_size)
    round_rgba = round_icon.convert("RGBA")
    round_rgba.putalpha(mask)
    round_rgb = Image.new("RGB", (legacy_size, legacy_size), BG)
    round_rgb.paste(round_rgba, mask=round_rgba.split()[3])
    round_rgb.save(out_dir / "ic_launcher_round.png", format="PNG", optimize=True)

    fg = Image.new("RGBA", (fg_size, fg_size), (0, 0, 0, 0))
    paste_logo(fg, logo_src, 0.62)
    fg.save(out_dir / "ic_launcher_foreground.png", format="PNG", optimize=True)
    print(f"  {folder}: legacy {legacy_size}px, foreground {fg_size}px")

PY

cat > "$RES/drawable/ic_launcher_background.xml" <<EOF
<?xml version="1.0" encoding="utf-8"?>
<shape xmlns:android="http://schemas.android.com/apk/res/android" android:shape="rectangle">
    <solid android:color="$BG" />
</shape>
EOF

cat > "$RES/mipmap-anydpi-v26/ic_launcher.xml" <<'EOF'
<?xml version="1.0" encoding="utf-8"?>
<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">
    <background android:drawable="@drawable/ic_launcher_background" />
    <foreground android:drawable="@mipmap/ic_launcher_foreground" />
</adaptive-icon>
EOF

cat > "$RES/mipmap-anydpi-v26/ic_launcher_round.xml" <<'EOF'
<?xml version="1.0" encoding="utf-8"?>
<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">
    <background android:drawable="@drawable/ic_launcher_background" />
    <foreground android:drawable="@mipmap/ic_launcher_foreground" />
</adaptive-icon>
EOF

echo "OK — Android launcher icons written under $RES"
