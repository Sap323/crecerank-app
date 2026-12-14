"""Mail 1: conexiones listas + auditoría + próximos mails del piloto."""
from __future__ import annotations

import html as html_lib
import re
from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import urlparse

# Sans-serif CreceRank. Comillas simples: el style HTML usa comillas dobles (si no, Gmail cae a Times).
_FONT = "Geist, Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
_INK = "#000000"
_DEEP = "#023635"
_MID = "#126f5c"
_MUTED = "#6b7280"
_LINE = "rgba(2, 54, 53, 0.12)"
_PANEL = "#f7f9f7"
_MINT_SOFT = "#e8fff6"

MAIL1_UPCOMING: List[Dict[str, str]] = [
    {
        "title": "Credibilidad",
        "detail": "Autor visible, resumen e índice en el blog. Podrás aceptar o pedir ajustes.",
    },
    {
        "title": "Ajustes técnicos del sitio",
        "detail": "Cambios concretos para que las IA lean mejor tu web (guía corta, fichas, velocidad y seguridad básica).",
    },
    {
        "title": "Temas que faltan",
        "detail": "Artículos y ángulos con datos de tu marca, listos para revisar.",
    },
    {
        "title": "Listados y directorios",
        "detail": "Mails para pedir inclusión donde ya te citan otras páginas.",
    },
]


def human_brand_name(raw: str) -> str:
    """Nombre de marca para el cliente: nunca una URL cruda."""
    s = (raw or "").strip()
    if not s:
        return "tu marca"
    looks_url = "://" in s or s.startswith("www.") or re.match(r"^[a-z0-9.-]+\.[a-z]{2,}(/.*)?$", s, re.I)
    if looks_url:
        host = s
        try:
            parsed = urlparse(s if "://" in s else f"https://{s}")
            host = (parsed.hostname or s).replace("www.", "")
        except Exception:
            host = s.replace("https://", "").replace("http://", "").replace("www.", "").split("/")[0]
        base = (host.split(".")[0] or host).strip()
        if not base:
            return "tu marca"
        return base[:1].upper() + base[1:]
    return s[:200]


def build_mail1_subject(brand_name: str) -> str:
    name = human_brand_name(brand_name)
    return f"Tu piloto automático ya puede arrancar · {name}"


def _plain_finding_title(title: str) -> str:
    t = str(title or "").strip()
    replacements = (
        (r"\bllms\.txt\b", "guía corta para las IA"),
        (r"Bing Webmaster Tools", "buscador de Microsoft"),
        (r"Google Search Console", "buscador de Google"),
        (r"\bGA4\b", "medición de visitas"),
        (r"\bGSC\b", "buscador de Google"),
        (r"\bschema\b", "ficha estructurada"),
        (r"\bFAQ\b", "preguntas frecuentes"),
        (r"\bJSON-LD\b", "datos claros para las IA"),
        (r"\bTTFB\b", "velocidad de carga"),
        (r"\bHSTS\b", "seguridad HTTPS"),
        (r"\bSEO\b", "visibilidad en buscadores"),
        (r"\bGEO\b", "visibilidad en IA"),
        (r"msvalidate\.01", "código de verificación"),
        (r"BingSiteAuth\.xml", "archivo de verificación"),
    )
    out = t
    for pattern, repl in replacements:
        out = re.sub(pattern, repl, out, flags=re.I)
    return out


LLMS_GUIDE_URL = "https://crecerank.com/pagina-de-instrucciones-para-ia/"


def _is_llms_finding(finding: Dict[str, Any]) -> bool:
    cid = str(finding.get("id") or "").strip().lower()
    title = str(finding.get("title") or "").lower()
    body = str(finding.get("result") or "").lower()
    if cid in ("llms_txt", "llm_txt", "audit_llms"):
        return True
    return (
        "llms.txt" in title
        or "llm.txt" in title
        or "guía corta para las ia" in title
        or "guia corta para las ia" in title
        or "llms.txt" in body
        or LLMS_GUIDE_URL in str(finding.get("result") or "")
    )


def _plain_finding_body(text: str) -> str:
    body = str(text or "").strip()
    replacements = (
        (r"\bllms\.txt\b", "una guía corta para las IA"),
        (r"\bschema\b", "ficha estructurada"),
        (r"\bJSON-LD\b", "datos claros para las IA"),
        (r"\bFAQPage\b", "preguntas frecuentes"),
        (r"\bTTFB\b", "tiempo de respuesta"),
        (r"\bHSTS\b", "protección HTTPS"),
        (r"\bcrawler\b", "lector automático"),
        (r"\bGEO\b", "visibilidad en IA"),
        (r"\bSEO\b", "visibilidad en buscadores"),
    )
    out = body
    for pattern, repl in replacements:
        out = re.sub(pattern, repl, out, flags=re.I)
    return out


