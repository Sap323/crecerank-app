"""Informe PDF del análisis, con la marca del cliente y sin marca de producto."""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from io import BytesIO
from typing import Any, Dict, List, Optional
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Circle, Drawing, Line, Polygon, PolyLine, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.setup.ai_logic import _prompt_lang, get_country_name

_INK = colors.HexColor("#111111")
_MUTED = colors.HexColor("#6B7280")
_LINE = colors.HexColor("#E6E7E4")
_MINT = colors.HexColor("#2AFEB7")
_MINT_SOFT = colors.HexColor("#E8FFF6")
_BG = colors.HexColor("#F4F5F3")
_ZEBRA = colors.HexColor("#F7F8F6")
_OWN = colors.HexColor("#E8FFF6")
_DOT = colors.HexColor("#14B8A6")
_GRID = colors.HexColor("#E4E4E7")

_COPY = {
    "es": {
        "report": "Informe de visibilidad en IA",
        "prepared": "Preparado para",
        "prepared_by": "Preparado por",
        "country": "País",
        "analysis": "Análisis",
        "visibility": "Visibilidad",
        "position": "Posición media",
        "prompts": "Prompts con mención",
        "vs_previous": "Frente al análisis anterior",
        "models": "Por modelo",
        "model": "Modelo",
        "mentions": "Menciones",
        "competitors": "Competidores",
        "name": "Nombre",
        "dr": "DR",
        "prompt_results": "Resultados por prompt",
        "prompt": "Prompt",
        "mention": "Mención",
        "yes": "Sí",
        "no": "No",
        "sources": "Fuentes citadas",
        "source": "Dominio",
        "citations": "Citas",
        "history": "Evolución semanal",
        "date": "Fecha",
        "months": ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"),
    },
    "en": {
        "report": "AI visibility report",
        "prepared": "Prepared for",
        "prepared_by": "Prepared by",
        "country": "Country",
        "analysis": "Analysis",
        "visibility": "Visibility",
        "position": "Average position",
        "prompts": "Prompts with a mention",
        "vs_previous": "Versus the previous analysis",
        "models": "By model",
        "model": "Model",
        "mentions": "Mentions",
        "competitors": "Competitors",
        "name": "Name",
        "dr": "DR",
        "prompt_results": "Results by prompt",
        "prompt": "Prompt",
        "mention": "Mention",
        "yes": "Yes",
        "no": "No",
        "sources": "Cited sources",
        "source": "Domain",
        "citations": "Citations",
        "history": "Weekly trend",
        "date": "Date",
        "months": ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
    },
    "pt": {
        "report": "Relatório de visibilidade em IA",
        "prepared": "Preparado para",
        "prepared_by": "Preparado por",
        "country": "País",
        "analysis": "Análise",
        "visibility": "Visibilidade",
        "position": "Posição média",
        "prompts": "Prompts com menção",
        "vs_previous": "Em relação à análise anterior",
        "models": "Por modelo",
        "model": "Modelo",
        "mentions": "Menções",
        "competitors": "Concorrentes",
        "name": "Nome",
        "dr": "DR",
        "prompt_results": "Resultados por prompt",
        "prompt": "Prompt",
        "mention": "Menção",
        "yes": "Sim",
        "no": "Não",
        "sources": "Fontes citadas",
        "source": "Domínio",
        "citations": "Citações",
        "history": "Evolução semanal",
        "date": "Data",
        "months": ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"),
    },
}

_PROVIDER_LABELS = {
    "chatgpt": "ChatGPT",
    "aioverview": "Google AI",
    "aimode": "Google AI Mode",
    "google": "Google AI",
    "gemini": "Gemini",
    "perplexity": "Perplexity",
    "bingaimode": "Bing AI Mode",
    "copilot": "Copilot",
    "claude": "Claude",
}


def pdf_ui_lang(lang: Optional[str]) -> str:
    raw = (lang or "es").strip().lower()
    if raw.startswith("en"):
        return "en"
    if raw.startswith("pt"):
        return "pt"
    return "es"


def pdf_lang_for_country(country_iso: Optional[str], fallback: Optional[str] = None) -> str:
    """Idioma del informe: el del país analizado. Sin país, el de la interfaz."""
    cc = (country_iso or "").strip().upper()[:2]
    if cc:
        return _prompt_lang(cc)
    return pdf_ui_lang(fallback)


