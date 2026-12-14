"""
Envío de emails vía Resend API (https://resend.com).
Requiere RESEND_API_KEY y RESEND_FROM_EMAIL en .env.
Opcional: RESEND_FROM_NAME (nombre remitente) o RESEND_FROM_EMAIL="Nombre <correo@dominio>".
"""
import logging
from html import escape as html_escape
import os
from typing import Any, List, Mapping, Optional, Sequence
from urllib.parse import parse_qsl, quote, urlencode, urlparse, urlunparse

import httpx

from app.public_env import get_app_url
from app.auth.phone import whatsapp_url_for_e164

logger = logging.getLogger(__name__)


def _record_resend_if_tracking() -> None:
    try:
        from app.dashboard.scan_api_costs import record_resend_email_sent

        record_resend_email_sent(1)
    except Exception:
        pass

# Colores alineados con la marca (mint + zinc)
_EMAIL_BG = "#f4f4f5"
_EMAIL_CARD = "#ffffff"
_EMAIL_INK = "#18181b"
_EMAIL_MUTED = "#71717a"
_EMAIL_MINT = "#2afeb7"
_EMAIL_MINT_TEXT = "#0f172a"
_ZERO_VISIBILITY_VIDEO_URL = "https://www.youtube.com/watch?v=x3qiSPrITzw"

def _email_utm_source() -> str:
    return (os.getenv("EMAIL_UTM_SOURCE") or "crecerank_mail").strip() or "crecerank_mail"


def _email_utm_medium() -> str:
    return (os.getenv("EMAIL_UTM_MEDIUM") or "email").strip() or "email"


def append_email_utm(url: str, *, campaign: str, content: str) -> str:
    """
    Añade utm_source, utm_medium, utm_campaign y utm_content sin perder query existente.
    Solo aplica a http(s); deja mailto: y vacíos igual.
    """
    u = (url or "").strip()
    if not u or u.lower().startswith("mailto:"):
        return u
    try:
        parts = urlparse(u)
    except Exception:
        return u
    if parts.scheme not in ("http", "https"):
        return u
    q = dict(parse_qsl(parts.query, keep_blank_values=True))
    q["utm_source"] = _email_utm_source()
    q["utm_medium"] = _email_utm_medium()
    q["utm_campaign"] = campaign
    q["utm_content"] = content
    new_query = urlencode(sorted(q.items()), doseq=True)
    return urlunparse(parts._replace(query=new_query))


# Logo e iconos en el mismo origen que la app (p. ej. app.crecerank.com/email/…).
# Archivos en frontend/public/email/ → se sirven tras el build de Vite.
_DEFAULT_EMAIL_LOGO_PATH = "email/logo.png"

# (ruta relativa en /email, texto accesible, leyenda corta bajo el icono)
_SCAN_EMAIL_LLM_ICONS: tuple[tuple[str, str, str], ...] = (
    ("email/llm/chatgpt.png", "ChatGPT", "ChatGPT"),
    ("email/llm/google-ai-overview.png", "Google AI Overview", "AI Overview"),
    ("email/llm/gemini.png", "Gemini", "Gemini"),
)


# Los clientes de correo (Gmail, etc.) no pueden cargar localhost: las <img> salen del deploy público.
_PUBLIC_ASSET_FALLBACK = "https://app.crecerank.com"


def _is_unroutable_email_host(url: str) -> bool:
    """True si un cliente de correo externo no podría pedir ese origen (local / loopback)."""
    host = (urlparse(url or "").hostname or "").lower()
    if not host:
        return True
    if host in ("localhost", "127.0.0.1", "0.0.0.0", "::1") or host.endswith(".local"):
        return True
    return host.startswith("192.168.") or host.startswith("10.") or host.endswith(".localhost")


def _email_app_url() -> str:
    """Origen de CTAs del correo. Nunca localhost: Gmail no puede abrir la app local."""
    base = get_app_url().rstrip("/")
    if _is_unroutable_email_host(base):
        return _PUBLIC_ASSET_FALLBACK
    return base


def _email_asset_base_url() -> str:
    """Origen HTTPS para imágenes embebidas (idealmente el dominio verificado en Resend)."""
    override = (os.getenv("EMAIL_ASSET_BASE_URL") or "").strip().rstrip("/")
    if override and not _is_unroutable_email_host(override):
        return override
    return _email_app_url()


def _email_asset_url(relative_path: str) -> str:
    rel = (relative_path or "").lstrip("/")
    return f"{_email_asset_base_url()}/{rel}"


def _resolve_email_logo_url() -> str:
    """URL absoluta del logo para <img> en el correo (los clientes no cargan rutas relativas ni localhost)."""
    u = (os.getenv("EMAIL_LOGO_URL") or "").strip()
    if u and not _is_unroutable_email_host(u):
        return u
    return _email_asset_url(_DEFAULT_EMAIL_LOGO_PATH)


def _email_llm_visibility_strip_html() -> str:
    """Banda discreta: deja claro que la visibilidad cubre ChatGPT, Google AI Overview y Gemini."""
    cells = []
    for rel_path, alt, caption in _SCAN_EMAIL_LLM_ICONS:
        u = html_escape(_email_asset_url(rel_path), quote=True)
        a = html_escape(alt)
        c = html_escape(caption)
        cells.append(f"""
            <td align="center" style="padding:0 14px;vertical-align:top;">
              <table role="presentation" cellspacing="0" cellpadding="0" align="center"
                style="margin:0 auto 6px auto;border-collapse:collapse;">
                <tr>
                  <td align="center" valign="middle" width="44" height="44"
                    style="width:44px;height:44px;min-width:44px;min-height:44px;border-radius:12px;
                    background:#ffffff;border:1px solid #e5e7eb;box-shadow:0 1px 2px rgba(0,0,0,0.04);
                    text-align:center;vertical-align:middle;">
                    <img src="{u}" width="26" height="26" alt="{a}" title="{a}"
                      style="display:block;margin:0 auto;border:0;outline:none;text-decoration:none;" />
                  </td>
                </tr>
              </table>
              <span style="display:block;font-size:10px;font-weight:600;letter-spacing:0.03em;color:{_EMAIL_MUTED};
                font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;line-height:1.25;">
                {c}
              </span>
            </td>""")
    row = "".join(cells)
    return f"""
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:0 auto 20px auto;border-collapse:collapse;max-width:100%;">
  <tr>
    <td style="border-radius:14px;background:#fafafa;border:1px solid #ececee;padding:16px 10px 18px 10px;">
      <p style="margin:0 0 14px 0;text-align:center;font-size:10px;font-weight:700;letter-spacing:0.14em;text-transform:uppercase;color:#a1a1aa;
        font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
        Visibilidad en respuestas de
      </p>
      <table role="presentation" cellspacing="0" cellpadding="0" align="center" style="margin:0 auto;border-collapse:collapse;">
        <tr>
          {row}
        </tr>
      </table>
    </td>
  </tr>
</table>"""


def _crece_email_shell(*, preheader: str, inner_html: str, utm_campaign: str) -> str:
    """
    Layout común para correos transaccionales: fondo neutro, tarjeta centrada, logo, pie.
    Enlaces a la app llevan UTM (utm_campaign por correo; utm_content por ubicación del clic).
    """
    logo_url = html_escape(_resolve_email_logo_url(), quote=True)
    pre = html_escape((preheader or "").strip()[:220])
    home = _email_app_url().rstrip("/") + "/"
    logo_href = html_escape(append_email_utm(home, campaign=utm_campaign, content="logo"), quote=True)
    footer_href = html_escape(append_email_utm(home, campaign=utm_campaign, content="footer_home"), quote=True)
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>CreceRank</title>
</head>
<body style="margin:0;padding:0;background-color:{_EMAIL_BG};-webkit-text-size-adjust:100%;">
  <span style="display:none!important;visibility:hidden;opacity:0;color:transparent;height:0;width:0;mso-hide:all;">
    {pre}
  </span>
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:{_EMAIL_BG};padding:28px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:560px;border-collapse:collapse;margin:0 auto;">
          <tr>
            <td align="center" style="padding:0 0 20px 0;">
              <a href="{logo_href}" style="text-decoration:none;display:inline-block;">
                <img src="{logo_url}" width="220" alt="CreceRank"
                  style="display:block;border:0;outline:none;text-decoration:none;margin:0 auto;height:auto;max-height:52px;width:auto;max-width:240px;" />
              </a>
            </td>
          </tr>
          <tr>
            <td align="center" style="background:{_EMAIL_CARD};border-radius:18px;padding:32px 28px 28px 28px;
              box-shadow:0 2px 8px rgba(0,0,0,0.06);border:1px solid #e4e4e7;text-align:center;">
              {inner_html}
            </td>
          </tr>
          <tr>
            <td align="center" style="padding:22px 12px 8px 12px;font-size:12px;line-height:1.5;color:{_EMAIL_MUTED};text-align:center;">
              CreceRank · visibilidad de tu marca en las IA<br />
              <a href="{footer_href}" style="color:{_EMAIL_MUTED};text-decoration:underline;">
                Abrir la app
              </a>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""


SUPPORT_WHATSAPP_E164 = "59898579157"
_NO_BRAND_NUDGE_WA_CTA = "Si necesitas ayuda, escríbeme por WhatsApp"
_NO_BRAND_NUDGE_WA_TEXT = "Hola Seba, necesito ayuda para agregar la marca en CreceRank"


