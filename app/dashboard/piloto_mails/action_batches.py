"""Batches de acciones del piloto: token + choices piloto|self."""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode

from sqlalchemy.orm import Session

from app.dashboard.piloto_mails.models import PilotoActionBatch

logger = logging.getLogger(__name__)

CHOICE_PILOTO = "piloto"
CHOICE_SELF = "self"
VALID_CHOICES = frozenset({CHOICE_PILOTO, CHOICE_SELF})

ADMIN_TODO = "todo"
ADMIN_DONE = "done"
ADMIN_SKIP = "skip"
VALID_ADMIN_ACTIONS = frozenset({ADMIN_TODO, ADMIN_DONE, ADMIN_SKIP})
AUDIENCE_CLIENT = "client"
AUDIENCE_OPERATOR = "operator"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _signing_secret() -> bytes:
    raw = (
        os.getenv("PILOTO_ACTION_TOKEN_SECRET")
        or os.getenv("AUTOPILOT_CLIENT_TOKEN_SECRET")
        or os.getenv("CRON_SECRET")
        or "dev-piloto-actions"
    ).strip()
    return raw.encode("utf-8")


def _app_base_url() -> str:
    return (
        (os.getenv("BACKEND_URL") or os.getenv("APP_URL") or os.getenv("FRONTEND_URL") or "http://localhost:8000")
        .strip()
        .rstrip("/")
    )


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def normalize_batch_items(raw_items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    from app.dashboard.piloto_mails.owner_only import mark_owner_only

    out: List[Dict[str, Any]] = []
    for index, row in enumerate(raw_items or [], start=1):
        title = str(row.get("title") or "").strip()
        if not title:
            continue
        item_id = str(row.get("id") or f"item_{index}").strip() or f"item_{index}"
        cleaned = mark_owner_only(
            {
                "id": item_id,
                "title": title[:280],
                "result": str(row.get("result") or row.get("preview") or "").strip()[:2000],
                "severity": str(row.get("severity") or "").strip()[:24],
                "links": [str(u) for u in (row.get("links") or []) if str(u).startswith("http")][:8],
                "owner_only": bool(row.get("owner_only")),
            }
        )
        # Nota + título caben en el tope de result.
        cleaned["result"] = str(cleaned.get("result") or "")[:2200]
        out.append(cleaned)
    # Mismo orden que el mail: lo que hace el cliente queda al final.
    out.sort(key=lambda row: 1 if row.get("owner_only") else 0)
    return out


def expire_pending_batches(
    db: Session,
    *,
    brand_id: str,
    mail_kind: str = "",
) -> int:
    """Cierra lotes pending previos de la misma marca (y opcionalmente mismo mail_kind)."""
    q = db.query(PilotoActionBatch).filter(
        PilotoActionBatch.brand_id == brand_id,
        PilotoActionBatch.status == "pending",
    )
    kind = (mail_kind or "").strip().lower()
    if kind:
        q = q.filter(PilotoActionBatch.mail_kind == kind)
    n = 0
    for row in q.all():
        row.status = "expired"
        n += 1
    if n:
        db.commit()
    return n


ACHIEVED = "achieved"


def upsert_achieved_mention(
    db: Session,
    *,
    brand_id: str,
    items: List[Dict[str, Any]],
    to_email: str = "",
    mail_kind: str = "mencion",
) -> PilotoActionBatch:
    """Deja una sola mención ya publicada, visible en Accionables GEO. No pide aprobación."""
    cleaned = normalize_batch_items(items)
    if not cleaned:
        raise ValueError("Falta la mención para mostrar al cliente")
    kind = (mail_kind or "mencion").strip().lower()[:40] or "mencion"
    now = _utc_now()
    existing = (
        db.query(PilotoActionBatch)
        .filter(
            PilotoActionBatch.brand_id == brand_id,
            PilotoActionBatch.mail_kind == kind,
            PilotoActionBatch.status == ACHIEVED,
            PilotoActionBatch.audience == AUDIENCE_CLIENT,
        )
        .order_by(PilotoActionBatch.created_at.desc())
        .first()
    )
    if existing:
        existing.items = cleaned
        existing.to_email = (to_email or "").strip().lower()[:255] or existing.to_email
        existing.confirmed_at = now
        existing.token_expires_at = now + timedelta(days=365)
        db.commit()
        db.refresh(existing)
        return existing
    token = secrets.token_urlsafe(32)
    batch = PilotoActionBatch(
        id=str(uuid.uuid4()),
        brand_id=brand_id,
        mail_kind=kind,
        status=ACHIEVED,
        token_hash=_hash_token(token),
        token_expires_at=now + timedelta(days=365),
        items=cleaned,
        choices=None,
        admin_actions=None,
        audience=AUDIENCE_CLIENT,
        audit_snapshot=None,
        to_email=(to_email or "").strip().lower()[:255] or None,
        confirmed_at=now,
    )
    db.add(batch)
    db.commit()
    db.refresh(batch)
    return batch


def ensure_published_mention(db: Session, brand: Any) -> Optional[PilotoActionBatch]:
    """Deja visible la mención ya publicada para todos los usuarios de la marca."""
    from app.dashboard.piloto_mails.offsite_mentions import mention_for_brand

    mention = mention_for_brand(brand)
    if not mention or not str(mention.get("article_url") or "").startswith("http"):
        return None
    return upsert_achieved_mention(
        db,
        brand_id=str(getattr(brand, "id", "") or ""),
        items=[
            {
                "id": "mencion",
                "title": mention.get("article_title") or "Mención publicada",
                "result": mention.get("client_result") or "",
                "links": [mention["article_url"]],
            }
        ],
        mail_kind="mencion",
    )


def list_achieved_for_brand(
    db: Session,
    brand_id: str,
    *,
    limit: int = 10,
) -> List[PilotoActionBatch]:
    from sqlalchemy import or_

    return (
        db.query(PilotoActionBatch)
        .filter(
            PilotoActionBatch.brand_id == brand_id,
            PilotoActionBatch.status == ACHIEVED,
            or_(
                PilotoActionBatch.audience == AUDIENCE_CLIENT,
                PilotoActionBatch.audience.is_(None),
                PilotoActionBatch.audience == "",
            ),
        )
        .order_by(PilotoActionBatch.confirmed_at.desc(), PilotoActionBatch.created_at.desc())
        .limit(max(1, min(limit, 20)))
        .all()
    )


def create_action_batch(
    db: Session,
    *,
    brand_id: str,
    items: List[Dict[str, Any]],
    mail_kind: str = "auditoria",
    to_email: str = "",
    audit: Optional[Dict[str, Any]] = None,
    days: int = 14,
    audience: str = AUDIENCE_CLIENT,
    replace_pending: bool = True,
) -> Tuple[PilotoActionBatch, str]:
    cleaned = normalize_batch_items(items)
    if not cleaned:
        raise ValueError("Selecciona al menos una acción")
    kind = (mail_kind or "auditoria").strip().lower()[:40]
    if replace_pending:
        expire_pending_batches(db, brand_id=brand_id, mail_kind=kind)
    token = secrets.token_urlsafe(32)
    aud = (audience or AUDIENCE_CLIENT).strip().lower()[:24] or AUDIENCE_CLIENT
    batch = PilotoActionBatch(
        id=str(uuid.uuid4()),
        brand_id=brand_id,
        mail_kind=kind,
        status="pending",
        token_hash=_hash_token(token),
        token_expires_at=_utc_now() + timedelta(days=max(1, days)),
        items=cleaned,
        choices=None,
        admin_actions=None,
        audience=aud,
        audit_snapshot=audit if isinstance(audit, dict) else None,
        to_email=(to_email or "").strip().lower()[:255] or None,
    )
    db.add(batch)
    db.commit()
    db.refresh(batch)
    return batch, token


def approval_url(batch: PilotoActionBatch, token: str) -> str:
    q = urlencode({"batch_id": batch.id, "token": token})
    return f"{_app_base_url()}/public/piloto/aprobar?{q}"


def find_batch_by_token(db: Session, *, batch_id: str, token: str) -> Optional[PilotoActionBatch]:
    batch = db.query(PilotoActionBatch).filter(PilotoActionBatch.id == batch_id).first()
    if not batch or not token:
        return None
    if not hmac.compare_digest(batch.token_hash, _hash_token(token)):
        return None
    exp = batch.token_expires_at
    if exp is not None:
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp < _utc_now():
            if batch.status == "pending":
                batch.status = "expired"
                db.commit()
            return None
    return batch


def parse_choices(raw: Any, items: List[Dict[str, Any]]) -> Dict[str, str]:
    item_by_id = {str(row.get("id")): row for row in items if row.get("id")}
    src = raw if isinstance(raw, dict) else {}
    out: Dict[str, str] = {}
    for item_id, row in item_by_id.items():
        if row.get("owner_only"):
            out[item_id] = CHOICE_SELF
            continue
        value = str(src.get(item_id) or CHOICE_PILOTO).strip().lower()
        out[item_id] = value if value in VALID_CHOICES else CHOICE_PILOTO
    return out


def confirm_batch_choices(
    db: Session,
    batch: PilotoActionBatch,
    choices: Dict[str, str],
) -> PilotoActionBatch:
    if batch.status != "pending":
        raise ValueError("Este lote ya no acepta cambios")
    items = batch.items if isinstance(batch.items, list) else []
    cleaned = parse_choices(choices, items)
    if not cleaned:
        raise ValueError("Faltan las elecciones")
    batch.choices = cleaned
    batch.status = "confirmed"
    batch.confirmed_at = _utc_now()
    # Por defecto, lo que el cliente dejó al piloto queda en cola del operador.
    admin_actions: Dict[str, str] = {}
    for item_id, choice in cleaned.items():
        if choice == CHOICE_PILOTO:
            admin_actions[item_id] = ADMIN_TODO
    batch.admin_actions = admin_actions or None
    db.commit()
    db.refresh(batch)
    return batch


def summarize_choices(batch: PilotoActionBatch) -> Dict[str, Any]:
    items = batch.items if isinstance(batch.items, list) else []
    choices = batch.choices if isinstance(batch.choices, dict) else {}
    admin_actions = batch.admin_actions if isinstance(batch.admin_actions, dict) else {}
    piloto = []
    self_do = []
    owner_only = []
    admin_todo = []
    admin_done = []
    admin_skip = []
    for row in items:
        item_id = str(row.get("id") or "")
        title = str(row.get("title") or item_id)
        forced_self = bool(row.get("owner_only"))
        if forced_self or choices.get(item_id) == CHOICE_SELF:
            self_do.append(title)
            if forced_self:
                owner_only.append(title)
            continue
        piloto.append(title)
        state = str(admin_actions.get(item_id) or ADMIN_TODO).strip().lower()
        if state == ADMIN_DONE:
            admin_done.append(title)
        elif state == ADMIN_SKIP:
            admin_skip.append(title)
        else:
            admin_todo.append(title)
    return {
        "piloto": piloto,
        "self": self_do,
        "owner_only": owner_only,
        "admin_todo": admin_todo,
        "admin_done": admin_done,
        "admin_skip": admin_skip,
    }


def set_admin_item_action(
    db: Session,
    batch: PilotoActionBatch,
    *,
    item_id: str,
    action: str,
) -> PilotoActionBatch:
    """Operador marca una acción del piloto como hecha o saltada."""
    if batch.status != "confirmed":
        raise ValueError("Solo podés controlar lotes ya confirmados por el cliente")
    iid = str(item_id or "").strip()
    act = str(action or "").strip().lower()
    if act not in VALID_ADMIN_ACTIONS:
        raise ValueError("Acción inválida")
    items = batch.items if isinstance(batch.items, list) else []
    item_ids = {str(row.get("id") or "") for row in items if row.get("id")}
    if iid not in item_ids:
        raise ValueError("Ítem no encontrado en el lote")
    choices = batch.choices if isinstance(batch.choices, dict) else {}
    if choices.get(iid) == CHOICE_SELF:
        raise ValueError("Esa acción la hace el cliente; no entra en la cola del piloto")
    current = dict(batch.admin_actions) if isinstance(batch.admin_actions, dict) else {}
    current[iid] = act
    batch.admin_actions = current
    db.commit()
    db.refresh(batch)
    return batch


def dismiss_pending_batch(db: Session, batch: PilotoActionBatch) -> PilotoActionBatch:
    """Operador descarta un lote pending (p. ej. prueba) sin que el cliente elija."""
    if batch.status != "pending":
        raise ValueError("Solo se pueden descartar lotes pendientes")
    batch.status = "expired"
    db.commit()
    db.refresh(batch)
    return batch


def batch_to_dict(batch: PilotoActionBatch) -> Dict[str, Any]:
    summary = summarize_choices(batch) if batch.status == "confirmed" else None
    proposed = [
        str(row.get("title") or "").strip()
        for row in (batch.items if isinstance(batch.items, list) else [])
        if str(row.get("title") or "").strip()
    ]
    return {
        "id": batch.id,
        "brand_id": batch.brand_id,
        "mail_kind": batch.mail_kind,
        "status": batch.status,
        "audience": batch.audience,
        "items": batch.items if isinstance(batch.items, list) else [],
        "choices": batch.choices if isinstance(batch.choices, dict) else None,
        "admin_actions": batch.admin_actions if isinstance(batch.admin_actions, dict) else None,
        "audit_snapshot": batch.audit_snapshot if isinstance(batch.audit_snapshot, dict) else None,
        "to_email": batch.to_email,
        "confirmed_at": batch.confirmed_at.isoformat() if batch.confirmed_at else None,
        "created_at": batch.created_at.isoformat() if batch.created_at else None,
        "token_expires_at": batch.token_expires_at.isoformat() if batch.token_expires_at else None,
        "summary": summary,
        "proposed_actions": proposed if batch.status == "pending" else None,
    }


def _pending_batch_score(batch: PilotoActionBatch) -> Tuple[int, datetime]:
    """Más ítems gana; empate → el más reciente."""
    items = batch.items if isinstance(batch.items, list) else []
    created = batch.created_at or datetime.min.replace(tzinfo=timezone.utc)
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return (len(items), created)


def collapse_duplicate_pending_batches(db: Session, brand_id: str) -> int:
    """
    Si por error quedaron varios pending del mismo mail_kind para una marca,
    deja solo el más completo (más acciones) y, a igualdad, el más reciente.
    Los demás pasan a expired. Devuelve cuántos expiró.
    """
    from sqlalchemy import or_

    pending = (
        db.query(PilotoActionBatch)
        .filter(
            PilotoActionBatch.brand_id == brand_id,
            PilotoActionBatch.status == "pending",
            or_(
                PilotoActionBatch.audience == AUDIENCE_CLIENT,
                PilotoActionBatch.audience.is_(None),
                PilotoActionBatch.audience == "",
            ),
        )
        .all()
    )
    by_kind: Dict[str, List[PilotoActionBatch]] = {}
    for row in pending:
        kind = (row.mail_kind or "auditoria").strip().lower() or "auditoria"
        by_kind.setdefault(kind, []).append(row)

    expired = 0
    for rows in by_kind.values():
        if len(rows) <= 1:
            continue
        ranked = sorted(rows, key=_pending_batch_score, reverse=True)
        for loser in ranked[1:]:
            loser.status = "expired"
            expired += 1
    if expired:
        db.commit()
    return expired


def list_batches_for_brand(
    db: Session,
    brand_id: str,
    *,
    include_confirmed: bool = True,
    limit: int = 20,
    collapse_pending: bool = True,
) -> List[PilotoActionBatch]:
    if collapse_pending:
        collapse_duplicate_pending_batches(db, brand_id)
    q = (
        db.query(PilotoActionBatch)
        .filter(PilotoActionBatch.brand_id == brand_id)
        .order_by(PilotoActionBatch.created_at.desc())
    )
    # El cliente solo ve lotes reales (client) o legacy sin audience.
    from sqlalchemy import or_

    q = q.filter(
        or_(
            PilotoActionBatch.audience == AUDIENCE_CLIENT,
            PilotoActionBatch.audience.is_(None),
            PilotoActionBatch.audience == "",
        )
    )
    if not include_confirmed:
        q = q.filter(PilotoActionBatch.status == "pending")
    else:
        q = q.filter(PilotoActionBatch.status.in_(("pending", "confirmed")))
    return q.limit(max(1, min(limit, 50))).all()


def get_batch_for_brand(
    db: Session, *, brand_id: str, batch_id: str
) -> Optional[PilotoActionBatch]:
    return (
        db.query(PilotoActionBatch)
        .filter(PilotoActionBatch.id == batch_id, PilotoActionBatch.brand_id == brand_id)
        .first()
    )


def in_app_approval_url(*, batch_id: str = "") -> str:
    """CTA del mail: sección Accionables GEO → pestaña Piloto automático."""
    from app.public_env import get_app_url

    base = (
        (os.getenv("FRONTEND_URL") or get_app_url() or "https://app.crecerank.com")
        .strip()
        .rstrip("/")
    )
    q = urlencode({"tab": "piloto", **({"batch": batch_id} if batch_id else {})})
    return f"{base}/accionables-geo?{q}"


def notify_admin_after_confirm(
    db: Session,
    batch: PilotoActionBatch,
    *,
    actor_email: str = "",
) -> None:
    """Avisa al operador cuando el cliente confirma elecciones."""
    try:
        from app.auth.email_resend import notify_admin_piloto_action_choices
        from app.setup.brand_display import brand_display_name
        from app.setup.models import Brand

        brand = db.query(Brand).filter(Brand.id == batch.brand_id).first()
        brand_name = brand_display_name(db, brand) if brand else batch.brand_id
        summary = summarize_choices(batch)
        notify_admin_piloto_action_choices(
            brand_id=batch.brand_id,
            brand_name=brand_name or batch.brand_id,
            batch_id=batch.id,
            mail_kind=batch.mail_kind or "auditoria",
            actor_email=actor_email or (batch.to_email or ""),
            piloto_titles=summary.get("piloto") or [],
            self_titles=summary.get("self") or [],
        )
    except Exception:
        logger.exception("No se pudo avisar al admin del piloto batch %s", batch.id)
