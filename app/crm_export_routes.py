"""
Export de usuarios con teléfono para el CRM interno (crecerank-crm en SiteGround).

GET /internal/crm/users-with-phone
  Header: X-CRM-Secret: <CRM_EXPORT_SECRET>
  Solo lectura. Devuelve los usuarios que dejaron celular, con sus marcas,
  historial de análisis, facturas y su actividad (audit_events).

Secreto propio (CRM_EXPORT_SECRET), separado de CRON_SECRET: el CRM solo puede leer esto.
"""
from __future__ import annotations

import logging
import os
import secrets
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.audit.models import AuditEvent
from app.auth.models import User
from app.auth.signup_source import first_auth_action_by_user, signup_source_payload
from app.billing.models import SubscriptionInvoice
from app.dashboard.models import Scan
from app.database import get_db
from app.plans import effective_plan, plan_display_name
from app.setup.models import AnalysisPrompt, Brand

logger = logging.getLogger(__name__)
router = APIRouter()

MAX_SCANS_PER_BRAND = 40
MAX_EVENTS_PER_USER = 120
# Solo estas claves del detail de auditoría salen del backend (nada de tokens ni datos de pago).
_DETAIL_KEYS = ("url", "brand_url", "plan", "from_plan", "to_plan", "plan_code", "visibility_pct",
                "source", "scan_id", "brand_id", "prompts", "prompt_count", "provider", "amount_cents",
                "currency", "reason", "error")
_SKIP_ACTIONS_PREFIX = ("memory.", "admin.impersonate.", "client.")
_SKIP_CATEGORIES = ("user_bug", "security")


def _verify(request: Request) -> None:
    expected = (os.getenv("CRM_EXPORT_SECRET") or "").strip()
    if not expected:
        raise HTTPException(status_code=503, detail="CRM_EXPORT_SECRET no configurado en el servidor")
    got = (request.headers.get("x-crm-secret") or "").strip()
    if not got or not secrets.compare_digest(got, expected):
        raise HTTPException(status_code=403, detail="Secreto inválido")


def _iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _small_detail(detail: Any) -> Optional[dict]:
    if not isinstance(detail, dict):
        return None
    out = {k: detail[k] for k in _DETAIL_KEYS if k in detail and detail[k] not in (None, "", [], {})}
    for k, v in list(out.items()):
        if isinstance(v, str) and len(v) > 300:
            out[k] = v[:300]
    return out or None