def pdf_download_filename(brand_name: str) -> str:
    raw = unicodedata.normalize("NFKD", (brand_name or "analisis").strip().lower())
    ascii_name = raw.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")[:40] or "analisis"
    return f"{slug}-analisis.pdf"


def _latin(text: Any) -> str:
    s = str(text if text is not None else "")
    s = (
        s.replace("\u2014", "-")
        .replace("\u2013", "-")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u2026", "...")
        .replace("\u00a0", " ")
    )
    return s.encode("latin-1", "replace").decode("latin-1")


def _p(text: Any) -> str:
    return escape(_latin(text)).replace("\n", "<br/>")


def _fmt_date(iso: Optional[str], months: tuple) -> str:
    raw = (iso or "").strip()
    if not raw:
        return ""
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return raw[:10]
    return f"{dt.day} {months[dt.month - 1]} {dt.year}"


def _pct(value: Any) -> str:
    if value is None:
        return "—"
    try:
        return f"{round(float(value))}%"
    except (TypeError, ValueError):
        return "—"


def _pos(value: Any) -> str:
    if value is None:
        return "—"
    try:
        n = float(value)
    except (TypeError, ValueError):
        return "—"
    if n <= 0:
        return "—"
    shown = int(n) if n == int(n) else round(n, 1)
    return f"#{shown}"


def _dr(value: Any) -> str:
    if value is None:
        return "—"
    try:
        n = float(value)
    except (TypeError, ValueError):
        return "—"
    return str(int(n)) if n == int(n) else f"{n:.1f}"


def _domain(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    host = re.sub(r"^https?://", "", raw, flags=re.I)
    host = host.split("/")[0].split("?")[0]
    if host.lower().startswith("www."):
        host = host[4:]
    return host


def _prompt_mentioned(row: Dict[str, Any]) -> bool:
    cells = row.get("cells") if isinstance(row.get("cells"), dict) else {}
    for cell in cells.values():
        if not isinstance(cell, dict):
            continue
        try:
            if int(cell.get("mentioned_count") or 0) > 0:
                return True
        except (TypeError, ValueError):
            continue
    return False


def _styles() -> Dict[str, ParagraphStyle]:
    return {
        "brand": ParagraphStyle(
            "wl-brand",
            fontName="Helvetica-Bold",
            fontSize=22,
            leading=26,
            textColor=_INK,
            spaceAfter=2,
        ),
        "meta": ParagraphStyle(
            "wl-meta",
            fontName="Helvetica",
            fontSize=9,
            leading=12,
            textColor=_MUTED,
        ),
        "title": ParagraphStyle(
            "wl-title",
            fontName="Helvetica-Bold",
            fontSize=13,
            leading=16,
            textColor=_INK,
            spaceBefore=2,
            spaceAfter=2,
        ),
        "section": ParagraphStyle(
            "wl-section",
            fontName="Helvetica-Bold",
            fontSize=11,
            leading=14,
            textColor=_INK,
            spaceBefore=0,
            spaceAfter=0,
        ),
        "cell": ParagraphStyle(
            "wl-cell",
            fontName="Helvetica",
            fontSize=8,
            leading=10,
            textColor=_INK,
        ),
        "cell_right": ParagraphStyle(
            "wl-cell-right",
            fontName="Helvetica",
            fontSize=8,
            leading=10,
            textColor=_INK,
            alignment=TA_RIGHT,
        ),
        "head": ParagraphStyle(
            "wl-head",
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=10,
            textColor=_INK,
        ),
        "head_right": ParagraphStyle(
            "wl-head-right",
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=10,
            textColor=_INK,
            alignment=TA_RIGHT,
        ),
        "kpi_label": ParagraphStyle(
            "wl-kpi-label",
            fontName="Helvetica",
            fontSize=8,
            leading=10,
            textColor=_MUTED,
        ),
        "kpi_value": ParagraphStyle(
            "wl-kpi-value",
            fontName="Helvetica-Bold",
            fontSize=16,
            leading=19,
            textColor=_INK,
        ),
    }


def _header_footer(letterhead: str, domain: str, logo_bytes: Optional[bytes] = None):
    name = _latin(letterhead)[:72]
    host = _latin(domain)[:48]
    logo = None
    if logo_bytes:
        try:
            logo = ImageReader(BytesIO(logo_bytes))
        except Exception:
            logo = None

    def draw(canvas, doc):
        canvas.saveState()
        width, height = A4
        canvas.setFillColor(_BG)
        canvas.rect(0, 0, width, height, fill=1, stroke=0)
        text_x = 16 * mm
        if logo is not None:
            try:
                iw, ih = logo.getSize()
                max_h = 8 * mm
                max_w = 28 * mm
                scale = min(max_w / float(iw or 1), max_h / float(ih or 1))
                w, h = iw * scale, ih * scale
                canvas.drawImage(
                    logo,
                    16 * mm,
                    height - 13.2 * mm - (h / 2),
                    width=w,
                    height=h,
                    mask="auto",
                    preserveAspectRatio=True,
                    anchor="w",
                )
                text_x = 16 * mm + w + 2.5 * mm
            except Exception:
                text_x = 16 * mm
        canvas.setFillColor(_INK)
        canvas.setFont("Helvetica-Bold", 8)
        canvas.drawString(text_x, height - 12 * mm, name)
        canvas.setFillColor(_MUTED)
        canvas.setFont("Helvetica", 8)
        if host:
            canvas.drawRightString(width - 16 * mm, height - 12 * mm, host)
        canvas.setStrokeColor(_MINT)
        canvas.setLineWidth(2.4)
        canvas.line(16 * mm, height - 16 * mm, width - 16 * mm, height - 16 * mm)
        canvas.setFillColor(_MUTED)
        canvas.setFont("Helvetica", 8)
        canvas.drawRightString(width - 16 * mm, 10 * mm, str(doc.page))
        canvas.restoreState()

    return draw


def _table(rows: List[List[Any]], col_widths: List[float]) -> Table:
    table = Table(rows, colWidths=col_widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), _MINT),
                ("TEXTCOLOR", (0, 0), (-1, 0), _INK),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("TEXTCOLOR", (0, 1), (-1, -1), _INK),
                ("BACKGROUND", (0, 1), (-1, -1), colors.white),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _ZEBRA]),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LINEBELOW", (0, 0), (-1, 0), 0, _MINT),
                ("LINEBELOW", (0, 1), (-1, -2), 0.2, _LINE),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
            ]
        )
    )
    return table