def _finding_result_html(finding: Dict[str, Any]) -> str:
    """Cuerpo del hallazgo; para la guía corta, suma lectura recomendada con enlace."""
    raw = _plain_finding_body(str(finding.get("result") or ""))
    # Quitamos la URL cruda del texto si la vamos a mostrar como enlace.
    raw = raw.replace(LLMS_GUIDE_URL, "").replace("Lectura recomendada:", "").strip(" .")
    body = html_lib.escape(raw[:420])
    if not _is_llms_finding(finding):
        return body
    href = html_lib.escape(LLMS_GUIDE_URL, quote=True)
    return (
        f"{body}. Lectura recomendada: "
        f'<a href="{href}" style="color:#126f5c;text-decoration:underline;" target="_blank" rel="noopener noreferrer">'
        "cómo armar la página de instrucciones para IA"
        "</a>"
    )


def build_mail1_inner_html(
    *,
    brand_name: str,
    connections: Dict[str, Any],
    audit: Dict[str, Any],
    upcoming: Optional[Sequence[Dict[str, str]]] = None,
) -> str:
    name = html_lib.escape(human_brand_name(brand_name))
    overall = int(audit.get("overall") or 0)
    rating = html_lib.escape(str(audit.get("rating") or "").strip())
    onpage = int(audit.get("onpage_overall") or 0)
    vis_score = int(audit.get("visibility_score") or 0)
    gsc_score = int(audit.get("gsc_score") or 0)

    conn_rows = [
        ("Sitio web", "Conectado" if connections.get("web") else "Falta"),
        ("Google Analytics", "Conectado" if connections.get("ga4") else "Falta"),
        ("Search Console", "Conectado" if connections.get("gsc") else "Falta"),
    ]
    conn_html = "".join(
        f"<tr>"
        f'<td style="padding:8px 0;font-size:14px;color:{_INK};text-align:left;font-family:{_FONT};">{html_lib.escape(label)}</td>'
        f'<td style="padding:8px 0;font-size:14px;font-weight:700;color:{_MID};text-align:right;font-family:{_FONT};">{html_lib.escape(status)}</td>'
        f"</tr>"
        for label, status in conn_rows
    )

    score_bullets = (
        f'<ul style="margin:0 0 10px 0;padding:0 0 0 18px;text-align:left;">'
        f'<li style="margin:0 0 6px 0;font-size:14px;line-height:1.45;color:{_DEEP};font-family:{_FONT};">'
        f"<strong>Sitio:</strong> {onpage}/100</li>"
        f'<li style="margin:0 0 6px 0;font-size:14px;line-height:1.45;color:{_DEEP};font-family:{_FONT};">'
        f"<strong>Visibilidad en IA:</strong> {vis_score}/100</li>"
        f'<li style="margin:0 0 6px 0;font-size:14px;line-height:1.45;color:{_DEEP};font-family:{_FONT};">'
        f"<strong>Impresiones de Google IA:</strong> {gsc_score}/100</li>"
        f"</ul>"
        f'<p style="margin:0 0 10px 0;font-size:14px;line-height:1.45;color:{_DEEP};font-family:{_FONT};">'
        "El puntaje final combina esas tres lecturas."
        "</p>"
        f'<p style="margin:0;font-size:13px;line-height:1.5;color:{_MUTED};font-family:{_FONT};">'
        "<strong style=\"color:#023635;\">De dónde sale:</strong> revisamos tu sitio "
        "(cómo lo leen las IA), medimos en CreceRank cuántas veces aparece tu marca en respuestas de IA, "
        "y sumamos las impresiones de Search Console (incluye respuestas con IA de Google)."
        "</p>"
    )

    findings = list(audit.get("findings") or [])[:5]
    if findings:
        findings_html = "".join(
            f'<li style="margin:0 0 8px 0;font-size:14px;line-height:1.45;color:{_MUTED};text-align:left;font-family:{_FONT};">'
            f"<strong style=\"color:{_INK};\">{html_lib.escape(_plain_finding_title(str(f.get('title') or '')))}</strong>"
            f" — {_finding_result_html(f)}"
            f"</li>"
            for f in findings
        )
        findings_block = (
            f'<p style="margin:18px 0 8px 0;font-size:12px;font-weight:700;letter-spacing:0.06em;'
            f'text-transform:uppercase;color:{_MUTED};text-align:left;font-family:{_FONT};">Prioridades de la auditoría</p>'
            f'<ul style="margin:0;padding:0 0 0 18px;text-align:left;">{findings_html}</ul>'
        )
    else:
        findings_block = ""

    upcoming_rows = list(upcoming or MAIL1_UPCOMING)
    upcoming_html = "".join(
        f'<div style="margin:0 0 10px 0;padding:12px;border-radius:12px;background:{_PANEL};'
        f'border:1px solid {_LINE};text-align:left;">'
        f'<p style="margin:0 0 4px 0;font-size:14px;font-weight:700;color:{_INK};font-family:{_FONT};">'
        f"{html_lib.escape(row.get('title') or '')}</p>"
        f'<p style="margin:0;font-size:13px;line-height:1.45;color:{_MUTED};font-family:{_FONT};">'
        f"{html_lib.escape(row.get('detail') or '')}</p>"
        f"</div>"
        for row in upcoming_rows
    )

    rating_bit = f" · {rating}" if rating else ""

    return f"""
<p style="margin:0 0 6px 0;font-size:11px;font-weight:700;letter-spacing:0.12em;text-transform:uppercase;
  color:{_MUTED};font-family:{_FONT};text-align:center;">
  Piloto automático · primer correo
</p>
<h1 style="margin:0 0 10px 0;font-size:22px;line-height:1.25;font-weight:800;color:{_INK};
  font-family:{_FONT};text-align:center;letter-spacing:-0.02em;">
  {name}: ya estás listo para el piloto
</h1>
<p style="margin:0 0 18px 0;font-size:15px;line-height:1.55;color:{_INK};
  font-family:{_FONT};text-align:center;">
  Las conexiones de <strong>{name}</strong> están listas (sitio, Google Analytics y Search Console).
  A partir de ahora te vamos a mandar propuestas del piloto automático: revisa cada mail y acepta o rechaza con un clic.
</p>

<p style="margin:0 0 8px 0;font-size:12px;font-weight:700;letter-spacing:0.06em;
  text-transform:uppercase;color:{_MUTED};text-align:left;font-family:{_FONT};">Conexiones</p>
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:0 0 16px 0;">
  {conn_html}
</table>

<div style="margin:0 0 8px 0;padding:14px 16px;border-radius:14px;background:{_MINT_SOFT};border:1px solid {_LINE};text-align:left;">
  <p style="margin:0 0 10px 0;font-size:18px;font-weight:800;color:{_DEEP};font-family:{_FONT};">
    Auditoría de visibilidad en IA {overall}/100{rating_bit}
  </p>
  {score_bullets}
</div>
{findings_block}

<p style="margin:22px 0 10px 0;font-size:12px;font-weight:700;letter-spacing:0.06em;
  text-transform:uppercase;color:{_MUTED};text-align:left;font-family:{_FONT};">Próximos mails del piloto</p>
<p style="margin:0 0 12px 0;font-size:14px;line-height:1.5;color:{_MUTED};text-align:left;font-family:{_FONT};">
  Estate atento: cada propuesta llega por correo para que puedas aceptar o rechazar antes de aplicar nada.
</p>
{upcoming_html}
"""


