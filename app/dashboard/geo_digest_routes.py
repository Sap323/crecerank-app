"""Admin REST para el Digest GEO (testing → mail)."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.models import User
from app.auth.routes import get_real_actor_user
from app.dashboard import geo_digest_service as svc
from app.dashboard.geo_digest_email import TOPICS, build_all_topic_emails, build_topic_email
from app.database import get_db
from app.plans import is_platform_admin
from app.setup.context import ensure_brand_accessible, get_active_brand
from app.setup.models import Brand

router = APIRouter(prefix="/admin/testing/geo-digest", tags=["geo-digest"])


class GenerateBody(BaseModel):
    brand_id: str = Field("", max_length=64)


class ItemPatchBody(BaseModel):
    done: Optional[bool] = None
    dismissed: Optional[bool] = None
    include_in_email: Optional[bool] = None


class SendBody(BaseModel):
    brand_id: str = Field("", max_length=64)
    # "me" → al admin que dispara; "owner" → al dueño de la marca; o un email explícito.
    to: str = Field("me", max_length=255)
    test: bool = True
    # technical | ugc | content | directories | all (4 mails separados) | combined (uno solo)
    topic: str = Field("all", max_length=16)
    # Preview/test: pie de trial (días + CTA a Pagos) aunque el dueño sea admin/pago.
    as_trial: bool = False


def _require_admin(real: User) -> None:
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")


def _resolve_brand(db: Session, user: User, brand_id: str) -> Brand:
    bid = (brand_id or "").strip()
    if bid:
        selected = ensure_brand_accessible(db, user.id, bid)
        if not selected:
            raise HTTPException(status_code=404, detail="Marca no encontrada o sin acceso")
        return selected
    selected = get_active_brand(db, user)
    if not selected:
        raise HTTPException(status_code=404, detail="El usuario no tiene marcas")
    return selected


@router.get("/site-access")
def geo_digest_site_access(
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    """Home de cada marca: 200 usable o no. No genera el digest."""
    _require_admin(real)
    return svc.brand_site_access(db)


@router.get("/runs")
def geo_digest_runs(
    brand_id: str = Query("", max_length=64),
    limit: int = Query(12, ge=1, le=50),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    _require_admin(real)
    brand = _resolve_brand(db, real, brand_id)
    out = svc.list_runs(db, brand, limit=limit)
    out["latest"] = svc.latest_run(db, brand)
    out["owner_email"] = svc.owner_email_for_brand(db, brand)
    return out


@router.get("/runs/{run_id}")
def geo_digest_run(
    run_id: str,
    brand_id: str = Query("", max_length=64),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    _require_admin(real)
    brand = _resolve_brand(db, real, brand_id)
    try:
        return svc.get_run(db, brand, run_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.post("/generate")
def geo_digest_generate(
    body: GenerateBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    _require_admin(real)
    brand = _resolve_brand(db, real, body.brand_id)
    try:
        return svc.start_generate(db, brand, admin_user_id=real.id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.delete("/runs/{run_id}")
def geo_digest_delete(
    run_id: str,
    brand_id: str = Query("", max_length=64),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    _require_admin(real)
    brand = _resolve_brand(db, real, brand_id)
    try:
        svc.delete_run(db, brand, run_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"ok": True}


@router.patch("/items/{item_id}")
def geo_digest_patch_item(
    item_id: str,
    body: ItemPatchBody,
    brand_id: str = Query("", max_length=64),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    _require_admin(real)
    brand = _resolve_brand(db, real, brand_id)
    try:
        return svc.patch_item(
            db,
            brand,
            item_id,
            done=body.done,
            dismissed=body.dismissed,
            include_in_email=body.include_in_email,
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.get("/runs/{run_id}/email-preview", response_class=HTMLResponse)
def geo_digest_email_preview(
    run_id: str,
    brand_id: str = Query("", max_length=64),
    format: str = Query("html", max_length=8),
    # technical | ugc | content | directories | all (combinado). format=json&topic=each → los 4 por separado.
    topic: str = Query("all", max_length=16),
    as_trial: bool = Query(False),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    _require_admin(real)
    brand = _resolve_brand(db, real, brand_id)
    try:
        payload = svc.get_run(db, brand, run_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    if payload.get("status") != svc.STATUS_DONE:
        raise HTTPException(status_code=409, detail="El digest todavía no terminó")
    if as_trial:
        payload = svc.with_recipient_context(payload, None, as_trial=True)
    from fastapi.responses import JSONResponse

    if topic == "each":
        if format != "json":
            raise HTTPException(status_code=400, detail="topic=each requiere format=json")
        return JSONResponse({"emails": build_all_topic_emails(payload)})
    if topic not in TOPICS and topic != "all":
        raise HTTPException(status_code=400, detail="Tema desconocido")
    mail = build_topic_email(payload, topic)
    if format == "json":
        return JSONResponse(mail)
    if format == "text":
        return HTMLResponse(content=f"<pre style='white-space:pre-wrap;font-family:ui-monospace,monospace'>{mail['text']}</pre>")
    return HTMLResponse(content=mail["html"])


@router.post("/runs/{run_id}/send")
def geo_digest_send(
    run_id: str,
    body: SendBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    _require_admin(real)
    brand = _resolve_brand(db, real, body.brand_id)
    to = (body.to or "me").strip()
    if to == "me":
        to_email = (real.email or "").strip()
    elif to == "owner":
        to_email = svc.owner_email_for_brand(db, brand)
    else:
        to_email = to
    if not to_email or "@" not in to_email:
        raise HTTPException(status_code=400, detail="Destinatario inválido")
    try:
        return svc.send_digest_email(
            db,
            brand,
            run_id,
            to_email=to_email,
            test=body.test,
            topic=body.topic,
            as_trial=body.as_trial,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