def top_source_domains(sources: Optional[List[Dict[str, Any]]], limit: int = 10) -> List[Dict[str, Any]]:
    """Los dominios más citados. Una fila por dominio, no por página."""
    best: Dict[str, Dict[str, Any]] = {}
    page_fallback: Dict[str, int] = {}
    for item in sources or []:
        if not isinstance(item, dict):
            continue
        host = _domain(item.get("url") or "") or _domain(item.get("label") or "")
        if not host:
            continue
        key = host.lower()
        meta = item.get("relevance_meta") if isinstance(item.get("relevance_meta"), dict) else {}
        domain_cites = 0
        page_cites = 0
        try:
            domain_cites = int(meta.get("citations_domain_scan") or 0)
        except (TypeError, ValueError):
            domain_cites = 0
        try:
            page_cites = int(meta.get("citations_url") or 0)
        except (TypeError, ValueError):
            page_cites = 0
        if domain_cites:
            prev = best.get(key)
            if prev is None or domain_cites > int(prev["citations"]):
                best[key] = {"domain": host, "citations": domain_cites}
        elif page_cites:
            page_fallback[key] = page_fallback.get(key, 0) + page_cites
            if key not in best:
                best[key] = {"domain": host, "citations": 0}
    for key, total in page_fallback.items():
        row = best.get(key)
        if row and not row["citations"]:
            row["citations"] = total
    ranked = [row for row in best.values() if int(row["citations"]) > 0]
    ranked.sort(key=lambda row: (-int(row["citations"]), str(row["domain"]).lower()))
    if not ranked and best:
        ranked = list(best.values())
        ranked.sort(key=lambda row: str(row["domain"]).lower())
    return ranked[:limit]