def build_mail1_html(
    *,
    brand_name: str,
    connections: Dict[str, Any],
    audit: Dict[str, Any],
) -> str:
    from app.auth.email_resend import _crece_email_shell, _email_cta_button, append_email_utm, _email_app_url

    name = human_brand_name(brand_name)
    inner = build_mail1_inner_html(
        brand_name=name,
        connections=connections,
        audit=audit,
    )
    cta_url = append_email_utm(
        f"{_email_app_url().rstrip('/')}/dashboard",
        campaign="piloto_onboarding_ready",
        content="cta_dashboard",
    )
    inner = inner + _email_cta_button(cta_url, "Abrir CreceRank")
    preheader = (
        f"Conexiones OK · {int(audit.get('overall') or 0)}/100. "
        "Revisa los próximos mails del piloto para aceptar o rechazar."
    )
    html = _crece_email_shell(
        preheader=preheader,
        inner_html=inner,
        utm_campaign="piloto_onboarding_ready",
    )
    # Carga Geist (misma fuente que la app). Muchos clientes la respetan; el stack ya tiene fallback.
    font_link = (
        '<link rel="stylesheet" '
        'href="https://fonts.googleapis.com/css2?family=Geist:wght@400;600;700;800&display=swap" />'
    )
    if "<head>" in html and "fonts.googleapis.com/css2?family=Geist" not in html:
        html = html.replace("<head>", f"<head>\n  {font_link}", 1)
    return html
