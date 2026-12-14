"""
Métricas de los mails enviados con Resend: entregas, aperturas, clics, rebotes y quejas.

Flujo:
1. `send_email` (app.auth.email_resend) llama a `record_sent` con el id que devuelve Resend → fila en email_deliveries.
2. Resend manda eventos al webhook POST /webhooks/resend (firmado con Svix) → `apply_webhook_event`.
3. Si el webhook no está configurado, `sync_from_resend` consulta GET /emails/{id} y toma `last_event`.
4. `stats` agrega por plantilla (tag "template") y por tema (tag "topic") para la pestaña Emails de Actividad.

Para que Resend reporte aperturas/clics hay que activar "Open tracking" y "Click tracking" en el dominio (Resend → Domains).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse, urlunparse

import httpx
from sqlalchemy.orm import Session

from app.dashboard.models import EmailDelivery

logger = logging.getLogger(__name__)

RESEND_API = "https://api.resend.com"
MAX_EVENTS_PER_MAIL = 40
# Eventos que ya no cambian con el tiempo: no vale la pena re-consultar por API.
TERMINAL_EVENTS = {"bounced", "complained", "failed", "clicked"}
EVENT_ORDER = ["sent", "delivery_delayed", "delivered", "opened", "clicked", "bounced", "complained", "failed"]

# Avisos internos (solo operador). No cuentan en las métricas de producto.
OPERATOR_TEMPLATES = frozenset(
    {
        "geo_digest_unreachable",
        "admin_first_analysis",
        "admin_zero_visibility",
        "admin_bug_report",
        "admin_payment_failed",
        "admin_purchase",
    }
)
# Mails que sí salen, pero no van en el análisis de Actividad.
EXCLUDED_FROM_ANALYSIS = frozenset(
    {
        "scan_ready_error",
        "brand_share_invite",
        "brand_share_accepted",
        "no_brand_nudge_never_started",
    }
)
_OPERATOR_NOTIFY_ENV = (
    "GEO_DIGEST_UNREACHABLE_ALERT_EMAIL",
    "FIRST_ANALYSIS_WHATSAPP_NOTIFY_EMAIL",
    "ZERO_VISIBILITY_ALERT_EMAIL",
    "USER_BUG_REPORT_EMAIL",
    "PAYMENT_FAILED_NOTIFY_EMAIL",
    "PURCHASE_NOTIFY_EMAIL",
)
_OPERATOR_NOTIFY_DEFAULT = "admin@example.com"

# Historial sin tag `template`: se infiere por asunto (o por el primer clic).
_SUBJECT_TEMPLATE_HINTS = (
    ("completa tu registro", "signup_magic_link"),
    ("tengo mi agenda abierta para ti", "founder_intro"),
    ("falta pegar la url de tu sitio web", "no_brand_nudge_never_started"),
    ("te faltó un paso para el primer análisis", "no_brand_nudge_setup_abandoned"),
    ("mañana dejas de recibir recomendaciones", "trial_winback_ending_tomorrow"),
    ("te perdiste un secreto para aparecer primero", "trial_winback_expired_d2"),
    ("subió +12% su visibilidad ia", "trial_winback_expired_d14"),
    ("invitación para ver tu marca", "brand_share_invite"),
    ("aceptaron tu invitación", "brand_share_accepted"),
    ("primer análisis", "admin_first_analysis"),
    ("visibilidad 0%", "admin_zero_visibility"),
    ("digest geo: no se pudo acceder", "geo_digest_unreachable"),
    ("error de usuario:", "admin_bug_report"),
    ("pago fallido:", "admin_payment_failed"),
    ("nueva compra:", "admin_purchase"),
)


def operator_recipient_emails(db: Optional[Session] = None) -> frozenset:
    """Destinos de avisos internos y cuentas admin (allowlist, env y plan=admin)."""
    out = {_OPERATOR_NOTIFY_DEFAULT}
    try:
        from app.plans import _admin_emails

        out |= set(_admin_emails())
    except Exception:
        pass
    for key in _OPERATOR_NOTIFY_ENV:
        raw = os.getenv(key)
        if raw is None:
            continue
        val = raw.strip().lower()
        if val:
            out.add(val)
    if db is not None:
        try:
            from app.auth.models import User
            from app.plans import PLAN_ADMIN

            for (em,) in db.query(User.email).filter(User.plan == PLAN_ADMIN).all():
                val = (em or "").strip().lower()
                if val:
                    out.add(val)
        except Exception:
            pass
    return frozenset(e for e in out if e)


def inferred_template(row: EmailDelivery) -> Optional[str]:
    """Tag `template` o, si falta (envíos viejos), plantilla según asunto / link."""
    tpl = (row.template or "").strip() or None
    if tpl:
        return tpl
    subj = (row.subject or "").strip().lower()
    for needle, name in _SUBJECT_TEMPLATE_HINTS:
        if needle in subj:
            return name
    for e in row.events or []:
        if not isinstance(e, dict):
            continue
        link = str(e.get("link") or "").lower()
        if "/set-password" in link:
            return "signup_magic_link"
    return None


def _hidden_from_analysis(template: Optional[str]) -> bool:
    return (template or "") in EXCLUDED_FROM_ANALYSIS


def is_operator_delivery(row: EmailDelivery, operator_to: Optional[frozenset] = None) -> bool:
    """True si el mail es un aviso interno, no un correo de cliente."""
    tpl = (inferred_template(row) or "").strip()
    if tpl in OPERATOR_TEMPLATES or tpl.startswith("admin_"):
        return True
    if tpl:
        return False
    dest = (row.to_email or "").strip().lower()
    return dest in (operator_to if operator_to is not None else operator_recipient_emails())


def _to_admin(row: EmailDelivery, operator_to: frozenset) -> bool:
    return (row.to_email or "").strip().lower() in operator_to


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_ts(raw: Any) -> datetime:
    if isinstance(raw, datetime):
        return raw if raw.tzinfo else raw.replace(tzinfo=timezone.utc)
    s = str(raw or "").strip()
    if not s:
        return _now()
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return _now()


def tags_to_dict(tags: Any) -> Dict[str, str]:
    """Resend acepta tags como lista [{name, value}] al enviar y las devuelve como objeto {name: value} en webhooks."""
    out: Dict[str, str] = {}
    if isinstance(tags, dict):
        for k, v in tags.items():
            if k is not None and v is not None:
                out[str(k)] = str(v)
    elif isinstance(tags, (list, tuple)):
        for t in tags:
            if isinstance(t, dict) and t.get("name") is not None:
                out[str(t["name"])] = str(t.get("value") or "")
    return out


# ---------------------------------------------------------------------------
# Registro al enviar
# ---------------------------------------------------------------------------


def record_sent(
    provider_id: str,
    *,
    to: str,
    subject: str,
    tags: Any = None,
    db: Optional[Session] = None,
) -> Optional[EmailDelivery]:
    """Best-effort: nunca rompe el envío. Si no se pasa `db`, abre y cierra su propia sesión."""
    pid = (provider_id or "").strip()
    if not pid:
        return None
    own = db is None
    if own:
        try:
            from app.database import SessionLocal

            db = SessionLocal()
        except Exception:
            logger.debug("email_stats.record_sent: sin DB")
            return None
    try:
        t = tags_to_dict(tags)
        template = (t.get("template") or "")[:64] or None
        is_test = bool(template and template.endswith("_test"))
        if is_test:
            template = template[: -len("_test")] or template
        row = db.query(EmailDelivery).filter(EmailDelivery.provider_id == pid).first()
        if row is None:
            row = EmailDelivery(provider_id=pid, provider="resend")
            db.add(row)
        row.template = template
        row.topic = (t.get("topic") or "")[:64] or None
        row.brand_id = (t.get("brand_id") or "")[:36] or None
        row.to_email = (to or "")[:255] or None
        row.subject = (subject or "")[:300] or None
        row.is_test = is_test
        row.last_event = row.last_event or "sent"
        row.sent_at = row.sent_at or _now()
        db.commit()
        return row
    except Exception:
        logger.exception("email_stats.record_sent falló (provider_id=%s)", pid)
        try:
            db.rollback()
        except Exception:
            pass
        return None
    finally:
        if own:
            db.close()


# ---------------------------------------------------------------------------
# Webhook (Svix)
# ---------------------------------------------------------------------------


def webhook_secret() -> str:
    return (os.getenv("RESEND_WEBHOOK_SECRET") or "").strip()


def verify_svix_signature(secret: str, headers: Dict[str, str], body: bytes, *, tolerance_s: int = 300, now: Optional[float] = None) -> bool:
    """
    Verifica la firma Svix que usa Resend: HMAC-SHA256(base64(secret sin 'whsec_'), f"{id}.{timestamp}.{body}").
    El header svix-signature puede traer varias firmas "v1,<b64> v1,<b64>".
    """
    h = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    msg_id = h.get("svix-id") or h.get("webhook-id") or ""
    ts = h.get("svix-timestamp") or h.get("webhook-timestamp") or ""
    sigs = h.get("svix-signature") or h.get("webhook-signature") or ""
    if not (secret and msg_id and ts and sigs):
        return False
    try:
        ts_i = int(ts)
    except ValueError:
        return False
    if abs((now if now is not None else time.time()) - ts_i) > tolerance_s:
        return False
    raw = secret[len("whsec_"):] if secret.startswith("whsec_") else secret
    try:
        key = base64.b64decode(raw)
    except Exception:
        return False
    signed = f"{msg_id}.{ts}.".encode("utf-8") + (body or b"")
    expected = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode("ascii")
    for part in sigs.split():
        ver, _, sig = part.partition(",")
        if ver == "v1" and sig and hmac.compare_digest(sig, expected):
            return True
    return False


def apply_webhook_event(db: Session, payload: Dict[str, Any]) -> Optional[EmailDelivery]:
    """
    Aplica un evento Resend: email.sent | email.delivered | email.delivery_delayed | email.opened |
    email.clicked | email.bounced | email.complained | email.failed. Crea la fila si el mail no estaba registrado.
    """
    etype = str((payload or {}).get("type") or "").strip().lower()
    if not etype.startswith("email."):
        return None
    ev = etype.split(".", 1)[1]
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    pid = str(data.get("email_id") or data.get("id") or "").strip()
    if not pid:
        return None
    at = _parse_ts(payload.get("created_at") or data.get("created_at"))
    row = db.query(EmailDelivery).filter(EmailDelivery.provider_id == pid).first()
    if row is None:
        t = tags_to_dict(data.get("tags"))
        to_list = data.get("to") if isinstance(data.get("to"), list) else [data.get("to")]
        template = (t.get("template") or "")[:64] or None
        is_test = bool(template and template.endswith("_test"))
        row = EmailDelivery(
            provider_id=pid,
            provider="resend",
            template=(template[: -len("_test")] if is_test and template else template),
            topic=(t.get("topic") or "")[:64] or None,
            brand_id=(t.get("brand_id") or "")[:36] or None,
            to_email=(str(to_list[0]) if to_list and to_list[0] else None),
            subject=(str(data.get("subject") or "")[:300] or None),
            is_test=is_test,
            sent_at=_parse_ts(data.get("created_at")) if data.get("created_at") else at,
            last_event="sent",
        )
        db.add(row)

    link = None
    click = data.get("click") if isinstance(data.get("click"), dict) else None
    if click:
        link = str(click.get("link") or "")[:600] or None

    if ev == "delivered":
        row.delivered_at = row.delivered_at or at
    elif ev == "opened":
        row.opened_at = row.opened_at or at
        row.open_count = int(row.open_count or 0) + 1
    elif ev == "clicked":
        row.clicked_at = row.clicked_at or at
        row.click_count = int(row.click_count or 0) + 1
        # Un clic implica entrega y apertura aunque el pixel no haya cargado.
        row.delivered_at = row.delivered_at or at
        row.opened_at = row.opened_at or at
    elif ev == "bounced":
        row.bounced_at = row.bounced_at or at
    elif ev == "complained":
        row.complained_at = row.complained_at or at

    if _event_rank(ev) >= _event_rank(row.last_event):
        row.last_event = ev
    events = list(row.events or [])
    entry: Dict[str, Any] = {"type": ev, "at": at.isoformat()}
    if link:
        entry["link"] = link
    events.append(entry)
    row.events = events[-MAX_EVENTS_PER_MAIL:]
    row.updated_at = _now()
    db.commit()
    return row


def _event_rank(ev: Optional[str]) -> int:
    try:
        return EVENT_ORDER.index(str(ev or "").lower())
    except ValueError:
        return -1


# ---------------------------------------------------------------------------
# Sync por API (fallback sin webhook)
# ---------------------------------------------------------------------------


def sync_from_resend(db: Session, *, days: int = 14, limit: int = 40, timeout_s: float = 15.0) -> Dict[str, Any]:
    """
    Consulta GET /emails/{id} para los mails recientes sin evento terminal y actualiza `last_event`.
    Resend solo expone el último evento por API (sin timestamps por evento), así que las fechas de apertura/clic
    que se completan acá son aproximadas (momento del sync). El webhook es la fuente precisa.
    """
    key = (os.getenv("RESEND_API_KEY") or "").strip()
    if not key:
        return {"checked": 0, "updated": 0, "error": "RESEND_API_KEY no configurada"}
    since = _now() - timedelta(days=max(1, min(int(days), 90)))
    rows = (
        db.query(EmailDelivery)
        .filter(EmailDelivery.sent_at >= since)
        .filter(~EmailDelivery.last_event.in_(sorted(TERMINAL_EVENTS)))
        .order_by(EmailDelivery.sent_at.desc())
        .limit(max(1, min(int(limit), 200)))
        .all()
    )
    checked = updated = 0
    errors: List[str] = []
    with httpx.Client(timeout=timeout_s, headers={"Authorization": f"Bearer {key}"}) as client:
        for row in rows:
            try:
                r = client.get(f"{RESEND_API}/emails/{row.provider_id}")
            except Exception as e:  # pragma: no cover - red
                errors.append(f"{row.provider_id}: {e}")
                continue
            checked += 1
            if r.status_code >= 400:
                errors.append(f"{row.provider_id}: HTTP {r.status_code}")
                continue
            try:
                data = r.json()
            except ValueError:
                continue
            ev = str((data or {}).get("last_event") or "").strip().lower()
            if not ev or ev == (row.last_event or ""):
                continue
            now = _now()
            if _event_rank(ev) > _event_rank(row.last_event):
                row.last_event = ev
                if ev in ("delivered", "opened", "clicked"):
                    row.delivered_at = row.delivered_at or now
                if ev in ("opened", "clicked"):
                    row.opened_at = row.opened_at or now
                    row.open_count = max(int(row.open_count or 0), 1)
                if ev == "clicked":
                    row.clicked_at = row.clicked_at or now
                    row.click_count = max(int(row.click_count or 0), 1)
                if ev == "bounced":
                    row.bounced_at = row.bounced_at or now
                if ev == "complained":
                    row.complained_at = row.complained_at or now
                events = list(row.events or [])
                events.append({"type": ev, "at": now.isoformat(), "source": "api_sync"})
                row.events = events[-MAX_EVENTS_PER_MAIL:]
                row.updated_at = now
                updated += 1
    db.commit()
    return {"checked": checked, "updated": updated, "errors": errors[:10], "error": None}


# ---------------------------------------------------------------------------
# Agregados
# ---------------------------------------------------------------------------


def _pct(num: int, den: int) -> Optional[float]:
    return round(100.0 * num / den, 1) if den else None


def _bucket() -> Dict[str, int]:
    return {"sent": 0, "delivered": 0, "opened": 0, "clicked": 0, "bounced": 0, "complained": 0, "opens_total": 0, "clicks_total": 0}


def _accumulate(b: Dict[str, int], row: EmailDelivery) -> None:
    b["sent"] += 1
    delivered = bool(row.delivered_at) or (row.last_event in ("delivered", "opened", "clicked"))
    if delivered:
        b["delivered"] += 1
    if row.opened_at or row.last_event in ("opened", "clicked"):
        b["opened"] += 1
    if row.clicked_at or row.last_event == "clicked":
        b["clicked"] += 1
    if row.bounced_at or row.last_event == "bounced":
        b["bounced"] += 1
    if row.complained_at or row.last_event == "complained":
        b["complained"] += 1
    b["opens_total"] += int(row.open_count or 0)
    b["clicks_total"] += int(row.click_count or 0)


def _finish_bucket(key: Dict[str, Any], b: Dict[str, int]) -> Dict[str, Any]:
    den = b["delivered"] or b["sent"]
    return {
        **key,
        **b,
        "open_rate": _pct(b["opened"], den),
        "click_rate": _pct(b["clicked"], den),
        "ctor": _pct(b["clicked"], b["opened"]),  # click-to-open
        "bounce_rate": _pct(b["bounced"], b["sent"]),
    }


_APP_LINK_LABELS = {
    "/": "Inicio",
    "/dashboard": "Dashboard",
    "/set-password": "Crear contraseña",
    "/invitacion-marca": "Invitación a marca",
    "/perfil": "Perfil",
    "/setup": "Setup",
    "/accionables-geo": "Accionables GEO",
    "/pagos": "Pagos",
    "/prompts": "Prompts",
    "/fuentes": "Fuentes",
    "/competidores": "Competidores",
}


def clicked_link_bucket(url: str) -> Tuple[str, str]:
    """
    (etiqueta, url limpia). Un mismo destino cuenta una vez:
    tokens, utm y cada número de WhatsApp no abren una fila distinta.
    """
    raw = (url or "").strip()
    try:
        parsed = urlparse(raw)
    except ValueError:
        return raw, raw
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    path = (parsed.path or "/").rstrip("/") or "/"
    if host in ("wa.me", "api.whatsapp.com"):
        return "WhatsApp", "https://wa.me"
    if host in ("app.crecerank.com", "crecerank.com"):
        label = _APP_LINK_LABELS.get(path, path)
        href = "https://app.crecerank.com" + ("" if path == "/" else path)
        return label, href
    if not host:
        return raw, raw
    href = urlunparse((parsed.scheme or "https", host, path if path != "/" else "", "", "", ""))
    label = host + (path if path != "/" else "")
    return label, href


def _founder_booked_by_email(db: Session, emails: List[str]) -> Dict[str, bool]:
    from sqlalchemy import func

    from app.auth.models import User

    wanted = {(e or "").strip().lower() for e in emails if e and "@" in str(e)}
    if not wanted:
        return {}
    out: Dict[str, bool] = {}
    for email, booked_at in (
        db.query(User.email, User.founder_intro_booked_at)
        .filter(func.lower(User.email).in_(list(wanted)))
        .all()
    ):
        key = (email or "").strip().lower()
        if key in wanted:
            out[key] = booked_at is not None
    return out


def _recent_with_cal_booking(db: Session, rows: List[EmailDelivery]) -> List[Dict[str, Any]]:
    founder_emails = [
        r.to_email for r in rows if (inferred_template(r) or r.template) == "founder_intro" and r.to_email
    ]
    booked = _founder_booked_by_email(db, founder_emails)
    out: List[Dict[str, Any]] = []
    for row in rows:
        item = serialize_delivery(row)
        if item.get("template") == "founder_intro":
            item["cal_booked"] = bool(booked.get((item.get("to_email") or "").strip().lower(), False))
        out.append(item)
    return out


def serialize_delivery(row: EmailDelivery) -> Dict[str, Any]:
    def iso(dt: Optional[datetime]) -> Optional[str]:
        return dt.isoformat() if dt else None

    links: List[str] = []
    for e in row.events or []:
        if isinstance(e, dict) and e.get("link") and e["link"] not in links:
            links.append(str(e["link"]))
    return {
        "id": row.id,
        "provider_id": row.provider_id,
        "template": inferred_template(row) or row.template,
        "topic": row.topic,
        "brand_id": row.brand_id,
        "to_email": row.to_email,
        "subject": row.subject,
        "is_test": bool(row.is_test),
        "last_event": row.last_event,
        "sent_at": iso(row.sent_at),
        "delivered_at": iso(row.delivered_at),
        "opened_at": iso(row.opened_at),
        "clicked_at": iso(row.clicked_at),
        "bounced_at": iso(row.bounced_at),
        "complained_at": iso(row.complained_at),
        "open_count": int(row.open_count or 0),
        "click_count": int(row.click_count or 0),
        "links": links[:5],
    }


def stats(
    db: Session,
    *,
    days: int = 30,
    template: Optional[str] = None,
    include_tests: bool = False,
    include_operator: bool = False,
    recent_limit: int = 20,
    recent_offset: int = 0,
    include_upcoming: bool = True,
) -> Dict[str, Any]:
    since = _now() - timedelta(days=max(1, min(int(days), 365)))
    q = db.query(EmailDelivery).filter(EmailDelivery.sent_at >= since)
    if template:
        q = q.filter(EmailDelivery.template == template)
    if not include_tests:
        q = q.filter(EmailDelivery.is_test.is_(False))
    rows: List[EmailDelivery] = q.order_by(EmailDelivery.sent_at.desc()).all()
    op_to = operator_recipient_emails(db)
    if not include_operator:
        rows = [r for r in rows if not is_operator_delivery(r, op_to)]
        # Sin tag y sin asunto reconocible: no inflar un bucket «sin plantilla».
        rows = [r for r in rows if inferred_template(r)]
    rows = [r for r in rows if not _hidden_from_analysis(inferred_template(r))]

    total = _bucket()
    by_template: Dict[str, Dict[str, int]] = defaultdict(_bucket)
    by_topic: Dict[str, Dict[str, int]] = defaultdict(_bucket)
    by_day: Dict[str, Dict[str, int]] = defaultdict(_bucket)
    link_clicks: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"clicks": 0, "label": ""})
    last_event_counts: Dict[str, int] = defaultdict(int)
    for r in rows:
        tpl = inferred_template(r) or r.template or "(sin plantilla)"
        _accumulate(total, r)
        _accumulate(by_template[tpl], r)
        # Solo el digest al cliente (no avisos geo_digest_unreachable).
        if tpl == "geo_digest":
            _accumulate(by_topic[r.topic or "(sin tema)"], r)
        day = (r.sent_at or _now()).astimezone(timezone.utc).date().isoformat()
        _accumulate(by_day[day], r)
        last_event_counts[r.last_event or "sent"] += 1
        for e in r.events or []:
            if isinstance(e, dict) and e.get("type") == "clicked" and e.get("link"):
                label, href = clicked_link_bucket(str(e["link"]))
                bucket = link_clicks[href]
                bucket["clicks"] += 1
                bucket["label"] = label

    templates = sorted((_finish_bucket({"template": k}, b) for k, b in by_template.items()), key=lambda x: -x["sent"])
    topics = sorted((_finish_bucket({"topic": k}, b) for k, b in by_topic.items()), key=lambda x: -x["sent"])
    series = [_finish_bucket({"day": k}, b) for k in sorted(by_day.keys()) for b in [by_day[k]]]
    top_links = sorted(
        ({"link": href, "label": info["label"] or href, "clicks": info["clicks"]} for href, info in link_clicks.items()),
        key=lambda x: -x["clicks"],
    )[:12]
    seen_tpl = {inferred_template(r) or r.template for r in rows}
    seen_tpl |= {
        t[0]
        for t in db.query(EmailDelivery.template).filter(EmailDelivery.template.isnot(None)).distinct().all()
        if t[0]
    }
    if not include_operator:
        seen_tpl = {t for t in seen_tpl if t and t not in OPERATOR_TEMPLATES and not str(t).startswith("admin_")}
    else:
        seen_tpl = {t for t in seen_tpl if t}
    seen_tpl = {t for t in seen_tpl if not _hidden_from_analysis(t)}
    all_templates = sorted(seen_tpl)
    recent_rows = rows if include_operator else [r for r in rows if not _to_admin(r, op_to)]
    start = max(0, int(recent_offset or 0))
    page_size = max(1, min(int(recent_limit or 20), 100))
    end = start + page_size
    upcoming_list: List[Dict[str, Any]] = []
    if include_upcoming:
        try:
            from app.email_stats.upcoming import list_upcoming_campaign_emails

            upcoming_list = [
                row
                for row in list_upcoming_campaign_emails(db)
                if not _hidden_from_analysis(row.get("template"))
            ]
        except Exception:
            logger.debug("email_stats.upcoming falló", exc_info=True)
            upcoming_list = []
    return {
        "days": int(days),
        "template": template,
        "include_tests": bool(include_tests),
        "include_operator": bool(include_operator),
        "webhook_configured": bool(webhook_secret()),
        "totals": _finish_bucket({}, total),
        "by_template": templates,
        "by_topic": topics,
        "series": series,
        "top_links": top_links,
        "recent": _recent_with_cal_booking(db, recent_rows[start:end]),
        "recent_total": len(recent_rows),
        "recent_offset": start,
        "recent_limit": end - start,
        "upcoming": upcoming_list,
        "templates_available": all_templates,
        "last_event_counts": dict(last_event_counts),
    }