def support_whatsapp_url(*, text: str = "") -> str:
    base = whatsapp_url_for_e164("+" + SUPPORT_WHATSAPP_E164)
    msg = (text or "").strip()
    if not base or not msg:
        return base
    return f"{base}?text={quote(msg)}"


def _email_cta_button(
    href: str,
    label: str,
    *,
    secondary: bool = False,
    margin_top: str = "28px",
    icon_url: Optional[str] = None,
) -> str:
    h = html_escape(href, quote=True)
    if secondary:
        bg, color, border = "#f4f4f5", _EMAIL_INK, "1px solid #d4d4d8"
    else:
        bg, color, border = _EMAIL_MINT, _EMAIL_MINT_TEXT, "none"
    label_html = html_escape(label)
    if icon_url:
        icon = html_escape(icon_url, quote=True)
        inner = f"""<table role="presentation" cellspacing="0" cellpadding="0" align="center" style="border-collapse:collapse;margin:0 auto;">
          <tr>
            <td style="padding:0 10px 0 0;vertical-align:middle;line-height:0;">
              <img src="{icon}" width="22" height="22" alt="WhatsApp"
                style="display:block;border:0;outline:none;text-decoration:none;width:22px;height:22px;" />
            </td>
            <td style="vertical-align:middle;font-size:15px;font-weight:700;color:{color};
              font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
              {label_html}
            </td>
          </tr>
        </table>"""
    else:
        inner = label_html
    # Radio en td + <a> y border-collapse:separate: si solo está en el td, Gmail/WebKit dejan el borde rectangular.
    return f"""
<table role="presentation" cellspacing="0" cellpadding="0" align="center" style="margin:{margin_top} auto 0;border-collapse:separate;">
  <tr>
    <td align="center" bgcolor="{bg}" style="border-radius:14px;background-color:{bg};border:{border};overflow:hidden;">
      <a href="{h}" style="display:inline-block;padding:14px 22px;border-radius:14px;background-color:{bg};
        font-size:15px;font-weight:700;color:{color};text-decoration:none;
        font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
        {inner}
      </a>
    </td>
  </tr>
</table>"""


def _resend_from_header() -> str:
    """
    Resend acepta "Nombre visible <correo@dominio.com>".
    Si RESEND_FROM_EMAIL ya incluye <...>, se usa tal cual.
    Si no, se antepone RESEND_FROM_NAME (default Seba de Crecerank) para no mostrar solo la parte local del email.
    """
    raw = (os.getenv("RESEND_FROM_EMAIL") or "onboarding@resend.dev").strip()
    name_env = os.getenv("RESEND_FROM_NAME")
    if name_env is None:
        name = "Seba de Crecerank"
    else:
        name = name_env.strip()
    if "<" in raw and ">" in raw:
        return raw
    if name:
        safe_name = name.replace("<", "").replace(">", "").strip() or "Seba de Crecerank"
        return f"{safe_name} <{raw}>"
    return raw


def _mail_tags(template: str, *, operator: bool = False, **extra: object) -> List[dict]:
    tags: List[dict] = [{"name": "template", "value": template}]
    if operator:
        tags.append({"name": "audience", "value": "operator"})
    for k, v in extra.items():
        s = str(v or "").strip()
        if s:
            tags.append({"name": k, "value": s[:64]})
    return tags


