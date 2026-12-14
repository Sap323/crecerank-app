"""Canva carousel DAHWSTCNaHE: highlighter stacks + idea slides. Site colors only, no logo."""
from __future__ import annotations

import base64
import html
import re
from typing import Any, Dict, List
from urllib.parse import urlparse

from app.dashboard.content_studio_colors import contrast_text, extract_brand_palette, luminance
from app.dashboard.content_studio_humanizer import humanize_text

CANVA_TEMPLATE_ID = "DAHWSTCNaHE"
WIDTH = 1080
HEIGHT = 1350
_FONT = "Arial Black, Impact, Helvetica Neue, Arial, sans-serif"
_BODY = "Helvetica Neue, Arial, sans-serif"
MAX_SLIDES = 6
MAX_HEAD_LINES = 4
MAX_BULLETS = 3
MAX_BULLET_CHARS = 42


def _esc(text: str) -> str:
    return html.escape(humanize_text(text or ""), quote=True)


def _clip_words(text: str, max_chars: int) -> str:
    s = humanize_text(text or "").strip()
    if len(s) <= max_chars:
        return s
    cut = s[:max_chars].rsplit(" ", 1)[0].strip(" .,;:")
    return cut or s[:max_chars]


def _wrap(text: str, width: int) -> List[str]:
    words = humanize_text(text or "").split()
    lines: List[str] = []
    cur = ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if len(trial) > width and cur:
            lines.append(cur)
            cur = w
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines[:6] or [""]


def brand_handle(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = "https://" + raw
    try:
        host = (urlparse(raw).netloc or "").lower()
    except Exception:
        return ""
    host = host.split("@")[-1].split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    name = host.split(".")[0] if host else ""
    name = re.sub(r"[^a-z0-9]+", "", name)
    return f"@{name}" if name else ""


def _text_width(text: str, size: int) -> int:
    return max(40, int(len(text or "") * size * 0.68))


def short_heading(text: str, *, max_words: int = 6) -> str:
    words = [w for w in humanize_text(text or "").split() if w]
    return " ".join(words[:max_words])


def short_bullet(text: str, *, max_chars: int = MAX_BULLET_CHARS) -> str:
    s = humanize_text(text or "").strip()
    s = re.split(r"[:;.]", s, maxsplit=1)[0].strip(" •-")
    return _clip_words(s, max_chars)


def _headline_blocks(heading: str, *, max_lines: int = MAX_HEAD_LINES, line_width: int = 14) -> List[str]:
    words = humanize_text(heading or "").upper().split()
    if not words:
        return [""]
    lines: List[str] = []
    cur: List[str] = []
    for w in words:
        trial = " ".join(cur + [w])
        if cur and len(trial) > line_width:
            lines.append(" ".join(cur))
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(" ".join(cur))
    return lines[:max_lines] or [""]


def _contrast_line(lines: List[str]) -> int:
    if len(lines) < 3:
        return -1
    scored = sorted(range(1, len(lines) - 1), key=lambda i: len(lines[i]), reverse=True)
    return scored[0] if scored else 1


def _fit_bullets(items: Any, *, max_n: int = MAX_BULLETS, max_chars: int = MAX_BULLET_CHARS) -> List[str]:
    out: List[str] = []
    for item in items or []:
        s = _clip_words(str(item), max_chars)
        if s:
            out.append(s)
        if len(out) >= max_n:
            break
    return out


def bullets_from_copy(copy: str, bullets: Any = None) -> List[str]:
    raw = list(bullets) if isinstance(bullets, list) and bullets else []
    if not raw:
        text = humanize_text(copy or "").strip()
        raw = [p.strip(" •-") for p in re.split(r"(?<=[.!?])\s+|[\n•]+", text) if p.strip()]
    out: List[str] = []
    seen = set()
    for item in raw:
        s = short_bullet(str(item))
        key = s.lower()
        if not s or key in seen:
            continue
        seen.add(key)
        out.append(s)
        if len(out) >= MAX_BULLETS:
            break
    return out


def _footer(handle: str, chevron: str) -> str:
    handle_svg = ""
    if handle:
        handle_svg = (
            f'<text x="80" y="1288" fill="{chevron}" font-family="{_BODY}" '
            f'font-size="26">{_esc(handle)}</text>'
        )
    return f"""{handle_svg}
<polyline points="980,1268 1014,1286 980,1304" fill="none" stroke="{chevron}"
  stroke-width="14" stroke-linecap="round" stroke-linejoin="round"/>"""


def _slide_colors(palette: Dict[str, Any]) -> Dict[str, str]:
    bg = palette.get("bg") or "#FFFFFF"
    fg = palette.get("fg") or "#111111"
    accent = palette.get("accent") or fg
    if (accent or "").upper() == (fg or "").upper():
        highlight = bg
    else:
        highlight = accent
    return {"bg": bg, "fg": fg, "accent": accent, "highlight": highlight}


def _bar_row(x: int, y: int, text: str, fill: str, ink: str, *, size: int = 70) -> tuple[str, int]:
    pad_x, pad_y = 22, 14
    h = size + pad_y * 2
    w = min(952, _text_width(text, size) + pad_x * 2)
    svg = (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}"/>'
        f'<text x="{x + pad_x}" y="{y + pad_y + int(size * 0.78)}" fill="{ink}" '
        f'font-family="{_FONT}" font-size="{size}" font-weight="900">{_esc(text)}</text>'
    )
    return svg, y + h + 12