def _history_points(history: List[Dict[str, Any]]) -> List[tuple]:
    parsed = []
    for point in history:
        raw = point.get("started_at") or point.get("date") or point.get("finished_at")
        try:
            when = datetime.fromisoformat(str(raw or "").replace("Z", "+00:00"))
        except ValueError:
            continue
        try:
            pct = float(point.get("visibility_pct"))
        except (TypeError, ValueError):
            continue
        parsed.append((when, max(0.0, min(100.0, pct))))
    parsed.sort(key=lambda item: item[0])
    return parsed[-12:]


def _visibility_chart(points: List[tuple], width: float) -> Drawing:
    height = 62 * mm
    drawing = Drawing(width, height)
    drawing.add(Rect(0, 0, width, height, rx=8, ry=8, fillColor=colors.white, strokeColor=_LINE, strokeWidth=0.6))
    left = 14 * mm
    right = 6 * mm
    top = 7 * mm
    bottom = 12 * mm
    plot_w = width - left - right
    plot_h = height - top - bottom

    def y_of(pct: float) -> float:
        return bottom + plot_h * (pct / 100.0)

    def x_of(index: int) -> float:
        if len(points) <= 1:
            return left + plot_w / 2.0
        return left + plot_w * (index / (len(points) - 1))

    for tick in (0, 25, 50, 75, 100):
        y = y_of(tick)
        drawing.add(Line(left, y, left + plot_w, y, strokeColor=_GRID, strokeWidth=0.4))
        drawing.add(String(left - 1.6 * mm, y - 2, str(tick), fontName="Helvetica", fontSize=7, fillColor=_MUTED, textAnchor="end"))

    coords = [(x_of(i), y_of(pct)) for i, (_, pct) in enumerate(points)]
    for x, _y in coords:
        drawing.add(Line(x, bottom, x, bottom + plot_h, strokeColor=_GRID, strokeWidth=0.4, strokeDashArray=[1.5, 2]))
    if len(coords) >= 2:
        area = [left, bottom]
        for x, y in coords:
            area.extend([x, y])
        area.extend([left + plot_w, bottom])
        fill = Polygon(area, strokeColor=None, strokeWidth=0)
        fill.fillColor = _MINT
        fill.fillOpacity = 0.28
        drawing.add(fill)
        drawing.add(PolyLine([n for pair in coords for n in pair], strokeColor=_MINT, strokeWidth=1.8, strokeLineCap=1, strokeLineJoin=1))
    show_every = 1 if len(points) <= 8 else 2
    for i, ((when, _pct), (x, y)) in enumerate(zip(points, coords)):
        drawing.add(Circle(x, y, 2.6, fillColor=_DOT, strokeColor=colors.white, strokeWidth=0.7))
        if i % show_every and i != len(points) - 1:
            continue
        drawing.add(
            String(
                x,
                3.4 * mm,
                f"{when.day:02d}/{when.month:02d}",
                fontName="Helvetica",
                fontSize=7,
                fillColor=_MUTED,
                textAnchor="middle",
            )
        )
    return drawing