def send_email(
    to: str,
    subject: str,
    html: str,
    text: Optional[str] = None,
    *,
    bcc: Optional[Sequence[str]] = None,
    from_header: Optional[str] = None,
    tags: Optional[Sequence[dict]] = None,
) -> bool:
    """
    Envía un email. Si no hay API key, solo loguea (dev).
    Opcional: bcc (lista), from_header (override del remitente; debe ser dominio verificado en Resend).
    tags: lista de {name, value} para filtrar en Resend / dashboard interno.
    """
    key = (os.getenv("RESEND_API_KEY") or "").strip()
    resolved_from = (from_header or "").strip() or _resend_from_header()
    if not key:
        logger.warning("RESEND_API_KEY no configurado; no se envía email a %s", to)
        return False
    try:
        bcc_list = [x.strip() for x in (bcc or []) if x and str(x).strip()]
        payload: dict = {
            "from": resolved_from,
            "to": [to],
            "subject": subject,
            "html": html,
            "text": text or "",
        }
        if bcc_list:
            payload["bcc"] = bcc_list
        if tags:
            payload["tags"] = list(tags)
        with httpx.Client(timeout=30.0) as client:
            r = client.post(
                "https://api.resend.com/emails",
                headers={
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            if r.status_code >= 400:
                logger.warning("Resend error %s: %s", r.status_code, r.text[:500])
                return False
            _record_resend_if_tracking()
            try:
                resend_id = str((r.json() or {}).get("id") or "").strip()
            except ValueError:
                resend_id = ""
            if resend_id:
                # Métricas (Actividad → Emails): fila por envío; el webhook de Resend completa entregado/abierto/clic.
                try:
                    from app.email_stats.service import record_sent

                    record_sent(resend_id, to=to, subject=subject, tags=tags)
                except Exception:
                    logger.debug("email_stats.record_sent falló", exc_info=True)
            return True
    except Exception as e:
        logger.exception("Resend send failed: %s", e)
        return False


def _scan_ready_is_secondary(prompt_set: Optional[str]) -> bool:
    return str(prompt_set or "").strip().lower() == "secondary"


def scan_ready_email_subject(
    *,
    success: bool,
    brand_name: Optional[str] = None,
    prompt_set: Optional[str] = None,
) -> str:
    """Asunto único por marca para que Gmail no agrupe varios análisis terminados a la vez."""
    brand = (brand_name or "").strip() or "tu marca"
    secondary = _scan_ready_is_secondary(prompt_set)
    if success:
        if secondary:
            return f"Análisis de prompts secundarios de {brand} en Crecerank terminado"
        return f"Análisis de {brand} en Crecerank terminado"
    if secondary:
        if brand_name and (brand_name or "").strip():
            return f"Análisis de prompts secundarios de {brand} en Crecerank: no se completó"
        return "Análisis de prompts secundarios en CreceRank: no se completó"
    if brand_name and (brand_name or "").strip():
        return f"Análisis de {brand} en Crecerank: no se completó"
    return "Análisis CreceRank: revisa los resultados"


def build_scan_ready_email(
    *,
    success: bool,
    visibility_pct: Optional[float] = None,
    error_message: Optional[str] = None,
    dashboard_url: str,
    brand_name: Optional[str] = None,
    total_prompts: Optional[int] = None,
    total_queries: Optional[int] = None,
    mentions_count: Optional[int] = None,
    audit_overall: Optional[int] = None,
    prompt_set: Optional[str] = None,
) -> tuple[str, str, str]:
    """Asunto, HTML y texto plano del aviso post-análisis (idéntico a lo que envía Resend)."""
    if success:
        pct = visibility_pct if visibility_pct is not None else "—"
        if isinstance(pct, float):
            pct = round(pct, 1)
        utm_c = "scan_ready_success"
        dash = (dashboard_url or "").strip()
        dash_cta = append_email_utm(dash, campaign=utm_c, content="cta_dashboard")
        dash_plain = append_email_utm(dash, campaign=utm_c, content="link_dashboard")
        href_dash_attr = html_escape(dash_plain, quote=True)
        href_dash_text = html_escape(dash_plain, quote=False)
        brand = (brand_name or "").strip() or "tu marca"
        brand_h = html_escape(brand)
        secondary = _scan_ready_is_secondary(prompt_set)
        ready_kicker = "Prompts secundarios" if secondary else "Análisis listo"
        ready_title = (
            "Tu análisis de prompts secundarios terminó" if secondary else "Tu análisis terminó"
        )
        ready_lead = (
            f"Ya puedes ver la visibilidad de <strong>{brand_h}</strong> con los prompts secundarios en el dashboard."
            if secondary
            else f"Ya puedes ver la visibilidad de <strong>{brand_h}</strong> en el dashboard."
        )

        extra_rows: list[str] = []
        if total_prompts is not None and total_prompts >= 0:
            extra_rows.append(f"<strong>Prompts analizados:</strong> {int(total_prompts)}")
        mc = mentions_count
        tq = total_queries
        if mc is None and tq is not None and visibility_pct is not None:
            try:
                mc = int(round(float(visibility_pct) / 100.0 * int(tq)))
            except (TypeError, ValueError):
                mc = None
        if mc is not None and tq is not None and tq > 0:
            extra_rows.append(
                f"<strong>Apariciones de marca:</strong> {int(mc)} de {int(tq)} respuestas revisadas"
            )
        elif mc is not None:
            extra_rows.append(f"<strong>Apariciones de marca:</strong> {int(mc)}")
        if audit_overall is not None:
            extra_rows.append(f"<strong>Auditoría GEO:</strong> {int(audit_overall)}/100")
        is_zero_visibility = False
        try:
            is_zero_visibility = visibility_pct is not None and float(visibility_pct) <= 0
        except (TypeError, ValueError):
            is_zero_visibility = False

        extras_html = ""
        if extra_rows:
            rows = "".join(
                f"""<tr>
                  <td style="padding:10px 0;border-bottom:1px solid #f4f4f5;font-size:14px;color:{_EMAIL_INK};
                    font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
                    {row}
                  </td>
                </tr>"""
                for row in extra_rows
            )
            extras_html = f"""
            <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:0 auto 8px auto;border-collapse:collapse;">
              {rows}
            </table>"""
        zero_video_html = ""
        zero_video_plain = ""
        if is_zero_visibility:
            video_url = append_email_utm(
                _ZERO_VISIBILITY_VIDEO_URL,
                campaign=utm_c,
                content="zero_visibility_video",
            )
            href_video_attr = html_escape(video_url, quote=True)
            href_video_text = html_escape(video_url, quote=False)
            thumb_url = "https://img.youtube.com/vi/x3qiSPrITzw/hqdefault.jpg"
            thumb_attr = html_escape(thumb_url, quote=True)
            zero_video_html = f"""
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:8px auto 0 auto;border-collapse:collapse;">
  <tr>
    <td align="center" style="border-radius:12px;background:#eff6ff;border:1px solid #bfdbfe;padding:14px 16px;">
      <p style="margin:0 0 8px 0;font-size:13px;line-height:1.5;color:#1e3a8a;
        font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
        Tu análisis terminó con visibilidad 0%. Mira este video para mejorarlo:
      </p>
      <a href="{href_video_attr}" style="display:inline-block;text-decoration:none;margin:2px 0 10px 0;">
        <img
          src="{thumb_attr}"
          alt="Video: cómo mejorar visibilidad IA"
          width="480"
          style="display:block;width:100%;max-width:480px;height:auto;border-radius:10px;border:1px solid #93c5fd;"
        />
      </a>
      <p style="margin:0 0 6px 0;font-size:12px;line-height:1.4;color:#1e3a8a;
        font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
        Toca la imagen para ver el video
      </p>
      <a href="{href_video_attr}" style="color:#1d4ed8;word-break:break-all;font-size:13px;
        font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
        {href_video_text}
      </a>
    </td>
  </tr>
</table>"""
            zero_video_plain = video_url

        inner = f"""
<p style="margin:0 0 6px 0;font-size:11px;font-weight:700;letter-spacing:0.12em;text-transform:uppercase;
  color:{_EMAIL_MUTED};font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  {ready_kicker}
</p>
<h1 style="margin:0 0 8px 0;font-size:22px;line-height:1.25;font-weight:800;color:{_EMAIL_INK};
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  {ready_title}
</h1>
<p style="margin:0 0 20px 0;font-size:15px;line-height:1.55;color:{_EMAIL_INK};
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  {ready_lead}
</p>
{_email_llm_visibility_strip_html()}
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:0 auto 20px auto;border-collapse:collapse;">
  <tr>
    <td align="center" style="border-radius:14px;background:#ecfdf5;
      border:1px solid #bbf7d0;padding:18px 22px;text-align:center;">
      <p style="margin:0 0 4px 0;font-size:12px;font-weight:600;color:{_EMAIL_MUTED};
        font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
        Visibilidad general
      </p>
      <p style="margin:0;font-size:36px;font-weight:800;letter-spacing:-0.02em;color:#047857;line-height:1;
        font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
        {pct}<span style="font-size:20px;font-weight:700;">%</span>
      </p>
    </td>
  </tr>
</table>
{extras_html}
{zero_video_html}
{_email_cta_button(dash_cta, "Abrir dashboard")}
<p style="margin:24px 0 0 0;font-size:13px;line-height:1.5;color:{_EMAIL_MUTED};
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  Si el botón no funciona, copia este enlace en el navegador:<br />
  <a href="{href_dash_attr}" style="color:#0d9488;word-break:break-all;">{href_dash_text}</a>
</p>"""
        preheader = (
            f"Prompts secundarios · Visibilidad {pct}% · {brand}"
            if secondary
            else f"Visibilidad {pct}% · {brand}"
        )
        html_body = _crece_email_shell(preheader=preheader, inner_html=inner, utm_campaign=utm_c)

        lines_txt = [
            (
                f"Tu análisis de prompts secundarios de {brand} en CreceRank terminó."
                if secondary
                else f"Tu análisis de visibilidad de {brand} en CreceRank terminó."
            ),
            "Visibilidad medida en respuestas de ChatGPT, Google AI Overview y Gemini.",
            f"Visibilidad: {pct}%",
        ]
        if total_prompts is not None and total_prompts >= 0:
            lines_txt.append(f"Prompts analizados: {int(total_prompts)}")
        if mc is not None and tq is not None and tq > 0:
            lines_txt.append(f"Apariciones de marca: {int(mc)} de {int(tq)} respuestas revisadas")
        elif mc is not None:
            lines_txt.append(f"Apariciones de marca: {int(mc)}")
        if audit_overall is not None:
            lines_txt.append(f"Auditoría GEO: {int(audit_overall)}/100")
        if zero_video_plain:
            lines_txt.append("Visibilidad 0%: mira este video para mejorar el resultado:")
            lines_txt.append(zero_video_plain)
        lines_txt.append(f"Abre el dashboard: {dash_plain}")
        text = "\n".join(lines_txt)

        return (
            scan_ready_email_subject(success=True, brand_name=brand_name, prompt_set=prompt_set),
            html_body,
            text,
        )
    else:
        err_plain = (error_message or "Hubo un error al ejecutar el análisis.")[:800]
        err = html_escape(err_plain)
        secondary = _scan_ready_is_secondary(prompt_set)
        fail_title = (
            "El análisis de prompts secundarios no se completó"
            if secondary
            else "El análisis no se completó"
        )
        fail_lead = (
            "Hubo un problema al ejecutar el análisis de prompts secundarios en CreceRank. Puedes reintentar desde el dashboard."
            if secondary
            else "Hubo un problema al ejecutar el análisis en CreceRank. Puedes reintentar desde el dashboard."
        )
        utm_c = "scan_ready_error"
        dash = (dashboard_url or "").strip()
        dash_cta = append_email_utm(dash, campaign=utm_c, content="cta_dashboard")
        dash_plain = append_email_utm(dash, campaign=utm_c, content="link_dashboard")
        href_dash_attr = html_escape(dash_plain, quote=True)
        href_dash_text = html_escape(dash_plain, quote=False)
        inner_fail = f"""
<p style="margin:0 0 6px 0;font-size:11px;font-weight:700;letter-spacing:0.12em;text-transform:uppercase;
  color:#b45309;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  Revisa tu cuenta
</p>
<h1 style="margin:0 0 8px 0;font-size:22px;line-height:1.25;font-weight:800;color:{_EMAIL_INK};
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  {fail_title}
</h1>
<p style="margin:0 0 18px 0;font-size:15px;line-height:1.55;color:{_EMAIL_INK};
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  {fail_lead}
</p>
{_email_llm_visibility_strip_html()}
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:0 auto 20px auto;border-collapse:collapse;">
  <tr>
    <td align="center" style="border-radius:12px;background:#fff7ed;border:1px solid #fed7aa;padding:14px 16px;
      font-size:14px;line-height:1.5;color:#9a3412;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
      <strong>Detalle:</strong> {err}
    </td>
  </tr>
</table>
{_email_cta_button(dash_cta, "Ir al dashboard")}
<p style="margin:24px 0 0 0;font-size:13px;line-height:1.5;color:{_EMAIL_MUTED};
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  Enlace directo:<br />
  <a href="{href_dash_attr}" style="color:#0d9488;word-break:break-all;">{href_dash_text}</a>
</p>"""
        html_body = _crece_email_shell(
            preheader=(
                "El análisis de prompts secundarios en CreceRank finalizó con un error."
                if secondary
                else "El análisis en CreceRank finalizó con un error."
            ),
            inner_html=inner_fail,
            utm_campaign=utm_c,
        )
        text = (
            (
                "Análisis de prompts secundarios con error en CreceRank. "
                if secondary
                else "Análisis con error en CreceRank. "
            )
            + "Los análisis miden visibilidad en ChatGPT, Google AI Overview y Gemini.\n"
            f"Detalle: {err_plain}\n{dash_plain}"
        )
        return (
            scan_ready_email_subject(success=False, brand_name=brand_name, prompt_set=prompt_set),
            html_body,
            text,
        )


def send_scan_ready_email(
    to_email: str,
    *,
    success: bool,
    visibility_pct: Optional[float] = None,
    error_message: Optional[str] = None,
    dashboard_url: str,
    brand_name: Optional[str] = None,
    total_prompts: Optional[int] = None,
    total_queries: Optional[int] = None,
    mentions_count: Optional[int] = None,
    audit_overall: Optional[int] = None,
    prompt_set: Optional[str] = None,
) -> bool:
    """Aviso post-análisis (éxito o fallo)."""
    subj, html_body, text = build_scan_ready_email(
        success=success,
        visibility_pct=visibility_pct,
        error_message=error_message,
        dashboard_url=dashboard_url,
        brand_name=brand_name,
        total_prompts=total_prompts,
        total_queries=total_queries,
        mentions_count=mentions_count,
        audit_overall=audit_overall,
        prompt_set=prompt_set,
    )
    return send_email(
        to_email,
        subj,
        html_body,
        text=text,
        tags=_mail_tags("scan_ready_success" if success else "scan_ready_error"),
    )


FIRST_ANALYSIS_WHATSAPP_NOTIFY_DEFAULT_EMAIL = "admin@example.com"


def _visibility_pct_label(vis: Any) -> str:
    if isinstance(vis, bool) or vis is None:
        return "—"
    try:
        return f"{round(float(vis), 1)}%"
    except (TypeError, ValueError):
        return str(vis)


def _first_analysis_prompt_blocks(
    prompt_rows: Optional[Sequence[Mapping[str, Any]]],
) -> tuple[str, str]:
    """HTML y texto plano: cada prompt del análisis con su visibilidad."""
    rows: list[tuple[str, Any]] = []
    for raw in prompt_rows or []:
        if not isinstance(raw, Mapping):
            continue
        text = str(raw.get("text") or "").strip()
        if not text:
            continue
        rows.append((text, raw.get("visibility_pct")))
    if not rows:
        return "", ""
    html_items: list[str] = []
    plain_items: list[str] = []
    for text, vis in rows:
        vis_label = _visibility_pct_label(vis)
        html_items.append(
            "<tr>"
            '<td style="padding:8px 12px 8px 0;vertical-align:top;color:#18181b;">'
            f"{html_escape(text)}</td>"
            '<td style="padding:8px 0;vertical-align:top;white-space:nowrap;font-weight:700;text-align:right;">'
            f"{html_escape(vis_label)}</td>"
            "</tr>"
        )
        plain_items.append(f"- {text}: {vis_label}")
    html = (
        '<p style="margin:16px 0 8px 0;"><strong>Visibilidad por prompt</strong></p>'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
        'style="border-collapse:collapse;">'
        + "".join(html_items)
        + "</table>"
    )
    plain = "Visibilidad por prompt:\n" + "\n".join(plain_items)
    return html, plain


def notify_admin_first_analysis_whatsapp(
    *,
    user_email: str,
    user_name: Optional[str],
    phone_e164: str,
    brand_name: str,
    brand_url: str,
    scan_id: str,
    visibility_pct: Optional[float] = None,
    signup_channel: Optional[str] = None,
    signup_utm_source: Optional[str] = None,
    prompt_rows: Optional[Sequence[Mapping[str, Any]]] = None,
) -> bool:
    """
    Aviso al operador: usuario nuevo completó su primer análisis y dejó celular.
    FIRST_ANALYSIS_WHATSAPP_NOTIFY_EMAIL en .env; vacío explícito = no enviar.
    """
    raw = os.getenv("FIRST_ANALYSIS_WHATSAPP_NOTIFY_EMAIL")
    if raw is not None and not str(raw).strip():
        return False
    to_addr = (raw.strip() if raw else "") or FIRST_ANALYSIS_WHATSAPP_NOTIFY_DEFAULT_EMAIL
    if not to_addr:
        return False

    ue = html_escape((user_email or "").strip() or "—")
    un = html_escape((user_name or "").strip() or "—")
    ph = html_escape((phone_e164 or "").strip() or "—")
    bn = html_escape(brand_name or "—")
    bu = html_escape(brand_url or "—")
    sid = html_escape(scan_id or "—")
    ch = html_escape((signup_channel or "").strip() or "—")
    utm = html_escape((signup_utm_source or "").strip() or "—")
    vis_str = _visibility_pct_label(visibility_pct)
    prompts_html, prompts_plain = _first_analysis_prompt_blocks(prompt_rows)

    wa_url = whatsapp_url_for_e164(phone_e164)
    wa_href = html_escape(wa_url, quote=True) if wa_url else ""
    subj = f"[CreceRank] Primer análisis — {(user_name or user_email or '').strip() or 'usuario nuevo'}"
    wa_btn = ""
    if wa_href:
        wa_btn = f"""
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:16px 0 0 0;border-collapse:collapse;">
  <tr>
    <td align="center">
      <a href="{wa_href}" style="display:inline-block;background:#25D366;color:#ffffff;font-weight:700;
        font-size:15px;line-height:1;padding:14px 28px;border-radius:10px;text-decoration:none;
        font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
        Escribir por WhatsApp
      </a>
    </td>
  </tr>
</table>"""
    html_body = f"""
    <p>Un usuario completó su <strong>primer análisis</strong> y dejó número de celular.</p>
    <ul>
      <li><strong>Usuario:</strong> {ue}</li>
      <li><strong>Nombre:</strong> {un}</li>
      <li><strong>Celular:</strong> {ph}</li>
      <li><strong>Marca:</strong> {bn}</li>
      <li><strong>URL:</strong> {bu}</li>
      <li><strong>Fuente registro:</strong> {ch}</li>
      <li><strong>utm_source:</strong> {utm}</li>
      <li><strong>Visibilidad general:</strong> {html_escape(vis_str)}</li>
      <li><strong>scan_id:</strong> {sid}</li>
    </ul>
    {prompts_html}
    {wa_btn}
    """
    plain = (
        f"Primer análisis CreceRank. Usuario: {user_email}. Nombre: {user_name or '—'}. "
        f"Celular: {phone_e164}. Marca: {brand_name}. URL: {brand_url}. "
        f"Fuente registro: {signup_channel or '—'}. utm_source: {signup_utm_source or '—'}. "
        f"Visibilidad general: {vis_str}. scan_id={scan_id}. WhatsApp: {wa_url or '—'}"
    )
    if prompts_plain:
        plain = f"{plain}\n{prompts_plain}"
    return send_email(
        to_addr,
        subj,
        html_body,
        text=plain,
        tags=_mail_tags("admin_first_analysis", operator=True),
    )


ZERO_VISIBILITY_ALERT_TO = "admin@example.com"


def send_zero_visibility_admin_alert(
    *,
    user_email: str,
    brand_name: str,
    brand_url: str,
    scan_id: str,
    variations: Optional[Sequence[str]] = None,
) -> bool:
    """
    Aviso interno: un usuario terminó un análisis con visibilidad 0% (posible error en variaciones o prompts).
    """
    to_addr = (os.getenv("ZERO_VISIBILITY_ALERT_EMAIL") or ZERO_VISIBILITY_ALERT_TO).strip()
    if not to_addr:
        return False
    ue = html_escape(user_email or "")
    bn = html_escape(brand_name or "—")
    bu = html_escape(brand_url or "—")
    sid = html_escape(scan_id or "")
    vars_plain = ", ".join(str(v) for v in (variations or [])[:25]) if variations else "(ninguna)"
    vars_h = html_escape(vars_plain[:2000])
    subj = f"[CreceRank] Visibilidad 0% — {brand_name or user_email}"
    html_body = f"""
    <p>Un análisis finalizó con <strong>visibilidad general 0%</strong>.</p>
    <ul>
      <li><strong>Usuario:</strong> {ue}</li>
      <li><strong>Marca (nombre):</strong> {bn}</li>
      <li><strong>URL marca:</strong> {bu}</li>
      <li><strong>scan_id:</strong> {sid}</li>
      <li><strong>Variaciones configuradas:</strong> {vars_h}</li>
    </ul>
    <p>Suele indicar variaciones de marca o prompts mal alineados con cómo el LLM nombra la marca.</p>
    """
    text = (
        f"Visibilidad 0%. Usuario: {user_email}. Marca: {brand_name}. URL: {brand_url}. "
        f"scan_id={scan_id}. Variaciones: {vars_plain}"
    )
    return send_email(
        to_addr,
        subj,
        html_body,
        text=text,
        tags=_mail_tags("admin_zero_visibility", operator=True),
    )


DIGEST_UNREACHABLE_ALERT_TO = "admin@example.com"


def send_digest_site_unreachable_alert(
    *,
    brand_name: str,
    brand_url: str,
    brand_id: str,
    run_id: str,
    home_status: int,
    reason: str,
    owner_email: str = "",
    intended_to: str = "",
    dfs_error: str = "",
) -> bool:
    """
    Aviso interno: el digest GEO no pudo leer la home (timeout, captcha/WAF, 403…).
    Ya se reintentó con DataForSEO Instant Pages. No se mandan los correos al cliente.
    """
    raw = os.getenv("GEO_DIGEST_UNREACHABLE_ALERT_EMAIL")
    if raw is not None and not str(raw).strip():
        return False
    to_addr = (raw.strip() if raw else "") or DIGEST_UNREACHABLE_ALERT_TO
    if not to_addr:
        return False
    bn = html_escape(brand_name or "—")
    bu = html_escape(brand_url or "—")
    bid = html_escape(brand_id or "")
    rid = html_escape(run_id or "")
    st = html_escape(str(home_status if home_status is not None else "sin respuesta"))
    why = html_escape(reason or "home no usable")
    owner = html_escape(owner_email or "—")
    intended = html_escape(intended_to or "—")
    dfs = html_escape(dfs_error or "sin detalle")
    admin_url = html_escape(f"{get_app_url().rstrip('/')}/admin/testing/geo-digest")
    subj = f"[CreceRank] Digest GEO: no se pudo acceder a {brand_name or brand_url or 'la marca'}"
    html_body = f"""
    <p>No se enviaron los correos del digest GEO: <strong>no pudimos acceder al sitio</strong> (los checks técnicos quedarían todos en “sin datos”).</p>
    <ul>
      <li><strong>Marca:</strong> {bn}</li>
      <li><strong>URL:</strong> {bu}</li>
      <li><strong>HTTP home (fetch directo):</strong> {st}</li>
      <li><strong>Motivo:</strong> {why}</li>
      <li><strong>DataForSEO Instant Pages:</strong> también falló ({dfs})</li>
      <li><strong>Dueño:</strong> {owner}</li>
      <li><strong>Destinatario previsto:</strong> {intended}</li>
      <li><strong>brand_id:</strong> {bid}</li>
      <li><strong>run_id:</strong> {rid}</li>
    </ul>
    <p>Revisá a mano si es captcha (SiteGround SG Captcha, Cloudflare) o si el sitio está caído. Admin: <a href="{admin_url}">{admin_url}</a></p>
    """
    text = (
        f"Digest GEO no enviado: sitio inaccesible. Marca: {brand_name}. URL: {brand_url}. "
        f"HTTP {home_status}. {reason}. DataForSEO también falló ({dfs_error or 'sin detalle'}). "
        f"Dueño: {owner_email}. run_id={run_id}. Admin: {get_app_url().rstrip('/')}/admin/testing/geo-digest"
    )
    return send_email(
        to_addr,
        subj,
        html_body,
        text=text,
        tags=_mail_tags("geo_digest_unreachable", operator=True, brand_id=brand_id),
    )


PURCHASE_NOTIFY_DEFAULT_EMAIL = "admin@example.com"

USER_BUG_REPORT_DEFAULT_EMAIL = "admin@example.com"


def notify_admin_piloto_action_choices(
    *,
    brand_id: str,
    brand_name: str,
    batch_id: str,
    mail_kind: str,
    actor_email: str,
    piloto_titles: list,
    self_titles: list,
) -> None:
    """Aviso al operador cuando el cliente elige piloto vs yo en Accionables GEO."""
    raw = os.getenv("PILOTO_ACTION_NOTIFY_EMAIL")
    if raw is not None and not str(raw).strip():
        return
    to_addr = (raw.strip() if raw else "") or PURCHASE_NOTIFY_DEFAULT_EMAIL
    if not to_addr:
        return
    bn = html_escape((brand_name or brand_id or "marca").strip() or "marca")
    ae = html_escape((actor_email or "").strip() or "—")
    mk = html_escape((mail_kind or "auditoria").strip() or "auditoria")
    bid = html_escape((batch_id or "").strip() or "—")
    piloto_lis = "".join(f"<li>{html_escape(str(t))}</li>" for t in (piloto_titles or [])[:40]) or "<li>—</li>"
    self_lis = "".join(f"<li>{html_escape(str(t))}</li>" for t in (self_titles or [])[:40]) or "<li>—</li>"
    subj = f"[CreceRank] Piloto: elección del cliente — {(brand_name or brand_id or '').strip() or 'marca'}"
    html_body = f"""
    <p>El cliente confirmó qué hace el <strong>piloto automático</strong> y qué hace él.</p>
    <ul>
      <li><strong>Marca:</strong> {bn} <code>{html_escape(brand_id or '')}</code></li>
      <li><strong>Cliente:</strong> {ae}</li>
      <li><strong>Tipo de mail:</strong> {mk}</li>
      <li><strong>Batch:</strong> {bid}</li>
    </ul>
    <p><strong>Que haga el piloto</strong></p>
    <ul>{piloto_lis}</ul>
    <p><strong>Lo hace el cliente</strong></p>
    <ul>{self_lis}</ul>
    <p><a href="https://app.crecerank.com/admin/piloto-automatico/mails">Abrir control de mails del piloto</a>
    para marcar cada acción como hecha o saltada.</p>
    """
    plain = (
        f"Piloto elección. Marca: {brand_name} ({brand_id}). Cliente: {actor_email}. "
        f"Piloto: {', '.join(map(str, piloto_titles or [])) or '—'}. "
        f"Cliente: {', '.join(map(str, self_titles or [])) or '—'}. "
        f"Control: https://app.crecerank.com/admin/piloto-automatico/mails"
    )
    send_email(
        to_addr,
        subj,
        html_body,
        text=plain,
        tags=_mail_tags("admin_piloto_choices", operator=True, brand_id=brand_id),
    )





def notify_operator_user_bug_report(
    *,
    user_email: str,
    user_id: str,
    user_name: Optional[str],
    plan_label: str,
    kind: str,
    message: str,
    stack: Optional[str],
    page_url: Optional[str],
    route: Optional[str],
    user_agent: Optional[str],
    api_path: Optional[str] = None,
    api_status: Optional[int] = None,
    component_stack: Optional[str] = None,
    real_actor_email: Optional[str] = None,
) -> bool:
    """
    Aviso al operador cuando un usuario autenticado choca con un error en el cliente (React, JS, etc.).

    USER_BUG_REPORT_EMAIL en .env; vacío explícito = no enviar (sigue el registro en audit_events).
    Por defecto: admin@example.com
    """
    raw = os.getenv("USER_BUG_REPORT_EMAIL")
    if raw is not None and not str(raw).strip():
        return False
    to_addr = (raw.strip() if raw else "") or USER_BUG_REPORT_DEFAULT_EMAIL
    if not to_addr:
        return False

    ue = html_escape((user_email or "").strip() or "—")
    uid = html_escape((user_id or "").strip() or "—")
    un = html_escape((user_name or "").strip() or "—")
    pl = html_escape((plan_label or "").strip() or "—")
    kd = html_escape((kind or "").strip() or "—")
    msg = html_escape((message or "").strip() or "—")
    st = html_escape((stack or "").strip()[:6000] or "—")
    pu = html_escape((page_url or "").strip() or "—")
    rt = html_escape((route or "").strip() or "—")
    ua = html_escape((user_agent or "").strip()[:800] or "—")
    apath = (api_path or "").strip()
    ap_esc = html_escape(apath) if apath else ""
    ast = api_status

    api_line = ""
    if apath or ast is not None:
        api_line = f"<li><strong>API:</strong> {ap_esc or '—'} &nbsp;·&nbsp; <strong>HTTP</strong> {ast}</li>"

    ra_raw = (real_actor_email or "").strip()
    imp_line = ""
    if ra_raw:
        ra = html_escape(ra_raw)
        imp_line = f"<li><strong>Sesión real (quien inició login):</strong> {ra}</li>"

    cs = ""
    if component_stack and str(component_stack).strip():
        cs = (
            "<p><strong>Component stack</strong></p><pre style=\"white-space:pre-wrap;font-size:11px;"
            "background:#fafafa;padding:12px;border-radius:8px;max-height:240px;overflow:auto\">"
            f"{html_escape(str(component_stack).strip()[:4000])}</pre>"
        )

    subj = f"[CreceRank] Error de usuario: {kind} — {(user_email or '').strip() or user_id}"
    html_body = f"""
    <p>Se registró un <strong>error en el navegador</strong> de un usuario autenticado.</p>
    <ul>
      <li><strong>Usuario (email):</strong> {ue}</li>
      <li><strong>user_id:</strong> {uid}</li>
      <li><strong>Nombre:</strong> {un}</li>
      <li><strong>Plan:</strong> {pl}</li>
      <li><strong>Tipo:</strong> {kd}</li>
      {imp_line}
      {api_line}
      <li><strong>URL:</strong> {pu}</li>
      <li><strong>Ruta:</strong> {rt}</li>
      <li><strong>User-Agent:</strong> {ua}</li>
    </ul>
    <p><strong>Mensaje</strong></p>
    <pre style="white-space:pre-wrap;font-size:12px;background:#fef2f2;padding:12px;border-radius:8px;">{msg}</pre>
    <p><strong>Stack</strong></p>
    <pre style="white-space:pre-wrap;font-size:11px;background:#fafafa;padding:12px;border-radius:8px;max-height:320px;overflow:auto">{st}</pre>
    {cs}
    """
    plain = (
        f"CreceRank error cliente. kind={kind}. user={user_email} id={user_id} plan={plan_label}. "
        f"url={page_url}. message={message[:500]}"
    )
    return send_email(
        to_addr,
        subj,
        html_body,
        text=plain,
        tags=_mail_tags("admin_bug_report", operator=True),
    )


PAYMENT_FAILED_NOTIFY_DEFAULT_EMAIL = PURCHASE_NOTIFY_DEFAULT_EMAIL


def notify_admin_payment_failed(
    *,
    customer_email: str,
    plan_code: str,
    source: str,
    checkout_id: Optional[str] = None,
    status: Optional[str] = None,
    detail: Optional[str] = None,
    checkout_url: Optional[str] = None,
    polar_dashboard_url: Optional[str] = None,
) -> None:
    """
    Aviso al operador cuando un checkout Polar no se completó (tarjeta rechazada, etc.).
    PAYMENT_FAILED_NOTIFY_EMAIL en .env; si está vacío, no se envía.
    Por defecto: mismo correo que PURCHASE_NOTIFY_EMAIL / admin@example.com.
    """
    raw = os.getenv("PAYMENT_FAILED_NOTIFY_EMAIL")
    if raw is not None and not str(raw).strip():
        return
    purchase_raw = (os.getenv("PURCHASE_NOTIFY_EMAIL") or "").strip()
    to_addr = (raw.strip() if raw else "") or purchase_raw or PAYMENT_FAILED_NOTIFY_DEFAULT_EMAIL
    if not to_addr:
        return
    ce = html_escape((customer_email or "").strip() or "—")
    pc = html_escape((plan_code or "").strip() or "—")
    src = html_escape((source or "").strip() or "—")
    cid = html_escape((checkout_id or "").strip() or "—")
    st = html_escape((status or "").strip() or "—")
    det = html_escape((detail or "").strip()[:1500] or "—")
    curl = (checkout_url or "").strip()
    durl = (polar_dashboard_url or "").strip()
    curl_h = html_escape(curl, quote=True) if curl else ""
    durl_h = html_escape(durl, quote=True) if durl else ""
    curl_t = html_escape(curl, quote=False) if curl else "—"
    durl_t = html_escape(durl, quote=False) if durl else "—"
    links_html = ""
    if curl_h or durl_h:
        links_html = "<p><strong>Enlaces</strong></p><ul>"
        if curl_h:
            links_html += (
                f'<li><strong>Sesión de checkout:</strong> '
                f'<a href="{curl_h}">{curl_t}</a></li>'
            )
        if durl_h:
            links_html += (
                f'<li><strong>Panel Polar (Sales → Checkouts):</strong> '
                f'<a href="{durl_h}">{durl_t}</a></li>'
            )
        links_html += "</ul>"
    subj = f"[CreceRank] Pago fallido: {plan_code} — {(customer_email or '').strip() or 'sin email'}"
    html_body = f"""
    <p>Un usuario <strong>no pudo completar el pago</strong> en Polar (checkout CreceRank).</p>
    <ul>
      <li><strong>Usuario (email):</strong> {ce}</li>
      <li><strong>Plan intentado:</strong> {pc}</li>
      <li><strong>Origen del aviso:</strong> {src}</li>
      <li><strong>Checkout ID:</strong> {cid}</li>
      <li><strong>Estado Polar:</strong> {st}</li>
      <li><strong>Detalle:</strong> {det}</li>
    </ul>
    {links_html}
    <p>Si un enlace no abre, busca el checkout ID en Polar → <strong>Sales → Checkouts</strong>.</p>
    """
    plain_lines = [
        f"Pago fallido CreceRank. Email: {customer_email}. Plan: {plan_code}.",
        f"Origen: {source}. checkout_id={checkout_id or '—'}. status={status or '—'}.",
        f"Detalle: {detail or '—'}",
    ]
    if curl:
        plain_lines.append(f"Checkout (sesión): {curl}")
    if durl:
        plain_lines.append(f"Panel Polar: {durl}")
    send_email(
        to_addr,
        subj,
        html_body,
        text="\n".join(plain_lines),
        tags=_mail_tags("admin_payment_failed", operator=True),
    )


def notify_admin_new_purchase(
    *,
    customer_email: str,
    plan_code: str,
    source: str,
    invoice_id: Optional[str] = None,
) -> None:
    """
    Aviso al operador cuando alguien contrata (Polar o flujo mock).
    PURCHASE_NOTIFY_EMAIL en .env; si está vacío, no se envía. Por defecto: admin@example.com.
    """
    raw = os.getenv("PURCHASE_NOTIFY_EMAIL")
    if raw is not None and not str(raw).strip():
        return
    to_addr = (raw.strip() if raw else "") or PURCHASE_NOTIFY_DEFAULT_EMAIL
    if not to_addr:
        return
    ce = html_escape((customer_email or "").strip() or "—")
    pc = html_escape((plan_code or "").strip() or "—")
    src = html_escape((source or "").strip() or "—")
    inv = html_escape((invoice_id or "").strip() or "—")
    subj = f"[CreceRank] Nueva compra: {plan_code} — {(customer_email or '').strip() or 'sin email'}"
    html_body = f"""
    <p>Se registró una <strong>nueva compra o suscripción</strong> en CreceRank.</p>
    <ul>
      <li><strong>Usuario (email):</strong> {ce}</li>
      <li><strong>Plan:</strong> {pc}</li>
      <li><strong>Origen:</strong> {src}</li>
      <li><strong>Factura / referencia:</strong> {inv}</li>
    </ul>
    """
    plain = (
        f"Nueva compra CreceRank. Email: {customer_email}. Plan: {plan_code}. "
        f"Origen: {source}. Ref: {invoice_id or '—'}"
    )
    send_email(
        to_addr,
        subj,
        html_body,
        text=plain,
        tags=_mail_tags("admin_purchase", operator=True),
    )


def build_signup_link_email(
    set_password_url: str,
    name: Optional[str] = None,
) -> tuple[str, str, str]:
    """
    Asunto, HTML y texto plano del enlace para definir contraseña (mismo shell visual que el aviso de análisis listo).
    """
    utm_c = "signup_magic_link"
    link = append_email_utm(
        (set_password_url or "").strip(),
        campaign=utm_c,
        content="cta_set_password",
    )
    link_plain = append_email_utm(
        (set_password_url or "").strip(),
        campaign=utm_c,
        content="link_set_password",
    )
    href_a = html_escape(link_plain, quote=True)
    href_t = html_escape(link_plain, quote=False)

    nm = (name or "").strip()
    salutation_html = f"Hola, {html_escape(nm)}" if nm else "Hola"

    inner = f"""
<p style="margin:0 0 6px 0;font-size:11px;font-weight:700;letter-spacing:0.12em;text-transform:uppercase;
  color:{_EMAIL_MUTED};font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  Cuenta nueva
</p>
<h1 style="margin:0 0 8px 0;font-size:22px;line-height:1.25;font-weight:800;color:{_EMAIL_INK};
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  Completa tu registro
</h1>
<p style="margin:0 0 20px 0;font-size:15px;line-height:1.55;color:{_EMAIL_INK};
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  <strong>{salutation_html}</strong><br /><br />
  Haz clic en el botón para crear tu cuenta en CreceRank y definir tu contraseña.
</p>
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:0 auto 20px auto;border-collapse:collapse;">
  <tr>
    <td align="center" style="border-radius:14px;background:#ecfdf5;
      border:1px solid #bbf7d0;padding:16px 20px;text-align:center;">
      <p style="margin:0 0 4px 0;font-size:12px;font-weight:600;color:{_EMAIL_MUTED};
        font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
        Próximo paso
      </p>
      <p style="margin:0;font-size:14px;line-height:1.5;color:{_EMAIL_INK};
        font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
        Elige una contraseña segura; la vas a usar para entrar a CreceRank.
      </p>
    </td>
  </tr>
</table>
{_email_cta_button(link, "Definir contraseña")}
<p style="margin:24px 0 0 0;font-size:13px;line-height:1.5;color:{_EMAIL_MUTED};
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  Si el botón no funciona, copia este enlace en el navegador:<br />
  <a href="{href_a}" style="color:#0d9488;word-break:break-all;">{href_t}</a>
</p>
<p style="margin:18px 0 0 0;font-size:12px;line-height:1.45;color:{_EMAIL_MUTED};
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  Si no solicitaste este correo, ignora este mensaje.
</p>"""
    preheader = "Define tu contraseña para entrar a CreceRank"
    html_body = _crece_email_shell(preheader=preheader, inner_html=inner, utm_campaign=utm_c)

    greet_plain = f"Hola, {nm}" if nm else "Hola"
    text = "\n".join(
        [
            "Completa tu registro en CreceRank.",
            "",
            greet_plain,
            "",
            "Haz clic para definir tu contraseña:",
            link_plain,
            "",
            "Si no solicitaste este correo, ignora este mensaje.",
        ]
    )
    return ("Completa tu registro en CreceRank", html_body, text)


def send_signup_link_email(to_email: str, set_password_url: str, name: Optional[str] = None) -> bool:
    """Email con enlace para completar registro (definir contraseña)."""
    subj, html, text = build_signup_link_email(set_password_url, name=name)
    return send_email(to_email, subj, html, text=text, tags=_mail_tags("signup_magic_link"))


def send_brand_share_invite_email(
    *,
    to_email: str,
    invite_url: str,
    brand_url: str,
    inviter_name: str,
    role_label: str,
) -> bool:
    """Invitación a colaborar en una marca (enlace con token)."""
    utm_c = "brand_share_invite"
    link = append_email_utm(invite_url, campaign=utm_c, content="accept_invite")
    brand_h = html_escape((brand_url or "").strip() or "una marca", quote=False)
    who = html_escape((inviter_name or "Un usuario").strip(), quote=False)
    role_h = html_escape(role_label, quote=False)
    inner = f"""<p style="margin:0 0 16px 0;font-size:15px;line-height:1.55;color:{_EMAIL_INK};
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
  <strong>{who}</strong> te invitó a acceder a <strong>{brand_h}</strong> en CreceRank como <strong>{role_h}</strong>.
</p>
<p style="margin:0 0 20px 0;font-size:14px;line-height:1.5;color:{_EMAIL_MUTED};
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
  Abre el enlace con tu cuenta de CreceRank (o crea una) para aceptar.
</p>
{_email_cta_button(link, "Aceptar invitación")}"""
    html_body = _crece_email_shell(
        preheader=f"Invitación a {brand_url or 'marca'} en CreceRank",
        inner_html=inner,
        utm_campaign=utm_c,
    )
    text = "\n".join(
        [
            f"{who} te invitó a {brand_url or 'una marca'} como {role_label}.",
            "",
            "Acepta la invitación:",
            link,
        ]
    )
    return send_email(
        to_email,
        "Invitación para ver tu marca en CreceRank",
        html_body,
        text=text,
        tags=_mail_tags("brand_share_invite"),
    )


def send_brand_share_accepted_owner_email(
    *,
    to_email: str,
    accepter_email: str,
    accepter_name: str,
    brand_url: str,
    role_label: str,
) -> bool:
    """Aviso al dueño cuando alguien acepta la invitación."""
    utm_c = "brand_share_accepted"
    base = (get_app_url() or "").strip().rstrip("/")
    dash = f"{base}/perfil" if base else "/perfil"
    link = append_email_utm(dash, campaign=utm_c, content="perfil")
    brand_h = html_escape((brand_url or "").strip() or "tu marca", quote=False)
    em_h = html_escape(accepter_email or "—", quote=False)
    nm = (accepter_name or "").strip()
    nm_h = html_escape(nm, quote=False) if nm else ""
    who_line = f"<strong>{nm_h}</strong> ({em_h})" if nm else f"<strong>{em_h}</strong>"
    role_h = html_escape(role_label, quote=False)
    inner = f"""<p style="margin:0 0 16px 0;font-size:15px;line-height:1.55;color:{_EMAIL_INK};
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
  {who_line} aceptó tu invitación para <strong>{brand_h}</strong> con rol <strong>{role_h}</strong>.
</p>
{_email_cta_button(link, "Ir a Perfil")}"""
    html_body = _crece_email_shell(
        preheader="Alguien aceptó tu invitación en CreceRank",
        inner_html=inner,
        utm_campaign=utm_c,
    )
    text = "\n".join(
        [
            f"{accepter_name or accepter_email} ({accepter_email}) aceptó acceso a {brand_url or 'tu marca'} como {role_label}.",
            "",
            f"Perfil: {link}",
        ]
    )
    return send_email(
        to_email,
        "Aceptaron tu invitación en CreceRank",
        html_body,
        text=text,
        tags=_mail_tags("brand_share_accepted"),
    )


KIND_NEVER_STARTED = "never_started"
KIND_SETUP_ABANDONED = "setup_abandoned"

_NO_BRAND_NUDGE_COPY = {
    KIND_NEVER_STARTED: {
        "eyebrow": "Cuenta creada",
        "subject": "Falta pegar la URL de tu sitio web",
        "preheader": "Hace falta una web publicada y funcionando para medir si ChatGPT te nombra.",
        "title": "Falta agregar tu marca",
        "next_label": "Qué falta",
        "next_body": "La URL de una web publicada y funcionando, y el país. Landing en construcción, Instagram o un PDF no sirven.",
        "cta": "Terminar de agregar marca",
        "body": (
            "Creaste la cuenta y todavía no arrancamos. El análisis necesita una web funcional: "
            "así vemos si ChatGPT, Gemini y Google AI Overviews te mencionan."
        ),
        "plain_lead": (
            "Creaste la cuenta y todavía no arrancamos. El análisis necesita una web funcional: "
            "así vemos si ChatGPT, Gemini y Google AI Overviews te mencionan."
        ),
    },
    KIND_SETUP_ABANDONED: {
        "eyebrow": "Marca a medias",
        "subject": "Te faltó un paso para el primer análisis",
        "preheader": "Hace falta una web publicada y funcionando para terminar de agregar la marca.",
        "title": "Dejaste la marca a medias",
        "next_label": "Siguiente paso",
        "next_body": "Pega la URL de una web publicada y funcionando, y el país. Si el sitio no abre, el análisis no corre.",
        "cta": "Terminar de agregar marca",
        "body": (
            "Entraste a agregar la marca y lo dejaste ahí. Hace falta una web funcional: "
            "sin una URL que abra no hay visibilidad en ChatGPT, Gemini ni Google AI Overviews."
        ),
        "plain_lead": (
            "Entraste a agregar la marca y lo dejaste ahí. Hace falta una web funcional: "
            "sin una URL que abra no hay visibilidad en ChatGPT, Gemini ni Google AI Overviews."
        ),
    },
}


def _first_name(name: Optional[str]) -> str:
    raw = (name or "").strip()
    if not raw:
        return ""
    return raw.split()[0][:40]


def build_no_brand_nudge_email(
    kind: str,
    *,
    name: Optional[str] = None,
    setup_url: Optional[str] = None,
) -> tuple[str, str, str]:
    """Asunto, HTML y texto del mail a quien se registró y no creó marca."""
    copy = _NO_BRAND_NUDGE_COPY.get(kind) or _NO_BRAND_NUDGE_COPY[KIND_NEVER_STARTED]
    utm_c = f"no_brand_nudge_{kind}"
    raw_setup = (setup_url or "").strip()
    if not raw_setup or _is_unroutable_email_host(raw_setup):
        raw_setup = _email_app_url().rstrip("/") + "/setup"
    cta = append_email_utm(raw_setup, campaign=utm_c, content="cta_setup")
    wa_url = support_whatsapp_url(text=_NO_BRAND_NUDGE_WA_TEXT)
    wa_icon = _email_asset_url("email/whatsapp.png")
    first = _first_name(name)
    salutation_html = f"Hola, {html_escape(first)}" if first else "Hola"
    greet_plain = f"Hola, {first}" if first else "Hola"

    inner = f"""
<p style="margin:0 0 6px 0;font-size:11px;font-weight:700;letter-spacing:0.12em;text-transform:uppercase;
  color:{_EMAIL_MUTED};font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  {html_escape(copy["eyebrow"])}
</p>
<h1 style="margin:0 0 8px 0;font-size:22px;line-height:1.25;font-weight:800;color:{_EMAIL_INK};
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  {html_escape(copy["title"])}
</h1>
<p style="margin:0 0 20px 0;font-size:15px;line-height:1.55;color:{_EMAIL_INK};
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  <strong>{salutation_html}</strong><br /><br />
  {html_escape(copy["body"])}
</p>
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:0 auto 20px auto;border-collapse:separate;">
  <tr>
    <td align="center" style="border-radius:14px;background:#ecfdf5;
      border:1px solid #bbf7d0;padding:16px 20px;text-align:center;">
      <p style="margin:0 0 4px 0;font-size:12px;font-weight:600;color:{_EMAIL_MUTED};
        font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
        {html_escape(copy["next_label"])}
      </p>
      <p style="margin:0;font-size:14px;line-height:1.5;color:{_EMAIL_INK};
        font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
        {html_escape(copy["next_body"])}
      </p>
    </td>
  </tr>
</table>
{_email_cta_button(cta, copy["cta"])}
{_email_cta_button(wa_url, _NO_BRAND_NUDGE_WA_CTA, secondary=True, margin_top="12px", icon_url=wa_icon)}"""
    html_body = _crece_email_shell(
        preheader=copy["preheader"],
        inner_html=inner,
        utm_campaign=utm_c,
    )
    text = "\n".join(
        [
            copy["subject"] + ".",
            "",
            greet_plain,
            "",
            copy["plain_lead"],
            copy["next_body"],
            "",
            "Terminar de agregar marca:",
            cta,
            "",
            f"{_NO_BRAND_NUDGE_WA_CTA}:",
            wa_url,
        ]
    )
    return (copy["subject"], html_body, text)


def send_no_brand_nudge_email(
    to_email: str,
    kind: str,
    *,
    name: Optional[str] = None,
    setup_url: Optional[str] = None,
) -> bool:
    """Recordatorio a quien se registró y no creó ninguna marca."""
    subj, html, text = build_no_brand_nudge_email(kind, name=name, setup_url=setup_url)
    template = (
        "no_brand_nudge_setup_abandoned"
        if kind == KIND_SETUP_ABANDONED
        else "no_brand_nudge_never_started"
    )
    return send_email(to_email, subj, html, text=text, tags=_mail_tags(template))


KIND_TRIAL_ENDING = "ending_tomorrow"
KIND_TRIAL_EXPIRED_D2 = "expired_d2"
KIND_TRIAL_EXPIRED_D14 = "expired_d14"

TRIAL_WINBACK_CODE = "NoMeQuedoAtras"
TRIAL_WINBACK_PCT = 17
RIVAL_FALLBACK = "tu competencia"


def format_rival_name(rival_name: Optional[str], *, start: bool = False) -> str:
    """Nombre del rival para el mail d14. Sin dato: 'Tu competencia' al inicio de frase."""
    raw = (rival_name or "").strip()
    if not raw:
        return "Tu competencia" if start else RIVAL_FALLBACK
    if start:
        return raw[0].upper() + raw[1:]
    return raw
_TRIAL_ENDING_GIF_PATH = "email/trial/ending-manana.gif"

_TRIAL_PLAN_BENEFITS = (
    "Análisis automático semanal",
    "1 reunión por videollamada con experto GEO",
    "Recomendaciones de contenidos para posicionar",
    "Sitios donde comentar y generar menciones",
    "Mejoras técnicas de tu web",
    "Contenido listo para publicar (blog, texto y carrusel)",
    "ChatGPT, Gemini y Google AI Overviews en cada análisis",
)


def _email_check_list(items: Sequence[str]) -> str:
    rows = []
    for it in items:
        rows.append(
            f"""<tr>
            <td style="padding:5px 0;font-size:14px;line-height:1.45;color:{_EMAIL_INK};text-align:left;
              font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
              <span style="color:{_EMAIL_MINT_TEXT};font-weight:700;">✓</span>
              {html_escape(it)}
            </td>
          </tr>"""
        )
    return f"""<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:0 auto 8px auto;border-collapse:collapse;text-align:left;">
  {"".join(rows)}
</table>"""


def _email_code_box(*, title: str, code: str, note: str) -> str:
    return f"""<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:0 auto 20px auto;border-collapse:separate;">
  <tr>
    <td align="center" style="border-radius:14px;background:#ecfdf5;border:1px solid #bbf7d0;padding:16px 20px;text-align:center;">
      <p style="margin:0 0 4px 0;font-size:12px;font-weight:600;color:{_EMAIL_MUTED};
        font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
        {html_escape(title)}
      </p>
      <p style="margin:0 0 6px 0;font-size:22px;line-height:1.2;font-weight:800;letter-spacing:0.04em;color:{_EMAIL_INK};
        font-family:ui-monospace,SFMono-Regular,Menlo,Monaco,Consolas,monospace;">
        {html_escape(code)}
      </p>
      <p style="margin:0;font-size:13px;line-height:1.45;color:{_EMAIL_INK};
        font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
        {html_escape(note)}
      </p>
    </td>
  </tr>
</table>"""


def _email_illustration(
    src: str,
    *,
    alt: str,
    width: int = 320,
    caption: Optional[str] = None,
) -> str:
    if src.startswith("http://") or src.startswith("https://"):
        u = html_escape(src, quote=True)
    else:
        u = html_escape(_email_asset_url(src), quote=True)
    a = html_escape(alt)
    cap = ""
    if caption:
        cap = f"""<p style="margin:6px 0 0 0;font-size:11px;color:{_EMAIL_MUTED};text-align:center;
          font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
          {html_escape(caption)}
        </p>"""
    return f"""<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:0 auto 18px auto;border-collapse:collapse;">
  <tr>
    <td align="center" style="padding:0;">
      <img src="{u}" width="{width}" alt="{a}"
        style="display:block;margin:0 auto;border:0;outline:none;text-decoration:none;width:{width}px;max-width:100%;height:auto;" />
      {cap}
    </td>
  </tr>
</table>"""


def _email_bar_row(*, fill_pct: int, color: str) -> str:
    rest = max(0, 100 - int(fill_pct))
    return f"""<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse;background:#f4f4f5;border-radius:8px;">
  <tr>
    <td width="{int(fill_pct)}%" bgcolor="{color}" height="26" style="height:26px;line-height:26px;font-size:1px;border-radius:8px 0 0 8px;">&nbsp;</td>
    <td width="{rest}%" height="26" style="height:26px;line-height:26px;font-size:1px;">&nbsp;</td>
  </tr>
</table>"""


def _email_visibility_chart(*, rival: str) -> str:
    rival_h = html_escape(rival)
    return f"""<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:0 auto 20px auto;border-collapse:separate;">
  <tr>
    <td style="border-radius:14px;background:#fafafa;border:1px solid #e4e4e7;padding:16px 18px;text-align:left;">
      <p style="margin:0 0 12px 0;font-size:11px;font-weight:700;letter-spacing:0.12em;text-transform:uppercase;color:{_EMAIL_MUTED};
        font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
        Visibilidad IA
      </p>
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse;">
        <tr>
          <td style="padding:0 0 4px 0;font-size:12px;color:{_EMAIL_INK};text-align:left;
            font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
            <strong>Tu web</strong>
          </td>
          <td style="padding:0 0 4px 0;font-size:12px;color:{_EMAIL_MUTED};text-align:right;
            font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
            sin cambio
          </td>
        </tr>
      </table>
      {_email_bar_row(fill_pct=42, color="#a1a1aa")}
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse;">
        <tr>
          <td style="padding:12px 0 4px 0;font-size:12px;color:{_EMAIL_INK};text-align:left;
            font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
            <strong>{rival_h}</strong>
          </td>
          <td style="padding:12px 0 4px 0;font-size:12px;font-weight:800;color:#047857;text-align:right;
            font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
            +12%
          </td>
        </tr>
      </table>
      {_email_bar_row(fill_pct=54, color=_EMAIL_MINT)}
      <p style="margin:12px 0 0 0;font-size:12px;line-height:1.4;color:{_EMAIL_MUTED};text-align:center;
        font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
        Ellos subieron. Tu web se quedó en el mismo lugar.
      </p>
    </td>
  </tr>
</table>"""


def build_trial_winback_email(
    kind: str,
    *,
    name: Optional[str] = None,
    rival_name: Optional[str] = None,
    billing_url: Optional[str] = None,
) -> tuple[str, str, str]:
    """Asunto, HTML y texto de los mails al vencer la prueba."""
    utm_c = f"trial_winback_{kind}"
    raw_billing = (billing_url or "").strip()
    if not raw_billing or _is_unroutable_email_host(raw_billing):
        raw_billing = _email_app_url().rstrip("/") + "/perfil?tab=pagos&reason=trial_winback"
    cta = append_email_utm(raw_billing, campaign=utm_c, content="cta_billing")
    first = _first_name(name)
    salutation_html = f"Hola, {html_escape(first)}" if first else "Hola"
    greet_plain = f"Hola, {first}" if first else "Hola"
    rival = format_rival_name(rival_name)
    rival_start = format_rival_name(rival_name, start=True)
    code = TRIAL_WINBACK_CODE
    pct = TRIAL_WINBACK_PCT

    if kind == KIND_TRIAL_EXPIRED_D2:
        subject = "Te perdiste un secreto para aparecer primero en ChatGPT"
        preheader = f"Un {pct}% de descuento con el código {code} para sumarte otra vez."
        eyebrow = "Prueba vencida"
        title = "Te perdiste un secreto de ChatGPT"
        body = (
            "Hoy ibas a recibir un secreto que casi nadie conoce para aparecer primero en ChatGPT, "
            "pero como ya se venció tu plan, te lo perdiste. Igual no pasa nada: acá te doy un "
            f"{pct}% de descuento con el código {code} para que te sumes y lo puedas recibir."
        )
        visual_html = _email_illustration(
            "email/trial/secret-chatgpt.png",
            alt="Un secreto para aparecer primero en ChatGPT, cerrado con candado",
            width=480,
        )
        extra_html = _email_code_box(
            title="Tu código",
            code=code,
            note=f"{pct}% de descuento al contratar un plan",
        )
        cta_label = f"Usar el {pct}% de descuento"
        next_plain = f"Código {code} — {pct}% de descuento."
    elif kind == KIND_TRIAL_EXPIRED_D14:
        subject = f"{rival_start} subió +12% su visibilidad IA"
        preheader = f"El código {code} está disponible hasta mañana."
        eyebrow = "Tu competencia se mueve"
        title = f"{rival_start} acaba de subir +12%"
        body = (
            f"Vimos que {rival} acaba de subir +12% su visibilidad IA, mientras que tu web sigue "
            "en el mismo lugar. ¿Vas a dejar que te robe los clientes? El código "
            f"{code} está disponible hasta mañana."
        )
        visual_html = _email_visibility_chart(rival=rival_start)
        extra_html = _email_code_box(
            title="Último día",
            code=code,
            note=f"{pct}% de descuento. Disponible hasta mañana.",
        )
        cta_label = "Usar el código hoy"
        next_plain = f"Código {code} — {pct}% de descuento, disponible hasta mañana."
    else:
        subject = "Mañana dejas de recibir recomendaciones de visibilidad IA"
        preheader = "Súmate y sigue recibiendo cómo mejorar tu visibilidad en ChatGPT."
        eyebrow = "Tu prueba vence mañana"
        title = "Mañana se corta tu prueba"
        body = (
            "Mañana ya vas a dejar de recibir recomendaciones sobre cómo mejorar tu visibilidad IA. "
            "Súmate y recibe más ventajas como estas:"
        )
        visual_html = _email_illustration(
            _TRIAL_ENDING_GIF_PATH,
            alt="Perro sorprendido: mañana se acaba el tiempo de tu prueba",
            width=220,
        )
        extra_html = f"""<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:0 auto 20px auto;border-collapse:separate;">
  <tr>
    <td style="border-radius:14px;background:#ecfdf5;border:1px solid #bbf7d0;padding:16px 20px;text-align:left;">
      {_email_check_list(_TRIAL_PLAN_BENEFITS)}
    </td>
  </tr>
</table>"""
        cta_label = "Ver planes y seguir"
        next_plain = "\n".join(f"- {b}" for b in _TRIAL_PLAN_BENEFITS)

    inner = f"""
<p style="margin:0 0 6px 0;font-size:11px;font-weight:700;letter-spacing:0.12em;text-transform:uppercase;
  color:{_EMAIL_MUTED};font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  {html_escape(eyebrow)}
</p>
<h1 style="margin:0 0 8px 0;font-size:22px;line-height:1.25;font-weight:800;color:{_EMAIL_INK};
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  {html_escape(title)}
</h1>
{visual_html}
<p style="margin:0 0 20px 0;font-size:15px;line-height:1.55;color:{_EMAIL_INK};
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  <strong>{salutation_html}</strong><br /><br />
  {html_escape(body)}
</p>
{extra_html}
{_email_cta_button(cta, cta_label)}"""
    html_body = _crece_email_shell(
        preheader=preheader,
        inner_html=inner,
        utm_campaign=utm_c,
    )
    text = "\n".join(
        [
            subject + ".",
            "",
            greet_plain,
            "",
            body,
            "",
            next_plain,
            "",
            f"{cta_label}:",
            cta,
        ]
    )
    return (subject, html_body, text)


def send_trial_winback_email(
    to_email: str,
    kind: str,
    *,
    name: Optional[str] = None,
    rival_name: Optional[str] = None,
    billing_url: Optional[str] = None,
) -> bool:
    subj, html, text = build_trial_winback_email(
        kind, name=name, rival_name=rival_name, billing_url=billing_url
    )
    template = f"trial_winback_{kind}"
    return send_email(to_email, subj, html, text=text, tags=_mail_tags(template))

