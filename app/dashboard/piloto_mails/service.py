"""Listado, preview y envío manual de mails del piloto (solo Profesional)."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from app.auth.models import User
from app.dashboard.models import Scan
from app.dashboard.piloto_mails import (
    MAIL1_KEY,
    MAIL_KEY_AUDIT,
    MAIL_KEY_MENTION,
    MAIL_KEY_CRED,
    PILOTO_MAIL_KEYS,
    PILOTO_TEMPLATES,
    TEMPLATE_AUDIT,
    TEMPLATE_CRED,
    TEMPLATE_MAIL1,
    TEMPLATE_MENTION,
)
from app.dashboard.piloto_mails.audit_score import build_piloto_audit
from app.dashboard.piloto_mails.eligibility import brand_mail1_eligible, owner_is_profesional
from app.dashboard.piloto_mails.mail1 import build_mail1_html, build_mail1_subject, human_brand_name
from app.dashboard.piloto_mails.models import PilotoMailSend
from app.plans import PLAN_PROFESIONAL, stored_plan
from app.setup.brand_access import brand_owner_user, list_brand_access_emails
from app.setup.brand_display import brand_display_name
from app.setup.models import Brand

logger = logging.getLogger(__name__)


def _access_emails_for_brand(db: Session, brand: Brand) -> List[str]:
    try:
        emails = list_brand_access_emails(db, brand)
    except Exception:
        logger.debug("piloto_mails: no se pudieron listar accesos", exc_info=True)
        emails = []
    emails = [email for email in emails if not _is_internal_piloto_email(email)]
    if emails:
        return emails
    owner = brand_owner_user(db, brand)
    owner_email = (owner.email or "").strip().lower() if owner else ""
    if owner_email and not _is_internal_piloto_email(owner_email):
        return [owner_email]
    return []


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _brand_display_name(db: Session, brand: Brand, scan: Optional[Scan] = None) -> str:
    """Nombre de marca para mails: nunca la URL cruda."""
    try:
        raw = brand_display_name(db, brand, scan=scan)
    except Exception:
        raw = (brand.official_name or "").strip()
    return human_brand_name(raw or brand.official_name or "")


def _latest_scan(db: Session, brand_id: str) -> Optional[Scan]:
    return (
        db.query(Scan)
        .filter(
            Scan.brand_id == brand_id,
            Scan.finished_at.isnot(None),
            Scan.visibility_pct.isnot(None),
        )
        .order_by(Scan.started_at.desc())
        .first()
    )


def _geo_checks(scan: Optional[Scan]) -> List[Dict[str, Any]]:
    if not scan or not isinstance(scan.geo_recommendations_cache, dict):
        return []
    checks = scan.geo_recommendations_cache.get("checks")
    return [c for c in checks if isinstance(c, dict)] if isinstance(checks, list) else []


def fetch_gsc_impressions_for_brand(db: Session, brand: Brand) -> Optional[int]:
    """Best-effort: totales GSC del periodo default del dashboard. None si no se puede leer."""
    site = (brand.gsc_site_url or "").strip()
    if not site or not getattr(brand, "ga4_refresh_token_enc", None):
        return None
    try:
        from app.dashboard.ga4_access import resolve_ga4_refresh_token
        from app.dashboard.ga4_service import (
            GA4_SCOPE,
            access_token_from_ga4_refresh,
            normalize_ga4_date_range,
        )
        from app.dashboard.gsc_service import GSC_SCOPE, fetch_gsc_search_totals

        token = resolve_ga4_refresh_token(db, brand)
        if not token:
            return None
        start, end = normalize_ga4_date_range(None, None)
        access = access_token_from_ga4_refresh(token, scopes=[GA4_SCOPE, GSC_SCOPE])
        totals = fetch_gsc_search_totals(access, site, start, end)
        return int(totals.get("impressions") or 0)
    except Exception:
        logger.debug("piloto_mails: GSC impressions unavailable brand=%s", brand.id, exc_info=True)
        return None


def last_mail1_send(db: Session, brand_id: str) -> Optional[PilotoMailSend]:
    return (
        db.query(PilotoMailSend)
        .filter(PilotoMailSend.brand_id == brand_id, PilotoMailSend.mail_key == MAIL1_KEY)
        .order_by(PilotoMailSend.sent_at.desc())
        .first()
    )


def build_mail1_payload(db: Session, brand: Brand) -> Dict[str, Any]:
    gate = brand_mail1_eligible(db, brand)
    scan = _latest_scan(db, brand.id)
    visibility = float(scan.visibility_pct) if scan and scan.visibility_pct is not None else None
    gsc_impressions = fetch_gsc_impressions_for_brand(db, brand) if gate["connections"].get("gsc") else None
    audit = build_piloto_audit(
        checks=_geo_checks(scan),
        visibility_pct=visibility,
        gsc_impressions=gsc_impressions,
    )
    name = _brand_display_name(db, brand, scan=scan)
    subject = build_mail1_subject(name)
    html = build_mail1_html(
        brand_name=name,
        connections=gate["connections"],
        audit=audit,
    )
    return {
        "brand_id": brand.id,
        "brand_name": name,
        "brand_url": (brand.url or "").strip(),
        "mail_key": MAIL1_KEY,
        "template": TEMPLATE_MAIL1,
        "subject": subject,
        "html": html,
        "audit": audit,
        "gate": gate,
        "visibility_pct": visibility,
        "gsc_impressions": gsc_impressions,
        "last_scan_at": scan.started_at.isoformat() if scan and scan.started_at else None,
    }


def list_profesional_brands(db: Session, *, limit: int = 200) -> List[Dict[str, Any]]:
    """Solo marcas cuyo dueño tiene plan Profesional (persistido)."""
    users = (
        db.query(User)
        .filter(User.plan == PLAN_PROFESIONAL)
        .order_by(User.email.asc())
        .limit(max(1, min(int(limit), 500)))
        .all()
    )
    # Defensa: stored_plan normaliza valores raros
    users = [u for u in users if owner_is_profesional(u)]
    out: List[Dict[str, Any]] = []
    for user in users:
        brands = (
            db.query(Brand)
            .filter(Brand.user_id == user.id)
            .order_by(Brand.created_at.asc())
            .all()
        )
        for brand in brands:
            gate = brand_mail1_eligible(db, brand)
            last = last_mail1_send(db, brand.id)
            scan = _latest_scan(db, brand.id)
            out.append(
                {
                    "brand_id": brand.id,
                    "brand_name": _brand_display_name(db, brand, scan=scan),
                    "brand_url": (brand.url or "").strip(),
                    "owner_email": user.email,
                    "access_emails": _access_emails_for_brand(db, brand),
                    "owner_id": user.id,
                    "plan": stored_plan(user),
                    "connections": gate["connections"],
                    "ready": gate["eligible"],
                    "blockers": gate["blockers"],
                    "visibility_pct": (
                        round(float(scan.visibility_pct), 1)
                        if scan and scan.visibility_pct is not None
                        else None
                    ),
                    "mail1_sent_at": last.sent_at.isoformat() if last and last.sent_at else None,
                    "mail1_to": last.to_email if last else None,
                    "mail1_status": last.status if last else None,
                    "mail1_provider_id": last.provider_id if last else None,
                }
            )
    out.sort(key=lambda r: (not r["ready"], r["owner_email"] or "", r["brand_name"] or ""))
    return out


def send_mail1(
    db: Session,
    brand: Brand,
    *,
    to_email: str,
    to_emails: Optional[List[str]] = None,
    admin_user: Optional[User] = None,
    force: bool = True,
) -> Dict[str, Any]:
    """Envío manual. `force=True` permite reenviar aunque ya haya un mail1 previo.

    Si `to_emails` trae varias direcciones (dueño + personas con acceso), manda el mismo mail a cada una.
    """
    gate = brand_mail1_eligible(db, brand)
    if not gate["profesional"]:
        raise ValueError("Solo marcas con plan Profesional")
    if not gate["connections"]["all_ready"]:
        raise ValueError("Faltan conexiones: web, GA4 o Search Console")

    targets: List[str] = []
    seen: set = set()
    for raw in list(to_emails or []) or [to_email]:
        email = (raw or "").strip().lower()
        if not email or "@" not in email or email in seen:
            continue
        seen.add(email)
        targets.append(email)
    if not targets:
        raise ValueError("Email destino inválido")

    if not force and last_mail1_send(db, brand.id):
        raise ValueError("Mail 1 ya fue enviado; usa force para reenviar")

    payload = build_mail1_payload(db, brand)
    from app.auth.email_resend import _mail_tags, send_email
    from app.dashboard.models import EmailDelivery

    deliveries: List[Dict[str, Any]] = []
    last_record = None
    for to in targets:
        ok = send_email(
            to,
            payload["subject"],
            payload["html"],
            tags=_mail_tags(
                TEMPLATE_MAIL1,
                topic="mail1",
                brand_id=brand.id,
            ),
        )
        provider_id = None
        try:
            row = (
                db.query(EmailDelivery)
                .filter(
                    EmailDelivery.template == TEMPLATE_MAIL1,
                    EmailDelivery.to_email == to,
                    EmailDelivery.brand_id == brand.id,
                )
                .order_by(EmailDelivery.sent_at.desc())
                .first()
            )
            if row:
                provider_id = row.provider_id
        except Exception:
            logger.debug("piloto_mails: no se pudo leer EmailDelivery", exc_info=True)

        record = PilotoMailSend(
            brand_id=brand.id,
            mail_key=MAIL1_KEY,
            to_email=to,
            subject=payload["subject"],
            status="sent" if ok else "failed",
            provider_id=provider_id,
            admin_user_id=admin_user.id if admin_user else None,
            payload_snapshot={
                "audit": payload["audit"],
                "connections": payload["gate"]["connections"],
                "visibility_pct": payload.get("visibility_pct"),
                "gsc_impressions": payload.get("gsc_impressions"),
                "brand_name": payload.get("brand_name"),
                "html": payload.get("html"),
                "recipients": targets,
            },
            error_message=None if ok else "Resend no envió el mail (revisa RESEND_API_KEY / dominio)",
            sent_at=_utc_now(),
        )
        db.add(record)
        last_record = record
        deliveries.append(
            {
                "ok": ok,
                "to": to,
                "provider_id": provider_id,
                "status": record.status,
                "error": record.error_message,
            }
        )
    db.commit()
    if last_record is not None:
        db.refresh(last_record)
    ok_all = all(row["ok"] for row in deliveries)
    return {
        "ok": ok_all,
        "send_id": last_record.id if last_record else None,
        "to": ", ".join(targets),
        "recipients": [row["to"] for row in deliveries],
        "deliveries": deliveries,
        "subject": payload["subject"],
        "provider_id": deliveries[-1]["provider_id"] if deliveries else None,
        "status": "sent" if ok_all else "failed",
        "audit": payload["audit"],
        "error": None if ok_all else "Algún destinatario no recibió el mail",
    }


def _mail_label(mail_key: str) -> str:
    if mail_key == MAIL1_KEY:
        return "Mail 1 · Piloto listo"
    if mail_key == MAIL_KEY_AUDIT:
        return "Auditoría · prioridad"
    if mail_key == MAIL_KEY_CRED:
        return "Credibilidad"
    if mail_key == MAIL_KEY_MENTION:
        return "Mención publicada"
    return mail_key or "Mail"


def _mail_key_for_template(template: str) -> str:
    tpl = (template or "").strip()
    if tpl == TEMPLATE_MAIL1:
        return MAIL1_KEY
    if tpl == TEMPLATE_AUDIT:
        return MAIL_KEY_AUDIT
    if tpl == TEMPLATE_CRED:
        return MAIL_KEY_CRED
    if tpl == TEMPLATE_MENTION:
        return MAIL_KEY_MENTION
    return tpl or "mail"


def _delivery_engagement(row: Optional[Any]) -> Dict[str, Any]:
    if row is None:
        return {
            "last_event": None,
            "delivered_at": None,
            "opened_at": None,
            "clicked_at": None,
            "open_count": 0,
            "click_count": 0,
            "links": [],
            "events": [],
        }
    from app.email_stats.service import serialize_delivery

    data = serialize_delivery(row)
    events: List[Dict[str, Any]] = []
    for e in row.events or []:
        if isinstance(e, dict):
            events.append(
                {
                    "type": e.get("type"),
                    "at": e.get("at"),
                    "link": e.get("link"),
                }
            )
    return {
        "last_event": data.get("last_event"),
        "delivered_at": data.get("delivered_at"),
        "opened_at": data.get("opened_at"),
        "clicked_at": data.get("clicked_at"),
        "open_count": int(data.get("open_count") or 0),
        "click_count": int(data.get("click_count") or 0),
        "links": data.get("links") or [],
        "events": events[-20:],
    }


def _find_delivery_for_send(db: Session, send: PilotoMailSend):
    from app.dashboard.models import EmailDelivery

    pid = (send.provider_id or "").strip()
    if pid:
        row = db.query(EmailDelivery).filter(EmailDelivery.provider_id == pid).first()
        if row:
            return row
    template = TEMPLATE_MAIL1
    if send.mail_key == MAIL_KEY_AUDIT:
        template = TEMPLATE_AUDIT
    elif send.mail_key == MAIL_KEY_CRED:
        template = TEMPLATE_CRED
    elif send.mail_key == MAIL_KEY_MENTION:
        template = TEMPLATE_MENTION
    q = db.query(EmailDelivery).filter(EmailDelivery.template == template)
    if send.brand_id:
        q = q.filter(EmailDelivery.brand_id == send.brand_id)
    if send.to_email:
        q = q.filter(EmailDelivery.to_email == send.to_email)
    return q.order_by(EmailDelivery.sent_at.desc()).first()


def _brand_names_map(db: Session, brand_ids: List[str]) -> Dict[str, str]:
    ids = [b for b in brand_ids if b]
    if not ids:
        return {}
    brands = db.query(Brand).filter(Brand.id.in_(ids)).all()
    return {brand.id: (_brand_display_name(db, brand) or brand.id) for brand in brands}


def _owner_email_to_brands(db: Session) -> Dict[str, List[Brand]]:
    """Mapa email dueño → marcas (para unificar filas sin brand_id)."""
    out: Dict[str, List[Brand]] = {}
    brands = db.query(Brand).all()
    for brand in brands:
        owner = brand_owner_user(db, brand)
        email = str(getattr(owner, "email", "") or "").strip().lower()
        if not email:
            continue
        out.setdefault(email, []).append(brand)
    return out


def _pick_brand_for_email(
    db: Session,
    *,
    to_email: str,
    brand_id: str = "",
    subject: str = "",
    by_owner: Optional[Dict[str, List[Brand]]] = None,
) -> tuple[Optional[str], str]:
    """Devuelve (brand_id, brand_name) unificando por email de dueño / asunto."""
    bid = str(brand_id or "").strip()
    if bid:
        names = _brand_names_map(db, [bid])
        return bid, names.get(bid) or bid
    email = (to_email or "").strip().lower()
    owner_map = by_owner if by_owner is not None else _owner_email_to_brands(db)
    candidates = list(owner_map.get(email) or [])
    if not candidates:
        # Último recurso: un PilotoMailSend previo con ese email.
        prev = (
            db.query(PilotoMailSend)
            .filter(PilotoMailSend.to_email == email)
            .order_by(PilotoMailSend.sent_at.desc())
            .first()
        )
        if prev and prev.brand_id:
            names = _brand_names_map(db, [prev.brand_id])
            return prev.brand_id, names.get(prev.brand_id) or prev.brand_id
        return None, email or "—"
    if len(candidates) == 1:
        brand = candidates[0]
        return brand.id, _brand_display_name(db, brand) or brand.id
    # Varias marcas del mismo dueño: preferí la que aparece en el asunto.
    subj = (subject or "").lower()
    scored = []
    for brand in candidates:
        name = _brand_display_name(db, brand) or ""
        host = ""
        try:
            from urllib.parse import urlparse

            host = (urlparse(brand.url or "").hostname or "").replace("www.", "").lower()
        except Exception:
            host = ""
        score = 0
        if name and name.lower() in subj:
            score += 3
        if host and host in subj:
            score += 2
        scored.append((score, brand, name))
    scored.sort(key=lambda row: (-row[0], row[2].lower()))
    best_score, brand, name = scored[0]
    if best_score > 0:
        return brand.id, name or brand.id
    # Empate: la más reciente con envío piloto.
    ids = [b.id for b in candidates]
    recent = (
        db.query(PilotoMailSend)
        .filter(PilotoMailSend.brand_id.in_(ids), PilotoMailSend.to_email == email)
        .order_by(PilotoMailSend.sent_at.desc())
        .first()
    )
    if recent and recent.brand_id:
        names = _brand_names_map(db, [recent.brand_id])
        return recent.brand_id, names.get(recent.brand_id) or recent.brand_id
    brand = candidates[0]
    return brand.id, _brand_display_name(db, brand) or brand.id


def _html_from_send_snapshot(send: Optional[PilotoMailSend]) -> tuple[str, str]:
    if send is None:
        return "", "missing"
    snap = send.payload_snapshot if isinstance(send.payload_snapshot, dict) else {}
    html = snap.get("html") if isinstance(snap.get("html"), str) else ""
    if html.strip():
        return html, "snapshot"
    return "", "missing"


def _rebuild_html_for_send(
    db: Session,
    *,
    brand_id: str,
    mail_key: str,
    to_email: str = "",
    subject: str = "",
    brand_name: str = "",
) -> tuple[str, str, Optional[dict]]:
    """Reconstruye HTML de auditoría/credibilidad desde el lote o Mail 1."""
    brand = db.query(Brand).filter(Brand.id == brand_id).first() if brand_id else None
    if brand is None:
        return "", "missing", None
    name = brand_name or _brand_display_name(db, brand) or "tu marca"
    if mail_key == MAIL1_KEY:
        try:
            html = build_mail1_payload(db, brand).get("html") or ""
            return (html, "rebuild", None) if html else ("", "missing", None)
        except Exception:
            logger.debug("piloto_mails: rebuild mail1 falló brand=%s", brand_id, exc_info=True)
            return "", "missing", None

    from app.dashboard.piloto_mails.models import PilotoActionBatch

    q = db.query(PilotoActionBatch).filter(PilotoActionBatch.brand_id == brand_id)
    if mail_key in (MAIL_KEY_AUDIT, MAIL_KEY_CRED):
        q = q.filter(PilotoActionBatch.mail_kind == mail_key)
    if to_email:
        q = q.filter(PilotoActionBatch.to_email == to_email.strip().lower())
    batch = q.order_by(PilotoActionBatch.created_at.desc()).first()
    if batch is None and to_email:
        batch = (
            db.query(PilotoActionBatch)
            .filter(PilotoActionBatch.brand_id == brand_id)
            .order_by(PilotoActionBatch.created_at.desc())
            .first()
        )
    if batch is None:
        return "", "missing", None
    items = batch.items if isinstance(batch.items, list) else []
    audit = batch.audit_snapshot if isinstance(batch.audit_snapshot, dict) else {}
    try:
        from app.auth.email_resend import _crece_email_shell, _email_cta_button
        from app.dashboard.admin_camino_geo import (
            build_piloto_audit_mail,
            build_piloto_credibility_test_mail,
        )
        from app.dashboard.piloto_mails.action_batches import in_app_approval_url

        if mail_key == MAIL_KEY_CRED:
            subject_built, inner = build_piloto_credibility_test_mail(
                brand_name=name,
                items=items,
                page_url="",
            )
            utm = "piloto_credibility_test"
        else:
            subject_built, inner = build_piloto_audit_mail(
                brand_name=name,
                items=items,
                audit=audit,
            )
            utm = "piloto_audit_mail"
        approve = in_app_approval_url(batch_id=batch.id)
        inner = inner + _email_cta_button(approve, "Elegir en CreceRank")
        html = _crece_email_shell(preheader=(subject or subject_built)[:90], inner_html=inner, utm_campaign=utm)
        return html, "rebuild", audit
    except Exception:
        logger.debug("piloto_mails: rebuild audit/cred falló brand=%s", brand_id, exc_info=True)
        return "", "missing", None


def _subject_matches_brand(subject: str, brand_name: str) -> bool:
    subj = (subject or "").lower()
    name = (brand_name or "").strip().lower()
    if not name or not subj:
        return False
    return name in subj


def _pct(num: int, den: int) -> Optional[float]:
    return round(100.0 * num / den, 1) if den else None


def _add_delivery_to_bucket(bucket: Dict[str, int], row: Any) -> None:
    bucket["sent"] += 1
    delivered = bool(row.delivered_at) or (row.last_event in ("delivered", "opened", "clicked"))
    if delivered:
        bucket["delivered"] += 1
    if row.opened_at or row.last_event in ("opened", "clicked"):
        bucket["opened"] += 1
    if row.clicked_at or row.last_event == "clicked":
        bucket["clicked"] += 1
    if row.bounced_at or row.last_event == "bounced":
        bucket["bounced"] += 1
    bucket["opens_total"] += int(row.open_count or 0)
    bucket["clicks_total"] += int(row.click_count or 0)


def _proposed_titles_from_items(items: Any) -> List[str]:
    out: List[str] = []
    if not isinstance(items, list):
        return out
    for row in items:
        if not isinstance(row, dict):
            continue
        title = str(row.get("title") or "").strip()
        if title:
            out.append(title)
    return out


def _is_internal_piloto_email(email: str) -> bool:
    """Nosotros / equipo CreceRank: no cuentan como cliente de pago."""
    from app.plans import _admin_emails

    e = (email or "").strip().lower()
    if not e or "@" not in e:
        return True
    if e in _admin_emails():
        return True
    local, _, domain = e.partition("@")
    if domain in {"crecerank.com", "rankerstudio.com", "onrender.com"}:
        return True
    if local.startswith("sebastianalvarez") or local.startswith("sebastian.alvarez"):
        return True
    if "crecerank" in local or "rankerstudio" in local:
        return True
    return False


def _is_crecerank_brand(brand: Optional[Brand], brand_name: str = "") -> bool:
    name = (brand_name or "").strip().lower()
    if "crecerank" in name or "ranker studio" in name:
        return True
    if brand is None:
        return False
    official = str(getattr(brand, "official_name", "") or "").strip().lower()
    url = str(getattr(brand, "url", "") or "").strip().lower()
    if "crecerank" in official or "crecerank" in url:
        return True
    return False


def _approval_row_score(row: Dict[str, Any]) -> tuple:
    """Mayor = mejor candidato al deduplicar (confirmado > más completo > más reciente)."""
    status = str(row.get("status") or "")
    status_rank = 2 if status == "confirmed" else 1 if status == "pending" else 0
    completeness = int(row.get("proposed_count") or 0) + len(row.get("items") or [])
    stamp = str(row.get("confirmed_at") or row.get("created_at") or "")
    return (status_rank, completeness, stamp)


def _brand_host(brand: Any) -> str:
    raw = str(getattr(brand, "url", "") or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = "https://" + raw
    host = (urlparse(raw).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def _approvals_snapshot(db: Session, *, days: int = 90) -> Dict[str, Any]:
    """Resumen de lotes: quién confirmó y cuántas acciones dejó para CreceRank."""
    from datetime import timedelta

    from app.dashboard.piloto_mails.action_batches import AUDIENCE_OPERATOR, summarize_choices
    from app.dashboard.piloto_mails.models import PilotoActionBatch
    from app.plans import PLAN_AGENCIA, PLAN_EQUIPO, PLAN_PROFESIONAL, stored_plan
    from app.setup.brand_access import brand_owner_user

    since = _utc_now() - timedelta(days=max(1, min(int(days), 365)))
    # Sin filtrar por created_at estricto si el reloj/timezone falla: preferí ver lotes recientes.
    batches = (
        db.query(PilotoActionBatch)
        .filter(PilotoActionBatch.status.in_(("pending", "confirmed")))
        .order_by(PilotoActionBatch.created_at.desc())
        .limit(120)
        .all()
    )
    # Recortar por fecha en Python (tolerante a naive/aware).
    filtered: List[Any] = []
    for batch in batches:
        created = batch.created_at
        if created is None:
            filtered.append(batch)
            continue
        try:
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            if created >= since:
                filtered.append(batch)
        except Exception:
            filtered.append(batch)
    batches = filtered[:80]
    brand_ids = [b.brand_id for b in batches if b.brand_id]
    names = _brand_names_map(db, brand_ids)
    brand_objs = {
        b.id: b
        for b in (db.query(Brand).filter(Brand.id.in_(brand_ids)).all() if brand_ids else [])
    }
    paid_plans = {PLAN_PROFESIONAL, PLAN_AGENCIA, PLAN_EQUIPO}
    rows: List[Dict[str, Any]] = []
    totals = {
        "batches": 0,
        "pending": 0,
        "confirmed": 0,
        "with_piloto": 0,
        "piloto_actions": 0,
        "self_actions": 0,
        "brands_with_piloto": 0,
    }
    brands_with_piloto: set[str] = set()
    # Mejor lote por email (1 cliente = 1 fila).
    by_client: Dict[str, Dict[str, Any]] = {}

    for batch in batches:
        to_email = (batch.to_email or "").strip().lower()
        audience = str(batch.audience or "").strip().lower()
        if audience == AUDIENCE_OPERATOR:
            continue
        if _is_internal_piloto_email(to_email):
            continue
        brand = brand_objs.get(batch.brand_id)
        brand_name = names.get(batch.brand_id) or ""
        if _is_crecerank_brand(brand, brand_name):
            continue
        # Solo clientes de pago (Profesional / Agencia / Equipo).
        owner = brand_owner_user(db, brand) if brand is not None else None
        if owner is not None and stored_plan(owner) not in paid_plans:
            continue
        if brand is None and not to_email:
            continue

        status = str(batch.status or "pending")
        proposed = _proposed_titles_from_items(batch.items)
        if status == "confirmed":
            summary = summarize_choices(batch)
        else:
            # Pendiente: aún no eligió; mostramos lo propuesto en el mail.
            summary = {"piloto": [], "self": [], "owner_only": []}
        piloto_titles = list(summary.get("piloto") or [])
        self_titles = list(summary.get("self") or [])
        owner_only_titles = list(summary.get("owner_only") or [])
        piloto_n = len(piloto_titles)
        self_n = len(self_titles)
        if not brand_name or brand_name == batch.brand_id:
            # Resolver por email / asunto si el mapa no trajo nombre legible.
            _, resolved_name = _pick_brand_for_email(
                db,
                to_email=to_email,
                brand_id=batch.brand_id or "",
                subject="",
            )
            if resolved_name and resolved_name not in (to_email, batch.brand_id or ""):
                brand_name = resolved_name
            elif not brand_name:
                brand_name = resolved_name or batch.brand_id or (to_email or "—")
        if _is_crecerank_brand(brand, brand_name):
            continue
        admin_actions = batch.admin_actions if isinstance(batch.admin_actions, dict) else {}
        choices = batch.choices if isinstance(batch.choices, dict) else {}
        control_items = []
        for item in batch.items if isinstance(batch.items, list) else []:
            if not isinstance(item, dict):
                continue
            iid = str(item.get("id") or "").strip()
            title = str(item.get("title") or "").strip() or iid
            if not iid:
                continue
            choice = str(choices.get(iid) or ("self" if item.get("owner_only") else "piloto"))
            if status != "confirmed":
                control_items.append(
                    {
                        "id": iid,
                        "title": title,
                        "result": str(item.get("result") or "").strip(),
                        "links": [str(u) for u in (item.get("links") or []) if str(u).startswith("http")],
                        "choice": "self" if item.get("owner_only") else "pending",
                        "owner_only": bool(item.get("owner_only")),
                        "admin_action": None,
                    }
                )
                continue
            admin_state = str(admin_actions.get(iid) or ("todo" if choice == "piloto" else "")).strip().lower() or None
            if choice == "self" or item.get("owner_only"):
                admin_state = None
            control_items.append(
                {
                    "id": iid,
                    "title": title,
                    "result": str(item.get("result") or "").strip(),
                    "links": [str(u) for u in (item.get("links") or []) if str(u).startswith("http")],
                    "choice": "self" if (choice == "self" or item.get("owner_only")) else "piloto",
                    "owner_only": bool(item.get("owner_only")),
                    "admin_action": admin_state,
                }
            )
        row = {
            "batch_id": batch.id,
            "brand_id": batch.brand_id,
            "brand_host": _brand_host(brand),
            "brand_name": brand_name,
            "to_email": to_email or None,
            "mail_kind": batch.mail_kind,
            "mail_label": _mail_label(str(batch.mail_kind or "")),
            "status": status,
            "audience": batch.audience,
            "confirmed_at": batch.confirmed_at.isoformat() if batch.confirmed_at else None,
            "created_at": batch.created_at.isoformat() if batch.created_at else None,
            "piloto_count": piloto_n,
            "self_count": self_n,
            "owner_only_count": len(owner_only_titles),
            "piloto_actions": piloto_titles,
            "self_actions": self_titles,
            "owner_only_actions": owner_only_titles,
            "proposed_actions": proposed,
            "proposed_count": len(proposed),
            "admin_todo": list(summary.get("admin_todo") or []),
            "admin_done": list(summary.get("admin_done") or []),
            "admin_skip": list(summary.get("admin_skip") or []),
            "admin_todo_count": len(summary.get("admin_todo") or []),
            "items": control_items,
        }
        rows.append(row)
        client_key = to_email or f"brand:{batch.brand_id}"
        prev = by_client.get(client_key)
        if prev is None or _approval_row_score(row) > _approval_row_score(prev):
            by_client[client_key] = row

    # Totales sobre la vista deduplicada (1 fila por cliente).
    by_brand_rows = list(by_client.values())
    by_brand_rows.sort(key=_approval_row_score, reverse=True)
    totals["batches"] = len(by_brand_rows)
    for row in by_brand_rows:
        status = str(row.get("status") or "")
        if status == "confirmed":
            totals["confirmed"] += 1
            totals["piloto_actions"] += int(row.get("piloto_count") or 0)
            totals["self_actions"] += int(row.get("self_count") or 0)
            if int(row.get("piloto_count") or 0) > 0:
                totals["with_piloto"] += 1
                if row.get("brand_id"):
                    brands_with_piloto.add(str(row["brand_id"]))
        elif status == "pending":
            totals["pending"] += 1
    totals["brands_with_piloto"] = len(brands_with_piloto)
    totals["clients_pending"] = sum(1 for r in by_brand_rows if r.get("status") == "pending")
    totals["clients_confirmed"] = sum(1 for r in by_brand_rows if r.get("status") == "confirmed")
    return {
        "days": days,
        # `rows` también deduplicado: el panel de control usa esta lista.
        "totals": totals,
        "rows": by_brand_rows,
        "by_brand": by_brand_rows,
        "by_client": by_brand_rows,
    }


def metrics_for_piloto_mails(db: Session, *, days: int = 30) -> Dict[str, Any]:
    from datetime import timedelta

    from app.dashboard.models import EmailDelivery
    from app.email_stats.service import stats

    raw = stats(
        db,
        days=days,
        template=None,
        include_tests=True,
        include_operator=True,
        include_upcoming=False,
        recent_limit=40,
    )
    # Totales solo de templates del piloto (Mail 1 + auditoría + credibilidad).
    totals = {"sent": 0, "delivered": 0, "opened": 0, "clicked": 0, "bounced": 0, "opens_total": 0, "clicks_total": 0}
    for row in raw.get("recent") or []:
        if (row.get("template") or "") not in PILOTO_TEMPLATES:
            continue
        totals["sent"] += 1
        if row.get("delivered_at") or row.get("last_event") in ("delivered", "opened", "clicked"):
            totals["delivered"] += 1
        if row.get("opened_at") or row.get("last_event") in ("opened", "clicked"):
            totals["opened"] += 1
        if row.get("clicked_at") or row.get("last_event") == "clicked":
            totals["clicked"] += 1
        totals["opens_total"] += int(row.get("open_count") or 0)
        totals["clicks_total"] += int(row.get("click_count") or 0)

    owner_map = _owner_email_to_brands(db)
    sends = (
        db.query(PilotoMailSend)
        .filter(PilotoMailSend.mail_key.in_(sorted(PILOTO_MAIL_KEYS)))
        .order_by(PilotoMailSend.sent_at.desc())
        .limit(60)
        .all()
    )
    brand_names = _brand_names_map(db, [s.brand_id for s in sends])
    provider_ids = [s.provider_id for s in sends if s.provider_id]
    deliveries_by_pid: Dict[str, Any] = {}
    if provider_ids:
        for row in db.query(EmailDelivery).filter(EmailDelivery.provider_id.in_(provider_ids)).all():
            deliveries_by_pid[row.provider_id] = row

    piloto_sends: List[Dict[str, Any]] = []
    seen_pids: set[str] = set()
    for s in sends:
        if s.provider_id:
            seen_pids.add(s.provider_id)
        delivery = deliveries_by_pid.get(s.provider_id or "") or _find_delivery_for_send(db, s)
        eng = _delivery_engagement(delivery)
        snap = s.payload_snapshot if isinstance(s.payload_snapshot, dict) else {}
        resolved_id, resolved_name = _pick_brand_for_email(
            db,
            to_email=s.to_email or "",
            brand_id=s.brand_id or "",
            subject=str(s.subject or ""),
            by_owner=owner_map,
        )
        brand_name = (
            (snap.get("brand_name") if isinstance(snap.get("brand_name"), str) else None)
            or resolved_name
            or brand_names.get(s.brand_id)
            or s.brand_id
        )
        html, html_source = _html_from_send_snapshot(s)
        brand_ok = _subject_matches_brand(str(s.subject or ""), str(brand_name or ""))
        delivered_ok = bool(
            eng.get("delivered_at")
            or eng.get("opened_at")
            or eng.get("last_event") in ("delivered", "opened", "clicked")
            or s.status == "sent"
        )
        piloto_sends.append(
            {
                "id": s.id,
                "brand_id": resolved_id or s.brand_id,
                "brand_name": brand_name,
                "mail_key": s.mail_key,
                "mail_label": _mail_label(s.mail_key),
                "to_email": s.to_email,
                "subject": s.subject,
                "status": s.status,
                "provider_id": s.provider_id,
                "sent_at": s.sent_at.isoformat() if s.sent_at else None,
                "error_message": s.error_message,
                "has_html": bool(html),
                "html_source": html_source if html else "missing",
                "brand_match": brand_ok,
                "delivery_ok": delivered_ok and s.status != "failed",
                **eng,
            }
        )

    # Tabla por cliente × mail (todos los templates del piloto).
    since = _utc_now() - timedelta(days=max(1, min(int(days), 365)))
    delivery_rows = (
        db.query(EmailDelivery)
        .filter(
            EmailDelivery.template.in_(sorted(PILOTO_TEMPLATES)),
            EmailDelivery.sent_at >= since,
        )
        .order_by(EmailDelivery.sent_at.desc())
        .all()
    )
    brand_names.update(_brand_names_map(db, [r.brand_id for r in delivery_rows if r.brand_id]))

    # Recuperar envíos viejos (antes de guardar PilotoMailSend) desde EmailDelivery.
    for row in delivery_rows:
        if row.provider_id and row.provider_id in seen_pids:
            continue
        mail_key = _mail_key_for_template(str(row.template or ""))
        eng = _delivery_engagement(row)
        resolved_id, resolved_name = _pick_brand_for_email(
            db,
            to_email=row.to_email or "",
            brand_id=row.brand_id or "",
            subject=str(row.subject or ""),
            by_owner=owner_map,
        )
        # Si hay un PilotoMailSend gemelo por provider, preferí ese id (trae HTML).
        twin = None
        if row.provider_id:
            twin = (
                db.query(PilotoMailSend)
                .filter(PilotoMailSend.provider_id == row.provider_id)
                .first()
            )
        html = ""
        html_source = "missing"
        send_id = f"ed:{row.provider_id or row.id}"
        if twin is not None:
            send_id = twin.id
            html, html_source = _html_from_send_snapshot(twin)
        brand_ok = _subject_matches_brand(str(row.subject or ""), resolved_name)
        delivered_ok = bool(
            eng.get("delivered_at")
            or eng.get("opened_at")
            or eng.get("last_event") in ("delivered", "opened", "clicked")
        )
        piloto_sends.append(
            {
                "id": send_id,
                "brand_id": resolved_id,
                "brand_name": resolved_name,
                "mail_key": mail_key,
                "mail_label": _mail_label(mail_key),
                "to_email": row.to_email,
                "subject": row.subject,
                "status": row.last_event or "sent",
                "provider_id": row.provider_id,
                "sent_at": row.sent_at.isoformat() if row.sent_at else None,
                "error_message": None,
                "detail_kind": "delivery" if twin is None else "send",
                "has_html": bool(html),
                "html_source": html_source if html else "missing",
                "brand_match": brand_ok,
                "delivery_ok": delivered_ok,
                **eng,
            }
        )
        if row.provider_id:
            seen_pids.add(row.provider_id)

    piloto_sends.sort(key=lambda r: str(r.get("sent_at") or ""), reverse=True)
    piloto_sends = piloto_sends[:40]

    # Unificar por email: mismo destinatario = 1 cliente (todos los mails del piloto).
    buckets: Dict[str, Dict[str, Any]] = {}
    for row in delivery_rows:
        to_email = (row.to_email or "").strip().lower()
        if not to_email:
            continue
        mail_key = _mail_key_for_template(str(row.template or ""))
        resolved_id, resolved_name = _pick_brand_for_email(
            db,
            to_email=to_email,
            brand_id=row.brand_id or "",
            subject=str(row.subject or ""),
            by_owner=owner_map,
        )
        key = to_email
        if key not in buckets:
            buckets[key] = {
                "brand_id": resolved_id,
                "brand_name": resolved_name,
                "to_email": to_email,
                "mail_keys": [],
                "mail_labels": [],
                "_bucket": {
                    "sent": 0,
                    "delivered": 0,
                    "opened": 0,
                    "clicked": 0,
                    "bounced": 0,
                    "opens_total": 0,
                    "clicks_total": 0,
                },
            }
        else:
            # Preferí un brand_id/nombre concreto si el bucket todavía era solo el email.
            if not buckets[key].get("brand_id") and resolved_id:
                buckets[key]["brand_id"] = resolved_id
                buckets[key]["brand_name"] = resolved_name
            elif resolved_name and buckets[key].get("brand_name") in (None, "", to_email):
                buckets[key]["brand_name"] = resolved_name
            elif (
                resolved_name
                and resolved_name != to_email
                and buckets[key].get("brand_name") == to_email
            ):
                buckets[key]["brand_name"] = resolved_name
                if resolved_id:
                    buckets[key]["brand_id"] = resolved_id
        if mail_key and mail_key not in buckets[key]["mail_keys"]:
            buckets[key]["mail_keys"].append(mail_key)
            buckets[key]["mail_labels"].append(_mail_label(mail_key))
        _add_delivery_to_bucket(buckets[key]["_bucket"], row)

    approvals = _approvals_snapshot(db, days=max(int(days), 90))
    approval_by_brand = {
        str(row.get("brand_id") or ""): row
        for row in (approvals.get("by_client") or approvals.get("by_brand") or [])
        if row.get("brand_id")
    }
    approval_by_email = {
        str(row.get("to_email") or "").strip().lower(): row
        for row in (approvals.get("by_client") or approvals.get("by_brand") or [])
        if row.get("to_email")
    }

    by_client = []
    for item in buckets.values():
        b = item["_bucket"]
        den = b["delivered"] or b["sent"]
        to_email = str(item.get("to_email") or "").strip().lower()
        approval = approval_by_email.get(to_email) or approval_by_brand.get(
            str(item.get("brand_id") or "")
        )
        # Si el nombre quedó como el email, reintentá con el mapa de dueños / envíos.
        brand_name = item.get("brand_name") or to_email
        brand_id = item.get("brand_id")
        if brand_name in (None, "", to_email):
            resolved_id, resolved_name = _pick_brand_for_email(
                db,
                to_email=to_email,
                brand_id=str(brand_id or ""),
                subject="",
                by_owner=owner_map,
            )
            if resolved_name and resolved_name != to_email:
                brand_name = resolved_name
            if resolved_id:
                brand_id = resolved_id
        mail_keys = list(item.get("mail_keys") or [])
        mail_labels = list(item.get("mail_labels") or [])
        by_client.append(
            {
                "brand_id": brand_id,
                "brand_name": brand_name,
                "to_email": to_email or None,
                "mail_key": mail_keys[0] if mail_keys else None,
                "mail_keys": mail_keys,
                "mail_label": " · ".join(mail_labels) if mail_labels else "Mail",
                "mail_labels": mail_labels,
                **b,
                "open_rate": _pct(b["opened"], den),
                "click_rate": _pct(b["clicked"], den),
                "ctor": _pct(b["clicked"], b["opened"]),
                "approval_status": (approval or {}).get("status") or "none",
                "piloto_actions_count": int((approval or {}).get("piloto_count") or 0),
                "self_actions_count": int((approval or {}).get("self_count") or 0),
                "piloto_actions": list((approval or {}).get("piloto_actions") or []),
                "proposed_actions_count": int((approval or {}).get("proposed_count") or 0),
                "approval_confirmed_at": (approval or {}).get("confirmed_at"),
            }
        )
    by_client.sort(key=lambda r: (-int(r.get("sent") or 0), str(r.get("brand_name") or "")))

    # Totales reales desde delivery_rows (más fiel que recent).
    totals = {"sent": 0, "delivered": 0, "opened": 0, "clicked": 0, "bounced": 0, "opens_total": 0, "clicks_total": 0}
    for row in delivery_rows:
        _add_delivery_to_bucket(totals, row)

    return {
        "template": "piloto_*",
        "days": days,
        "totals": totals,
        "recent_deliveries": [r for r in (raw.get("recent") or []) if (r.get("template") or "") in PILOTO_TEMPLATES][:30],
        "by_client": by_client,
        "piloto_sends": piloto_sends,
        "approvals": approvals,
    }


def get_piloto_send_detail(db: Session, send_id: str) -> Dict[str, Any]:
    """Detalle de un envío: engagement Resend + HTML (snapshot o rebuild)."""
    sid = (send_id or "").strip()
    delivery_row = None
    send: Optional[PilotoMailSend] = None

    if sid.startswith("ed:"):
        from app.dashboard.models import EmailDelivery

        pid = sid[3:].strip()
        if pid:
            delivery_row = db.query(EmailDelivery).filter(EmailDelivery.provider_id == pid).first()
            if delivery_row is None and len(pid) <= 36:
                delivery_row = db.query(EmailDelivery).filter(EmailDelivery.id == pid).first()
        if delivery_row is None:
            raise ValueError("Envío no encontrado")
        if delivery_row.provider_id:
            send = (
                db.query(PilotoMailSend)
                .filter(PilotoMailSend.provider_id == delivery_row.provider_id)
                .first()
            )
        if send is None and delivery_row.to_email:
            mail_key = _mail_key_for_template(str(delivery_row.template or ""))
            q = db.query(PilotoMailSend).filter(
                PilotoMailSend.to_email == (delivery_row.to_email or "").strip().lower(),
                PilotoMailSend.mail_key == mail_key,
            )
            if delivery_row.brand_id:
                q = q.filter(PilotoMailSend.brand_id == delivery_row.brand_id)
            send = q.order_by(PilotoMailSend.sent_at.desc()).first()
    else:
        send = db.query(PilotoMailSend).filter(PilotoMailSend.id == sid).first() if sid else None
        if send is None:
            raise ValueError("Envío no encontrado")
        delivery_row = _find_delivery_for_send(db, send)

    if send is None and delivery_row is None:
        raise ValueError("Envío no encontrado")

    to_email = (send.to_email if send else None) or (delivery_row.to_email if delivery_row else "") or ""
    subject = (send.subject if send else None) or (delivery_row.subject if delivery_row else "") or ""
    mail_key = (send.mail_key if send else None) or _mail_key_for_template(
        str(getattr(delivery_row, "template", "") or "")
    )
    brand_id_hint = (send.brand_id if send else None) or (delivery_row.brand_id if delivery_row else "") or ""
    resolved_id, resolved_name = _pick_brand_for_email(
        db,
        to_email=to_email,
        brand_id=brand_id_hint,
        subject=subject,
    )
    snap = send.payload_snapshot if send and isinstance(send.payload_snapshot, dict) else {}
    brand_name = (
        (snap.get("brand_name") if isinstance(snap.get("brand_name"), str) else None)
        or resolved_name
    )
    html, html_source = _html_from_send_snapshot(send)
    audit = snap.get("audit") if isinstance(snap.get("audit"), dict) else None
    if not html:
        html, html_source, rebuilt_audit = _rebuild_html_for_send(
            db,
            brand_id=resolved_id or brand_id_hint,
            mail_key=mail_key,
            to_email=to_email,
            subject=subject,
            brand_name=brand_name,
        )
        if rebuilt_audit and not audit:
            audit = rebuilt_audit
        # Persistí el HTML reconstruido para la próxima vez.
        if html and send is not None:
            next_snap = dict(snap)
            next_snap["html"] = html
            if brand_name:
                next_snap["brand_name"] = brand_name
            send.payload_snapshot = next_snap
            try:
                db.add(send)
                db.commit()
            except Exception:
                logger.debug("piloto_mails: no se pudo persistir HTML rebuild", exc_info=True)
                try:
                    db.rollback()
                except Exception:
                    pass

    eng = _delivery_engagement(delivery_row)
    brand_ok = _subject_matches_brand(subject, str(brand_name or ""))
    delivered_ok = bool(
        eng.get("delivered_at")
        or eng.get("opened_at")
        or eng.get("last_event") in ("delivered", "opened", "clicked")
        or (send and send.status == "sent")
    )
    return {
        "id": send.id if send is not None else sid,
        "brand_id": resolved_id or brand_id_hint or None,
        "brand_name": brand_name,
        "mail_key": mail_key,
        "mail_label": _mail_label(mail_key),
        "to_email": to_email,
        "subject": subject,
        "status": (send.status if send else None) or (delivery_row.last_event if delivery_row else None) or "sent",
        "provider_id": (send.provider_id if send else None) or (delivery_row.provider_id if delivery_row else None),
        "sent_at": (
            send.sent_at.isoformat()
            if send and send.sent_at
            else (delivery_row.sent_at.isoformat() if delivery_row and delivery_row.sent_at else None)
        ),
        "error_message": send.error_message if send else None,
        "html": html or "",
        "html_source": html_source if html else "missing",
        "has_html": bool(html),
        "brand_match": brand_ok,
        "delivery_ok": delivered_ok,
        "audit": audit,
        **eng,
    }
