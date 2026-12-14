"""Encolar un análisis GEO para una marca (misma lógica que POST /dashboard/run)."""
from __future__ import annotations

import logging
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.auth.models import User
from app.auth.service import user_has_any_completed_scan
from app.dashboard.models import Scan
from app.dashboard.run_scan import (
    abandon_stale_in_progress_scans_for_brand,
    analysis_prompt_snapshot_from_brand,
    prompts_for_scan_execution,
)
from app.plans import (
    is_platform_admin,
    is_trial_plan_user,
)
from app.setup.brand_access import brand_role_for_user, can_run_scans, user_for_plan_limits
from app.setup.context import list_variation_strings_for_brand_id
from app.setup.models import Brand

logger = logging.getLogger(__name__)


def resolve_fast_scan_flag(*, owner: User, requested: bool, actor: User) -> bool:
    """Análisis manual (requested) siempre es fast_scan. Sin pedido, solo el trial lo usa.

    El cron diario no pasa por acá: crea el scan con fast_scan solo para prueba.
    """
    del actor
    if bool(requested):
        return True
    return is_trial_plan_user(owner)


def enqueue_brand_scan(
    db: Session,
    *,
    user: User,
    real: User,
    brand: Brand,
    skip_role_check: bool = False,
    skip_trial_limit: bool = False,
    native_free: bool = False,
    fast_scan: bool = False,
    prompt_set: str = "primary",
) -> Scan:
    """Crea un Scan en cola para la marca. No llama try_start_next_queued_scan."""
    if not skip_role_check:
        role = brand_role_for_user(db, user.id, brand.id)
        if not role or not can_run_scans(role):
            raise HTTPException(
                status_code=403,
                detail="Solo el dueño de la marca o un dueño invitado pueden ejecutar un análisis.",
            )
    try:
        abandon_stale_in_progress_scans_for_brand(db, brand.id)
    except Exception:
        logger.exception("abandon_stale (enqueue) falló brand_id=%s", brand.id)
        try:
            db.rollback()
        except Exception:
            pass
    from app.dashboard.prompt_sets import normalize_prompt_set

    wanted_set = normalize_prompt_set(prompt_set)
    try:
        prompts = prompts_for_scan_execution(db, brand, prompt_set=wanted_set)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if not prompts:
        raise HTTPException(status_code=400, detail="No analysis prompts configured")
    if not list_variation_strings_for_brand_id(db, brand.id):
        raise HTTPException(status_code=400, detail="No brand variations configured")

    from app.setup.analysis_provider_pref import assert_brand_scan_providers_configured

    assert_brand_scan_providers_configured(db, brand)

    owner_plan_user = user_for_plan_limits(db, user, brand)
    if (
        not skip_trial_limit
        and not native_free
        and not is_platform_admin(real)
        and is_trial_plan_user(owner_plan_user)
        and user_has_any_completed_scan(db, owner_plan_user.id)
    ):
        raise HTTPException(status_code=403, detail="TRIAL_ONE_SCAN_LIMIT")

    want_fast = resolve_fast_scan_flag(owner=owner_plan_user, requested=bool(fast_scan), actor=real)
    scan = Scan(
        brand_id=brand.id,
        brand_url_at_scan=(brand.url or "").strip() or None,
        analysis_prompt_text_at_scan=analysis_prompt_snapshot_from_brand(
            db, brand, prompt_set=wanted_set
        ),
        execution_status="queued",
        fast_scan=want_fast,
        prompt_set=wanted_set,
    )
    db.add(scan)
    db.commit()
    db.refresh(scan)
    record_audit_event(
        category="scan",
        action="scan.started",
        actor_user_id=real.id,
        subject_user_id=owner_plan_user.id,
        resource_type="scan",
        resource_id=scan.id,
        detail={"brand_id": brand.id, "prompt_set": wanted_set},
    )
    return scan


def prompt_sets_to_enqueue(db: Session, brand: Brand) -> list[str]:
    """Primario si hay prompts incluidos. Secundario además, si el dueño es admin y hay alguno."""
    from app.dashboard.prompt_sets import included_prompt_sets
    from app.dashboard.run_scan import _brand_owner_is_admin_plan

    return included_prompt_sets(
        brand.analysis_prompts,
        owner_is_admin=_brand_owner_is_admin_plan(db, brand),
    )


def enqueue_brand_analysis_sets(
    db: Session,
    *,
    user: User,
    real: User,
    brand: Brand,
    skip_role_check: bool = False,
    skip_trial_limit: bool = False,
    native_free: bool = False,
    fast_scan: bool = False,
) -> list[Scan]:
    """Encola el scan primario y, si corresponde, el secundario. El primario va primero."""
    from app.dashboard.prompt_sets import PROMPT_SET_PRIMARY

    sets = prompt_sets_to_enqueue(db, brand)
    if not sets:
        sets = [PROMPT_SET_PRIMARY]
    scans: list[Scan] = []
    for prompt_set in sets:
        scans.append(
            enqueue_brand_scan(
                db,
                user=user,
                real=real,
                brand=brand,
                skip_role_check=skip_role_check,
                skip_trial_limit=skip_trial_limit,
                native_free=native_free,
                fast_scan=fast_scan,
                prompt_set=prompt_set,
            )
        )
    return scans


def try_enqueue_brand_scan(
    db: Session,
    *,
    user: User,
    real: User,
    brand: Brand,
    skip_role_check: bool = False,
    skip_trial_limit: bool = False,
    native_free: bool = False,
) -> dict:
    """Como enqueue_brand_analysis_sets pero devuelve dict con ok/error (para lotes admin)."""
    from app.dashboard.prompt_sets import PROMPT_SET_PRIMARY, PROMPT_SET_SECONDARY, prompt_set_of

    try:
        scans = enqueue_brand_analysis_sets(
            db,
            user=user,
            real=real,
            brand=brand,
            skip_role_check=skip_role_check,
            skip_trial_limit=skip_trial_limit,
            native_free=native_free,
        )
        lead = next((s for s in scans if prompt_set_of(s) == PROMPT_SET_PRIMARY), scans[0])
        secondary = next((s for s in scans if prompt_set_of(s) == PROMPT_SET_SECONDARY), None)
        return {
            "brand_id": brand.id,
            "ok": True,
            "scan_id": lead.id,
            "secondary_scan_id": secondary.id if secondary else None,
            "scan_ids": [s.id for s in scans],
            "status": lead.execution_status or "queued",
        }
    except HTTPException as e:
        detail = e.detail if isinstance(e.detail, str) else str(e.detail)
        return {"brand_id": brand.id, "ok": False, "error": detail}
    except Exception as e:
        logger.exception("enqueue brand scan failed brand_id=%s", brand.id)
        return {"brand_id": brand.id, "ok": False, "error": str(e)}