def _plain_row(x: int, y: int, text: str, color: str, *, size: int = 70) -> tuple[str, int]:
    svg = (
        f'<text x="{x}" y="{y + int(size * 0.8)}" fill="{color}" '
        f'font-family="{_FONT}" font-size="{size}" font-weight="900">{_esc(text)}</text>'
    )
    return svg, y + size + 16


def _bullet_rows(x: int, y: int, bullets: List[str], color: str, *, size: int = 40) -> str:
    parts = []
    for bullet in bullets[:MAX_BULLETS]:
        lines = _wrap(bullet, 26)[:2] or [bullet]
        parts.append(
            f'<text x="{x}" y="{y + int(size * 0.8)}" fill="{color}" font-family="{_BODY}" '
            f'font-size="{size}" font-weight="700">• {_esc(lines[0])}</text>'
        )
        y += int(size * 1.4)
        for extra in lines[1:]:
            parts.append(
                f'<text x="{x + 34}" y="{y + int(size * 0.8)}" fill="{color}" font-family="{_BODY}" '
                f'font-size="{size}" font-weight="700">{_esc(extra)}</text>'
            )
            y += int(size * 1.35)
        y += 14
    return "".join(parts)


def _cover_slide(
    *,
    heading: str,
    copy: str,
    bullets: List[str],
    palette: Dict[str, Any],
    handle: str,
) -> str:
    pal = _slide_colors(palette)
    bg, fg, accent = pal["bg"], pal["fg"], pal["accent"]
    highlight = accent if (accent or "").upper() != (bg or "").upper() else fg
    contrast = fg
    ink = contrast_text(highlight, bg, fg)
    contrast_ink = contrast_text(contrast, bg, fg)
    lines = _headline_blocks(short_heading(heading, max_words=7), max_lines=4, line_width=14)
    mark = _contrast_line(lines)
    y = 150
    bars = []
    for i, line in enumerate(lines):
        hi = i == mark
        chunk, y = _bar_row(64, y, line, contrast if hi else highlight, contrast_ink if hi else ink, size=72)
        bars.append(chunk)
    points = bullets or bullets_from_copy(copy)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}">
<rect width="{WIDTH}" height="{HEIGHT}" fill="{bg}"/>
{''.join(bars)}
{_bullet_rows(72, y + 28, points, fg, size=42)}
{_footer(handle, contrast)}
</svg>"""


def _idea_slide(
    *,
    heading: str,
    copy: str,
    bullets: List[str],
    index: int,
    palette: Dict[str, Any],
    handle: str,
) -> str:
    pal = _slide_colors(palette)
    bg, fg, accent = pal["bg"], pal["fg"], pal["accent"]
    slide_bg = fg
    kicker_c = contrast_text(fg, bg, accent)
    highlight = pal["highlight"] if pal["highlight"].upper() != slide_bg.upper() else bg
    bar_ink = contrast_text(highlight, bg, fg)
    words = short_heading(heading, max_words=6).upper().split()
    kicker = words[0] if words else "IDEA"
    rest = _headline_blocks(" ".join(words[1:]), max_lines=2, line_width=14) if len(words) > 1 else [f"NÚMERO {index}"]
    y = 160
    head, y = _plain_row(64, y, kicker, kicker_c, size=76)
    bars = [head]
    for line in rest:
        if not line:
            continue
        chunk, y = _bar_row(64, y, line, highlight, bar_ink, size=68)
        bars.append(chunk)
    points = bullets or bullets_from_copy(copy)
    chevron = highlight if luminance(highlight) > 0.4 else kicker_c
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}">
<rect width="{WIDTH}" height="{HEIGHT}" fill="{slide_bg}"/>
{''.join(bars)}
{_bullet_rows(72, y + 36, points, kicker_c, size=42)}
{_footer(handle, chevron)}
</svg>"""