@router.get("/users-with-phone")
def crm_users_with_phone(request: Request, db: Session = Depends(get_db)):
    _verify(request)

    users = (
        db.query(User)
        .filter(User.phone.isnot(None))
        .filter(User.phone != "")
        .order_by(User.created_at.desc())
        .all()
    )
    user_ids = [u.id for u in users]
    if not user_ids:
        return {"generated_at": _iso(datetime.now(timezone.utc)), "users": []}

    first_auth = first_auth_action_by_user(db, user_ids)

    # Marcas propias
    brands_by_user: dict[str, list[Brand]] = defaultdict(list)
    brands = db.query(Brand).filter(Brand.user_id.in_(user_ids)).order_by(Brand.created_at.asc()).all()
    for b in brands:
        brands_by_user[b.user_id].append(b)
    brand_ids = [b.id for b in brands]

    # Prompts vigentes por marca
    prompts_by_brand: dict[str, list[str]] = defaultdict(list)
    if brand_ids:
        for p in (
            db.query(AnalysisPrompt.brand_id, AnalysisPrompt.text)
            .filter(AnalysisPrompt.brand_id.in_(brand_ids))
            .filter(AnalysisPrompt.deleted_at.is_(None))
            .order_by(AnalysisPrompt.order.asc())
            .all()
        ):
            prompts_by_brand[p.brand_id].append(p.text)

    # Historial de análisis (sin columnas pesadas)
    scans_by_brand: dict[str, list[dict]] = defaultdict(list)
    if brand_ids:
        rows = (
            db.query(
                Scan.id, Scan.brand_id, Scan.started_at, Scan.finished_at, Scan.execution_status,
                Scan.visibility_pct, Scan.source, Scan.summary, Scan.analysis_prompt_text_at_scan,
            )
            .filter(Scan.brand_id.in_(brand_ids))
            .order_by(Scan.started_at.desc())
            .all()
        )
        for s in rows:
            lst = scans_by_brand[s.brand_id]
            if len(lst) >= MAX_SCANS_PER_BRAND:
                continue
            summary = s.summary if isinstance(s.summary, dict) else {}
            lst.append({
                "id": s.id,
                "started_at": _iso(s.started_at),
                "finished_at": _iso(s.finished_at),
                "status": s.execution_status or ("completed" if s.finished_at else None),
                "visibility_pct": round(float(s.visibility_pct), 1) if s.visibility_pct is not None else None,
                "source": s.source or "manual",
                "prompts_with_mention": summary.get("prompts_with_mention"),
                "total_prompts": summary.get("total_prompts"),
                "avg_position": summary.get("avg_position"),
                "prompts": [t for t in (s.analysis_prompt_text_at_scan or "").split("||") if t.strip()][:10],
            })

    # Facturas
    invoices_by_user: dict[str, list[dict]] = defaultdict(list)
    for inv in (
        db.query(SubscriptionInvoice)
        .filter(SubscriptionInvoice.user_id.in_(user_ids))
        .order_by(SubscriptionInvoice.issued_at.desc())
        .all()
    ):
        invoices_by_user[inv.user_id].append({
            "plan_code": inv.plan_code,
            "amount_cents": inv.amount_cents,
            "currency": inv.currency,
            "status": inv.status,
            "issued_at": _iso(inv.issued_at),
            "paid_at": _iso(inv.paid_at),
        })

    # Actividad (audit_events) donde el usuario actúa o es sujeto
    events_by_user: dict[str, list[dict]] = defaultdict(list)
    uid_set = set(user_ids)
    ev_rows = (
        db.query(AuditEvent)
        .filter(or_(AuditEvent.actor_user_id.in_(user_ids), AuditEvent.subject_user_id.in_(user_ids)))
        .order_by(AuditEvent.created_at.desc())
        .limit(len(user_ids) * MAX_EVENTS_PER_USER)
        .all()
    )
    for ev in ev_rows:
        if (ev.action or "").startswith(_SKIP_ACTIONS_PREFIX) or (ev.category or "") in _SKIP_CATEGORIES:
            continue
        owner = ev.subject_user_id if ev.subject_user_id in uid_set else ev.actor_user_id
        if owner not in uid_set:
            continue
        lst = events_by_user[owner]
        if len(lst) >= MAX_EVENTS_PER_USER:
            continue
        lst.append({
            "at": _iso(ev.created_at),
            "category": ev.category,
            "action": ev.action,
            "by_admin": bool(ev.actor_user_id and ev.actor_user_id != owner),
            "detail": _small_detail(ev.detail),
        })

    out = []
    for u in users:
        plan = effective_plan(u)
        u_brands = []
        for b in brands_by_user.get(u.id, []):
            scans = scans_by_brand.get(b.id, [])
            last_done = next((s for s in scans if s["visibility_pct"] is not None), None)
            u_brands.append({
                "id": b.id,
                "url": b.url,
                "name": b.official_name,
                "country_iso": b.country_iso,
                "created_at": _iso(b.created_at),
                "prompts": prompts_by_brand.get(b.id, []),
                "scan_count": len(scans),
                "last_visibility_pct": last_done["visibility_pct"] if last_done else None,
                "last_scan_at": (last_done["finished_at"] or last_done["started_at"]) if last_done else None,
                "scans": scans,
            })
        out.append({
            "id": u.id,
            "email": u.email,
            "name": u.name,
            "phone": (u.phone or "").strip(),
            "created_at": _iso(u.created_at),
            "plan": plan,
            "plan_name": plan_display_name(plan),
            "trial_ends_at": _iso(u.trial_ends_at),
            "has_payment_method": bool(u.payment_method_summary or u.payment_method_external_id),
            "onboarding_completed_at": _iso(u.post_registration_onboarding_completed_at),
            **signup_source_payload(u, first_auth_action=first_auth.get(u.id)),
            "brands": u_brands,
            "invoices": invoices_by_user.get(u.id, []),
            "events": events_by_user.get(u.id, []),
        })

    logger.info("crm_export users_with_phone=%s", len(out))
    return {"generated_at": _iso(datetime.now(timezone.utc)), "users": out}
