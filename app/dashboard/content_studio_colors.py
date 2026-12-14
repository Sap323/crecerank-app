"""Extract a palette from live site HTML. Never invent brand colors."""
from __future__ import annotations

import re
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

_HEX = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})\b")
_RGB = re.compile(r"rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})", re.I)
_THEME = re.compile(
    r'<meta[^>]+name=["\']theme-color["\'][^>]+content=["\']([^"\']+)["\']',
    re.I,
)
_THEME_REV = re.compile(
    r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']theme-color["\']',
    re.I,
)
_CSS_LINK = re.compile(r'<link[^>]+href=["\']([^"\']+)["\'][^>]*>', re.I)
_NAMED_VAR = re.compile(
    r"--(?:color-)?(?:mint|brand|primary|accent|cta|button)[a-z0-9-]*\s*:\s*(#[0-9a-fA-F]{3,8}|rgba?\([^)]+\))",
    re.I,
)
# Gutenberg + Elementor kit defaults: present on almost every WP site, not the brand.
_FRAMEWORK = {
    "#ABB8C3",
    "#F78DA7",
    "#CF2E2E",
    "#FF6900",
    "#FCB900",
    "#7BDCB5",
    "#00D084",
    "#8ED1FC",
    "#0693E3",
    "#9B51E0",
    "#2575FC",
    "#61CE70",
    "#6EC1E4",
    "#F2295B",
    "#4054B2",
    "#0172CB",
    "#0058E6",
}
_NEUTRAL = {
    "#000000",
    "#FFFFFF",
    "#111111",
    "#222222",
    "#333333",
    "#444444",
    "#555555",
    "#666666",
    "#777777",
    "#888888",
    "#999999",
    "#AAAAAA",
    "#BBBBBB",
    "#CCCCCC",
    "#DDDDDD",
    "#EEEEEE",
    "#F5F5F5",
    "#FAFAFA",
    "#0A0A0A",
    "#1A1A1A",
}


def norm_hex(raw: str) -> Optional[str]:
    s = (raw or "").strip()
    if s.lower().startswith("rgb"):
        m = _RGB.search(s)
        if not m:
            return None
        r, g, b = (max(0, min(255, int(m.group(i)))) for i in (1, 2, 3))
        return f"#{r:02X}{g:02X}{b:02X}"
    if not s.startswith("#"):
        return None
    h = s[1:]
    if len(h) == 3 and re.fullmatch(r"[0-9a-fA-F]{3}", h):
        h = "".join(ch * 2 for ch in h)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        return None
    return f"#{h.upper()}"


def hex_rgb(value: str) -> Tuple[int, int, int]:
    h = norm_hex(value) or "#000000"
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def luminance(value: str) -> float:
    r, g, b = (c / 255.0 for c in hex_rgb(value))

    def _c(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * _c(r) + 0.7152 * _c(g) + 0.0722 * _c(b)


def mix_hex(a: str, b: str, t: float) -> str:
    ar, ag, ab = hex_rgb(a)
    br, bg, bb = hex_rgb(b)
    r = int(round(ar + (br - ar) * t))
    g = int(round(ag + (bg - ag) * t))
    bl = int(round(ab + (bb - ab) * t))
    return f"#{r:02X}{g:02X}{bl:02X}"


def contrast_text(bg: str, light: str, dark: str) -> str:
    return dark if luminance(bg) > 0.55 else light


def _is_colorful(value: str) -> bool:
    r, g, b = hex_rgb(value)
    return max(r, g, b) - min(r, g, b) >= 28


def extract_hexes(html: str) -> List[str]:
    found: List[str] = []
    for raw in _HEX.findall(html or ""):
        hx = norm_hex(raw)
        if hx:
            found.append(hx)
    for m in _RGB.finditer(html or ""):
        hx = norm_hex(m.group(0))
        if hx:
            found.append(hx)
    return found


def _named_brand_hex(raw: str) -> Optional[str]:
    for m in _NAMED_VAR.finditer(raw or ""):
        hx = norm_hex(m.group(1))
        if hx and _is_colorful(hx) and hx not in _FRAMEWORK:
            return hx
    return None


def extract_brand_palette(html: str) -> Dict[str, Any]:
    """
    Palette taken only from the page. If the HTML has no colors, fall back to
    black / white / gray — never a made-up brand hue.
    """
    raw = html or ""
    theme = None
    m = _THEME.search(raw) or _THEME_REV.search(raw)
    if m:
        theme = norm_hex(m.group(1))
    named = _named_brand_hex(raw)
    counts = Counter(extract_hexes(raw))
    colorful = [
        (c, n)
        for c, n in counts.most_common()
        if _is_colorful(c) and c not in _NEUTRAL and c not in _FRAMEWORK
    ]
    neutrals = [(c, n) for c, n in counts.most_common() if c in _NEUTRAL or not _is_colorful(c)]
    if named:
        accent = named
    elif theme and _is_colorful(theme) and theme not in _FRAMEWORK:
        accent = theme
    else:
        accent = colorful[0][0] if colorful else None
    lights = sorted((c for c, _ in neutrals), key=luminance, reverse=True)
    darks = sorted((c for c, _ in neutrals), key=luminance)
    bg = next((c for c in lights if luminance(c) >= 0.85), None)
    fg = next((c for c in darks if luminance(c) <= 0.12), None)
    if bg is None:
        bg = "#FFFFFF"
    if fg is None:
        fg = next((c for c in darks if luminance(c) <= 0.25), None) or "#111111"
    if accent is None:
        accent = fg
    muted = mix_hex(fg, bg, 0.45)
    surface = mix_hex(bg, accent, 0.08)
    return {
        "bg": bg,
        "fg": fg,
        "accent": accent,
        "muted": muted,
        "surface": surface,
        "theme": theme,
        "source_colors": [c for c, _ in colorful[:8]],
        "from_site": bool(colorful or theme or named),
    }


def _absolutize(href: str, base: str) -> str:
    from urllib.parse import urljoin

    return urljoin(base, href or "")


def _fetch_text(url: str, timeout: float = 12.0) -> str:
    from urllib.request import Request, urlopen

    req = Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; CreceRank-content-studio)"})
    with urlopen(req, timeout=timeout) as resp:
        raw = resp.read()[:1_500_000]
    return raw.decode("utf-8", "ignore")


def collect_site_styles(html: str, base_url: str, *, max_css: int = 3) -> str:
    """Homepage HTML plus same-origin stylesheets (colors often live only in CSS)."""
    parts = [html or ""]
    seen = set()
    for href in _CSS_LINK.findall(html or ""):
        if "stylesheet" not in href and ".css" not in href.lower():
            # _CSS_LINK only captures href; filter by extension
            pass
        if ".css" not in href.lower() or "fonts.googleapis" in href.lower():
            continue
        abs_url = _absolutize(href.split()[0], base_url)
        if abs_url in seen:
            continue
        seen.add(abs_url)
        try:
            parts.append(_fetch_text(abs_url))
        except Exception:
            continue
        if len(seen) >= max_css:
            break
    return "\n".join(parts)


def extract_brand_palette_from_site(url: str, html: str = "") -> Dict[str, Any]:
    blob = html or ""
    if url:
        if not blob.strip():
            try:
                blob = _fetch_text(url)
            except Exception:
                blob = ""
        try:
            blob = collect_site_styles(blob, url)
        except Exception:
            pass
    return extract_brand_palette(blob)