def _cta_slide(
    *,
    heading: str,
    copy: str,
    bullets: List[str],
    palette: Dict[str, Any],
    handle: str,
) -> str:
    pal = _slide_colors(palette)
    bg, fg, accent = pal["bg"], pal["fg"], pal["accent"]
    slide_bg = fg
    kicker_c = contrast_text(fg, bg, accent)
    highlight = pal["highlight"] if pal["highlight"].upper() != slide_bg.upper() else bg
    bar_ink = contrast_text(highlight, bg, fg)
    lines = _headline_blocks(short_heading(heading, max_words=5), max_lines=2, line_width=14)
    kicker = lines[0] if lines else "LISTO"
    bar = lines[1] if len(lines) > 1 else "AHORA"
    y = 180
    head, y = _plain_row(64, y, kicker, kicker_c, size=80)
    chunk, y = _bar_row(64, y, bar, highlight, bar_ink, size=72)
    points = bullets or bullets_from_copy(copy)
    chevron = highlight if luminance(highlight) > 0.4 else kicker_c
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}">
<rect width="{WIDTH}" height="{HEIGHT}" fill="{slide_bg}"/>
{head}{chunk}
{_bullet_rows(72, y + 40, points, kicker_c, size=44)}
{_footer(handle, chevron)}
</svg>"""


def render_slide_svg(
    *,
    heading: str,
    copy: str,
    index: int,
    total: int,
    palette: Dict[str, Any],
    role: str = "value",
    handle: str = "",
    bullets: Any = None,
) -> str:
    pal = palette if isinstance(palette, dict) else extract_brand_palette("")
    points = bullets_from_copy(copy, bullets)
    if role == "cta" or (total and index == total and role != "hook"):
        return _cta_slide(heading=heading, copy=copy, bullets=points, palette=pal, handle=handle)
    if role == "hook" or index == 1:
        return _cover_slide(heading=heading, copy=copy, bullets=points, palette=pal, handle=handle)
    return _idea_slide(heading=heading, copy=copy, bullets=points, index=index, palette=pal, handle=handle)


def mix_safe(a: str, b: str) -> str:
    from app.dashboard.content_studio_colors import mix_hex

    return mix_hex(a, b, 0.45)


def render_inline_figure_svg(
    *,
    kind: str,
    title: str,
    palette: Dict[str, Any],
    bars: List[Dict[str, Any]] | None = None,
) -> str:
    pal = palette if isinstance(palette, dict) else {}
    bg = pal.get("surface") or pal.get("bg") or "#FFFFFF"
    fg = pal.get("fg") or "#111111"
    accent = pal.get("accent") or fg
    muted = pal.get("muted") or fg
    if kind == "quote":
        lines = _wrap(title, 42)
        text = "".join(
            f'<text x="48" y="{90 + i * 36}" fill="{fg}" font-family="{_BODY}" font-size="28">{_esc(line)}</text>'
            for i, line in enumerate(lines[:4])
        )
        return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="280" viewBox="0 0 1200 280">
<rect width="1200" height="280" rx="18" fill="{bg}"/>
<rect x="0" y="0" width="18" height="280" fill="{accent}"/>
{text}
</svg>"""
    rows = bars or []
    peak = max([float(b.get("value") or 0) for b in rows] + [1])
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="320" viewBox="0 0 1200 320">',
        f'<rect width="1200" height="320" rx="18" fill="{bg}"/>',
        f'<text x="36" y="48" fill="{fg}" font-family="{_BODY}" font-size="26" font-weight="700">{_esc(title)}</text>',
    ]
    for i, bar in enumerate(rows[:4]):
        y = 86 + i * 52
        w = max(8, int(900 * float(bar.get("value") or 0) / peak))
        parts.append(
            f'<text x="36" y="{y}" fill="{muted}" font-family="{_BODY}" font-size="20">{_esc(bar.get("label"))}</text>'
        )
        parts.append(f'<rect x="36" y="{y + 8}" width="900" height="16" rx="8" fill="{mix_safe(bg, muted)}"/>')
        parts.append(f'<rect x="36" y="{y + 8}" width="{w}" height="16" rx="8" fill="{accent}"/>')
    parts.append("</svg>")
    return "".join(parts)


def svg_asset(svg: str, *, kind: str) -> Dict[str, Any]:
    raw = (svg or "").encode("utf-8")
    return {
        "kind": kind,
        "mime": "image/svg+xml",
        "data_base64": base64.b64encode(raw).decode("ascii"),
        "template": CANVA_TEMPLATE_ID,
    }


def render_carousel_assets(
    slides: List[Dict[str, Any]],
    *,
    palette: Dict[str, Any],
    handle: str = "",
) -> List[Dict[str, Any]]:
    rows = [s for s in (slides or []) if isinstance(s, dict)]
    total = max(len(rows), 1)
    out: List[Dict[str, Any]] = []
    for i, slide in enumerate(rows[:MAX_SLIDES], 1):
        role = str(slide.get("role") or ("hook" if i == 1 else "cta" if i == total else "value"))
        points = bullets_from_copy(str(slide.get("copy") or ""), slide.get("bullets"))
        heading = short_heading(str(slide.get("heading") or ""), max_words=7 if i == 1 else 6)
        svg = render_slide_svg(
            heading=heading,
            copy=str(slide.get("copy") or ""),
            bullets=points,
            index=i,
            total=total,
            palette=palette,
            role=role,
            handle=handle,
        )
        asset = svg_asset(svg, kind="carousel")
        asset.update(
            {
                "n": i,
                "heading": heading,
                "copy": " ".join(points),
                "bullets": points,
                "role": role,
            }
        )
        out.append(asset)
    return out