def _section_heading(text: str, styles: Dict[str, ParagraphStyle], width: float) -> Table:
    table = Table([[Paragraph(_p(text), styles["section"])]], colWidths=[width])
    table.setStyle(
        TableStyle(
            [
                ("LINEBEFORE", (0, 0), (0, 0), 3, _MINT),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    return table


def _mark_own_rows(table: Table, own_indexes: List[int]) -> None:
    for idx in own_indexes:
        table.setStyle(TableStyle([("BACKGROUND", (0, idx), (-1, idx), _OWN)]))


def build_white_label_analysis_pdf(
    panel: Dict[str, Any],
    sources: Optional[List[Dict[str, Any]]] = None,
    *,
    lang: Optional[str] = None,
    country_iso: str = "",
    agency_name: str = "",
    agency_logo: Optional[bytes] = None,
) -> bytes:
    """PDF del análisis. El membrete es la agencia si cargó nombre o logo; si no, la marca analizada."""
    code = pdf_lang_for_country(country_iso, lang)
    copy = _COPY[code]
    styles = _styles()
    brand_name = (panel.get("brand_display_name") or "").strip() or _domain(panel.get("brand_url") or "") or "Marca"
    domain = _domain(panel.get("brand_url") or "")
    country = get_country_name((country_iso or "").strip().upper()[:2]) if (country_iso or "").strip() else ""
    if country == (country_iso or "").strip().upper()[:2]:
        country = ""
    summary = panel.get("summary") if isinstance(panel.get("summary"), dict) else {}
    started = _fmt_date(panel.get("scan_started_at"), copy["months"])

    agency = (agency_name or "").strip()
    letterhead = agency or brand_name
    story: List[Any] = []
    story.append(Spacer(1, 4 * mm))
    if agency and agency.lower() != brand_name.lower():
        story.append(Paragraph(_p(f"{copy['prepared_by']} {agency}"), styles["meta"]))
        story.append(Spacer(1, 1.5 * mm))
    story.append(Paragraph(_p(brand_name), styles["brand"]))
    meta_bits = [bit for bit in (domain, f"{copy['country']}: {country}" if country else "") if bit]
    if meta_bits:
        story.append(Paragraph(_p(" · ".join(meta_bits)), styles["meta"]))
    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph(_p(copy["report"]), styles["title"]))
    if started:
        story.append(Paragraph(_p(f"{copy['analysis']}: {started}"), styles["meta"]))
    story.append(Spacer(1, 5 * mm))

    content_width = A4[0] - 32 * mm
    kpi = [
        [
            Paragraph(_p(copy["visibility"]), styles["kpi_label"]),
            Paragraph(_p(copy["position"]), styles["kpi_label"]),
            Paragraph(_p(copy["prompts"]), styles["kpi_label"]),
        ],
        [
            Paragraph(_p(_pct(panel.get("visibility_pct"))), styles["kpi_value"]),
            Paragraph(_p(_pos(summary.get("avg_position"))), styles["kpi_value"]),
            Paragraph(
                _p(
                    f"{summary.get('prompts_with_mention') if summary.get('prompts_with_mention') is not None else '—'}"
                    f"/{summary.get('total_prompts') if summary.get('total_prompts') is not None else '—'}"
                ),
                styles["kpi_value"],
            ),
        ],
    ]
    kpi_table = Table(kpi, colWidths=[content_width / 3.0] * 3)
    kpi_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), ( -1, 0), 8),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 8),
                ("BOX", (0, 0), (-1, -1), 0.6, _LINE),
                ("LINEABOVE", (0, 0), (-1, 0), 3, _MINT),
                ("LINEAFTER", (0, 0), (-2, -1), 0.3, _LINE),
            ]
        )
    )
    story.append(kpi_table)
    trend = (panel.get("trend_vs_previous") or "").strip()
    if trend:
        story.append(Spacer(1, 2 * mm))
        story.append(Paragraph(_p(f"{copy['vs_previous']}: {trend}"), styles["meta"]))

    history = _history_points([h for h in (panel.get("visibility_history") or []) if isinstance(h, dict)])
    if history:
        story.append(Spacer(1, 6 * mm))
        story.append(_section_heading(copy["history"], styles, content_width))
        story.append(Spacer(1, 2.5 * mm))
        story.append(_visibility_chart(history, content_width))

    by_provider = summary.get("by_provider") if isinstance(summary.get("by_provider"), dict) else {}
    providers = [p for p in (panel.get("providers") or []) if p]
    if not providers:
        providers = list(by_provider.keys())
    if providers and by_provider:
        story.append(Spacer(1, 4 * mm))
        story.append(_section_heading(copy["models"], styles, content_width))
        story.append(Spacer(1, 2 * mm))
        rows = [[
            Paragraph(_p(copy["model"]), styles["head"]),
            Paragraph(_p(copy["mentions"]), styles["head_right"]),
        ]]
        for prov in providers:
            block = by_provider.get(prov) if isinstance(by_provider.get(prov), dict) else {}
            mentioned = block.get("mentioned")
            total = block.get("total")
            label = _PROVIDER_LABELS.get(str(prov).lower(), str(prov))
            ratio = "—"
            if mentioned is not None and total:
                ratio = f"{mentioned}/{total}"
            rows.append([
                Paragraph(_p(label), styles["cell"]),
                Paragraph(_p(ratio), styles["cell_right"]),
            ])
        story.append(_table(rows, [content_width * 0.7, content_width * 0.3]))

    prompts = [
        row for row in (panel.get("results_by_prompt") or [])
        if isinstance(row, dict) and not row.get("deleted") and (row.get("prompt_text") or "").strip()
    ]
    if prompts:
        story.append(Spacer(1, 4 * mm))
        story.append(_section_heading(copy["prompt_results"], styles, content_width))
        story.append(Spacer(1, 2 * mm))
        rows = [[
            Paragraph(_p(copy["prompt"]), styles["head"]),
            Paragraph(_p(copy["visibility"]), styles["head_right"]),
            Paragraph(_p(copy["position"]), styles["head_right"]),
            Paragraph(_p(copy["mention"]), styles["head_right"]),
        ]]
        for row in prompts[:80]:
            mentioned = _prompt_mentioned(row)
            rows.append([
                Paragraph(_p(row.get("prompt_text") or ""), styles["cell"]),
                Paragraph(_p(_pct(row.get("visibility_pct"))), styles["cell_right"]),
                Paragraph(_p(_pos(row.get("avg_position"))), styles["cell_right"]),
                Paragraph(_p(copy["yes"] if mentioned else copy["no"]), styles["cell_right"]),
            ])
        story.append(_table(rows, [content_width * 0.58, content_width * 0.14, content_width * 0.14, content_width * 0.14]))

    competitors = [c for c in (panel.get("competitors") or []) if isinstance(c, dict)]
    if competitors:
        story.append(Spacer(1, 4 * mm))
        story.append(_section_heading(copy["competitors"], styles, content_width))
        story.append(Spacer(1, 2 * mm))
        rows = [[
            Paragraph(_p(copy["name"]), styles["head"]),
            Paragraph(_p(copy["visibility"]), styles["head_right"]),
            Paragraph(_p(copy["position"]), styles["head_right"]),
            Paragraph(_p(copy["dr"]), styles["head_right"]),
        ]]
        own_indexes: List[int] = []
        for i, row in enumerate(competitors[:30], start=1):
            if row.get("is_own_brand"):
                own_indexes.append(i)
            rows.append([
                Paragraph(_p(row.get("name") or "—"), styles["cell"]),
                Paragraph(_p(_pct(row.get("visibility_pct"))), styles["cell_right"]),
                Paragraph(_p(_pos(row.get("avg_position"))), styles["cell_right"]),
                Paragraph(_p(_dr(row.get("domain_rating"))), styles["cell_right"]),
            ])
        comp = _table(rows, [content_width * 0.46, content_width * 0.18, content_width * 0.18, content_width * 0.18])
        _mark_own_rows(comp, own_indexes)
        story.append(comp)

    domains = top_source_domains(sources, limit=10)
    if domains:
        story.append(Spacer(1, 4 * mm))
        story.append(_section_heading(copy["sources"], styles, content_width))
        story.append(Spacer(1, 2 * mm))
        rows = [[
            Paragraph(_p(copy["source"]), styles["head"]),
            Paragraph(_p(copy["citations"]), styles["head_right"]),
        ]]
        for item in domains:
            rows.append([
                Paragraph(_p(item["domain"]), styles["cell"]),
                Paragraph(_p(str(item["citations"]) if item["citations"] else "—"), styles["cell_right"]),
            ])
        story.append(_table(rows, [content_width * 0.78, content_width * 0.22]))

    buffer = BytesIO()
    brand_latin = _latin(letterhead)

    class _WhiteLabelDoc(SimpleDocTemplate):
        def handle_documentBegin(self):
            super().handle_documentBegin()
            info = self.canv._doc.info
            info.producer = brand_latin
            info.creator = brand_latin

    doc = _WhiteLabelDoc(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=22 * mm,
        bottomMargin=16 * mm,
        title=_latin(f"{brand_name} - {copy['report']}"),
        author=brand_latin,
        creator=brand_latin,
    )
    paint = _header_footer(letterhead, domain, agency_logo or None)
    doc.build(story, onFirstPage=paint, onLaterPages=paint)
    pdf = buffer.getvalue()
    # El comentario de cabecera va antes del xref: hay que sustituirlo sin cambiar su largo.
    for marker in (
        b"ReportLab Generated PDF document (opensource)",
        b"ReportLab generated PDF document -- digest (opensource)",
    ):
        pdf = pdf.replace(marker, b" " * len(marker))
    return pdf
