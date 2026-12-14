"""
Setup routes: Paso 1 (brand, country, keywords), Paso 2 (variations, prompts), multi-marca.
"""
import logging
import threading
from datetime import datetime, timezone
from typing import List, Optional, Set

logger = logging.getLogger(__name__)

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.orm.attributes import flag_modified
from pydantic import BaseModel, ConfigDict, Field

from app.database import get_db
from app.auth.routes import get_current_user, get_real_actor_user
from app.audit.service import record_audit_event
from app.audit.prompt_activity import latest_completed_scan_id
from app.auth.access import require_active_trial_or_paid
from app.auth.native_client import (
    is_ios_companion,
    is_native_free_client,
    limit_brands_for_ios_companion,
    max_brands_for_context,
    max_prompt_slots_for_context,
)
from app.auth.models import User
from app.auth.phone import COUNTRY_DIAL_CODES, normalize_phone_e164
from app.prompt_limits import (
    ANALYSIS_PROMPT_MIN_LEN,
    filter_suggested_prompt_strings,
    prompt_text_validation_error,
)
from app.setup.models import (
    Brand,
    BrandKeyword,
    BrandVariation,
    AnalysisPrompt,
    active_analysis_prompts,
)
from app.dashboard.models import Scan, ScanResult
from app.setup.brand_display import brand_display_name, latest_ai_display_names_for_brands
from app.setup.context import (
    get_active_brand,
    list_user_brands,
    ensure_brand_owned,
    ensure_brand_accessible,
    list_accessible_brands,
)
from app.setup.brand_access import (
    ROLE_OWNER,
    can_edit_brand_config,
    can_run_scans,
    get_accessible_brand,
    user_for_plan_limits,
    user_has_shared_brand_access,
)
from app.auth.service import user_has_any_completed_scan
from app.setup.brand_url_norm import brand_url_conflict_for_user, normalized_brand_url_key
from app.setup.brand_url_validate import validate_brand_url
from app.setup.analysis_provider_pref import (
    NEW_BRAND_DEFAULT_PROVIDERS,
    NEW_BRAND_DEFAULT_RUNS,
    analysis_list_pref_payload,
    analysis_provider_feature_enabled,
    available_providers_for_brand,
    get_brand_analysis_providers,
    set_brand_analysis_providers,
    set_brand_runs_per_llm,
)
from app.dashboard.llm_scan_config import get_brand_runs_per_llm
from app.setup.ai_logic import (
    suggest_brand_variations,
    suggest_analysis_prompts,
    suggest_analysis_prompts_count,
    suggest_keywords_from_url,
    fetch_page_title,
    COUNTRY_NAMES,
    apply_trial_brand_about_first_prompt,
    brand_name_for_about_prompt,
)
from app.plans import (
    PLAN_ADMIN,
    PLAN_PRUEBA,
    effective_plan,
    is_trial_plan_user,
    max_brands_for_plan,
    max_prompt_slots_for_user,
)
from app.dashboard.run_scan import (
    is_brand_append_busy,
    is_brand_prompt_recalc_busy,
    prompt_delete_recalc_background_task,
    set_brand_prompt_recalc_busy,
)

router = APIRouter(dependencies=[Depends(require_active_trial_or_paid)])

MAX_BRAND_KEYWORDS = 10
FIRST_SETUP_PROMPT_COUNT = 2


def _replace_brand_keywords(db: Session, brand: Brand, keywords: List[str]) -> List[str]:
    cleaned = _keywords_clean_limited(keywords)
    db.query(BrandKeyword).filter(BrandKeyword.brand_id == brand.id).delete()
    for kw in cleaned:
        db.add(BrandKeyword(brand_id=brand.id, keyword=kw))
    return cleaned


def _keywords_or_extract_from_url(db: Session, brand: Brand, submitted: Optional[List[str]]) -> List[str]:
    submitted_clean = [x.strip() for x in (submitted or []) if (x or "").strip()]
    if submitted_clean:
        return _replace_brand_keywords(db, brand, submitted_clean)
    existing = [k.keyword for k in (brand.keywords or []) if (k.keyword or "").strip()]
    if existing:
        return existing
    try:
        extracted = suggest_keywords_from_url(brand.url, brand.country_iso, limit=8)
    except Exception:
        logger.exception("No se pudieron extraer keywords de %s", brand.url)
        extracted = []
    if extracted:
        return _replace_brand_keywords(db, brand, extracted)
    return []


def _round_visibility(value) -> Optional[float]:
    if value is None:
        return None
    try:
        return round(float(value), 1)
    except (TypeError, ValueError):
        return None


def _last_completed_scan_visibility_pct(db: Session, brand_id: str) -> Optional[float]:
    from app.dashboard.prompt_sets import PROMPT_SET_PRIMARY, prompt_set_column_equals

    s = (
        db.query(Scan)
        .filter(
            Scan.brand_id == brand_id,
            Scan.finished_at.isnot(None),
            prompt_set_column_equals(Scan.prompt_set, PROMPT_SET_PRIMARY),
        )
        .order_by(Scan.started_at.desc())
        .first()
    )
    if not s:
        return None
    return _round_visibility(s.visibility_pct)


def _last_primary_visibility_by_brand(db: Session, brand_ids: List[str]) -> dict:
    """Una consulta: visibilidad del último análisis primario de cada marca."""
    from sqlalchemy import func

    from app.dashboard.prompt_sets import PROMPT_SET_PRIMARY, prompt_set_column_equals

    ids = [bid for bid in brand_ids if bid]
    if not ids:
        return {}
    base = (
        db.query(Scan.brand_id, Scan.visibility_pct, Scan.started_at)
        .filter(
            Scan.brand_id.in_(ids),
            Scan.finished_at.isnot(None),
            prompt_set_column_equals(Scan.prompt_set, PROMPT_SET_PRIMARY),
        )
    )
    try:
        dialect = db.get_bind().dialect.name
    except Exception:
        dialect = ""
    if dialect == "postgresql":
        rows = (
            base.distinct(Scan.brand_id)
            .order_by(Scan.brand_id, Scan.started_at.desc())
            .all()
        )
    else:
        latest = (
            db.query(Scan.brand_id.label("brand_id"), func.max(Scan.started_at).label("started_at"))
            .filter(
                Scan.brand_id.in_(ids),
                Scan.finished_at.isnot(None),
                prompt_set_column_equals(Scan.prompt_set, PROMPT_SET_PRIMARY),
            )
            .group_by(Scan.brand_id)
            .subquery()
        )
        rows = (
            db.query(Scan.brand_id, Scan.visibility_pct, Scan.started_at)
            .join(
                latest,
                (Scan.brand_id == latest.c.brand_id) & (Scan.started_at == latest.c.started_at),
            )
            .filter(prompt_set_column_equals(Scan.prompt_set, PROMPT_SET_PRIMARY))
            .all()
        )
    out = {}
    for bid, vis, _started in rows:
        if bid in out:
            continue
        rounded = _round_visibility(vis)
        if rounded is not None:
            out[bid] = rounded
    return out


def _keywords_clean_limited(keywords: List[str]) -> List[str]:
    cleaned = [x.strip() for x in (keywords or []) if (x or "").strip()]
    if len(cleaned) > MAX_BRAND_KEYWORDS:
        raise HTTPException(
            status_code=400,
            detail=f"Como máximo {MAX_BRAND_KEYWORDS} palabras clave.",
        )
    return cleaned


class Step1Body(BaseModel):
    model_config = ConfigDict(extra="ignore")

    url: str
    country_iso: str
    keywords: List[str] = Field(default_factory=list)
    phone: Optional[str] = None
    phone_country_iso: Optional[str] = None
    analysis_providers: Optional[List[str]] = None
    runs_per_llm: Optional[int] = None


class VariationsBody(BaseModel):
    variations: List[str]


class PromptLine(BaseModel):
    text: str = ""
    included_in_scan: bool = True
    id: Optional[str] = Field(default=None)
    prompt_set: str = "primary"


class PromptsBody(BaseModel):
    prompts: List[PromptLine]


class MovePromptSetBody(BaseModel):
    prompt_ids: List[str] = Field(default_factory=list)
    prompt_set: str = "primary"


class DashboardVisibilityOverrideBody(BaseModel):
    """null o ausente en JSON: quitar override y volver al % del análisis."""

    visibility_pct: Optional[float] = None


class OfficialNameBody(BaseModel):
    """Cadena vacía borra el nombre y vuelve al comportamiento por defecto."""

    official_name: str = ""


class AnalysisProviderBody(BaseModel):
    """LLM del plan y/o corridas por prompt; persiste en el dueño de la marca."""

    provider: Optional[str] = None
    providers: Optional[List[str]] = None
    runs_per_llm: Optional[int] = None


class ActiveBrandBody(BaseModel):
    brand_id: str


class NewBrandBody(BaseModel):
    url: str
    country_iso: str
    keywords: List[str] = Field(default_factory=list)
    analysis_providers: Optional[List[str]] = None
    runs_per_llm: Optional[int] = None


class UrlBrandHintsBody(BaseModel):
    url: str
    country_iso: str = "AR"


class ValidateBrandUrlBody(BaseModel):
    url: str


def _assert_brand_url_allowed(url_stripped: str) -> None:
    ok, detail = validate_brand_url(url_stripped)
    if not ok:
        raise HTTPException(status_code=400, detail=detail)


def _apply_brand_creation_analysis_providers(
    db: Session,
    user: User,
    brand: Brand,
    providers: Optional[List[str]],
    runs_per_llm: Optional[int] = None,
    *,
    apply_defaults: bool = False,
) -> None:
    """Plan admin: prefs al crear marca. Si no vienen en el body, ChatGPT + AI Overview + Gemini y 2 corridas."""
    if not analysis_provider_feature_enabled(user):
        return
    if providers is not None:
        set_brand_analysis_providers(db, user, brand, providers)
    elif apply_defaults:
        set_brand_analysis_providers(db, user, brand, list(NEW_BRAND_DEFAULT_PROVIDERS))
    if runs_per_llm is not None:
        set_brand_runs_per_llm(db, user, brand, runs_per_llm)
    elif apply_defaults:
        set_brand_runs_per_llm(db, user, brand, NEW_BRAND_DEFAULT_RUNS)


def _admin_analysis_pref_payload(db: Session, brand: Brand, owner_u: User) -> dict:
    if not analysis_provider_feature_enabled(owner_u):
        return {}
    providers = get_brand_analysis_providers(db, brand)
    return {
        "analysis_providers": providers,
        "analysis_provider": providers[0] if providers else None,
        "available_analysis_providers": available_providers_for_brand(db, brand),
        "scan_llm_configured": bool(providers),
        "runs_per_llm": get_brand_runs_per_llm(brand, plan=effective_plan(owner_u), db=db),
    }


def _sync_analysis_prompt_rows_legacy(
    db: Session,
    brand: Brand,
    trimmed: List[PromptLine],
    existing: List[AnalysisPrompt],
    *,
    allow_secondary: bool = False,
) -> List[str]:
    """Sincronización por posición (Setup sin ids). Devuelve ids de prompts eliminados."""
    removed_ids: List[str] = []
    if len(existing) > len(trimmed):
        removed_ids = [p.id for p in existing[len(trimmed) :]]
    for i, row in enumerate(trimmed):
        text = (row.text or "").strip()
        if i < len(existing):
            existing[i].text = text
            existing[i].order = i
            existing[i].included_in_scan = bool(row.included_in_scan)
            existing[i].prompt_set = _stored_prompt_set(row, allow_secondary=allow_secondary)
        else:
            db.add(
                AnalysisPrompt(
                    brand_id=brand.id,
                    text=text,
                    order=i,
                    included_in_scan=bool(row.included_in_scan),
                    prompt_set=_stored_prompt_set(row, allow_secondary=allow_secondary),
                )
            )
    if len(existing) > len(trimmed):
        now = datetime.now(timezone.utc)
        for p in existing[len(trimmed) :]:
            if (p.text or "").strip():
                p.deleted_at = now
            else:
                # Filas vacías: sin texto ni resultados, no aportan al historial de borrados.
                db.delete(p)
    return removed_ids


def _sync_analysis_prompt_rows_by_id(
    db: Session,
    brand: Brand,
    trimmed: List[PromptLine],
    existing: List[AnalysisPrompt],
    *,
    allow_secondary: bool = False,
) -> List[str]:
    """Sincronización por id (borrar prompts intermedios). Devuelve ids eliminados."""
    by_id = {p.id: p for p in existing}
    to_keep: Set[str] = set()
    new_prompts: List[AnalysisPrompt] = []

    for i, row in enumerate(trimmed):
        text = (row.text or "").strip()
        rid = (row.id or "").strip() or None
        if rid:
            p = by_id.get(rid)
            if not p or p.brand_id != brand.id:
                raise HTTPException(status_code=400, detail="Prompt inválido o no pertenece a la marca.")
            if not text:
                # Borrado: el cliente omitió el prompt o envió id sin texto (p. ej. eliminar desde /prompts).
                continue
            p.text = text
            p.order = i
            p.included_in_scan = bool(row.included_in_scan)
            p.prompt_set = _stored_prompt_set(row, allow_secondary=allow_secondary)
            to_keep.add(rid)
        elif text:
            np = AnalysisPrompt(
                brand_id=brand.id,
                text=text,
                order=i,
                included_in_scan=bool(row.included_in_scan),
                prompt_set=_stored_prompt_set(row, allow_secondary=allow_secondary),
            )
            db.add(np)
            new_prompts.append(np)

    db.flush()
    for np in new_prompts:
        to_keep.add(np.id)

    removed_ids = [p.id for p in existing if p.id not in to_keep]
    now = datetime.now(timezone.utc)
    for p in existing:
        if p.id not in to_keep:
            if (p.text or "").strip():
                p.deleted_at = now
            else:
                # Filas vacías: sin texto ni resultados, no aportan al historial de borrados.
                db.delete(p)
    return removed_ids


def _stored_prompt_set(row: PromptLine, *, allow_secondary: bool) -> str:
    from app.dashboard.prompt_sets import coerce_prompt_set

    return coerce_prompt_set(getattr(row, "prompt_set", None), allow_secondary=allow_secondary)


def _sync_analysis_prompt_rows(
    db: Session,
    brand: Brand,
    rows: List[PromptLine],
    max_slots: int,
    *,
    allow_secondary: bool = False,
) -> List[str]:
    """Recorta a max_slots. Con `id` en alguna fila: modo por id; si no, modo legacy por posición."""
    trimmed = rows[:max_slots]
    existing = active_analysis_prompts(brand)
    use_id_mode = any((getattr(pl, "id", None) or "").strip() for pl in trimmed)
    if use_id_mode:
        return _sync_analysis_prompt_rows_by_id(
            db, brand, trimmed, existing, allow_secondary=allow_secondary
        )
    return _sync_analysis_prompt_rows_legacy(
        db, brand, trimmed, existing, allow_secondary=allow_secondary
    )


def _maybe_trial_brand_first_prompt(
    db: Session,
    user: User,
    brand: Brand,
    prompts: List[str],
    variations: Optional[List[str]] = None,
) -> List[str]:
    """Plan Prueba: el primer prompt recomendado pregunta por la marca. El resto no cambia."""
    owner = user_for_plan_limits(db, user, brand)
    if not is_trial_plan_user(owner):
        return prompts
    return apply_trial_brand_about_first_prompt(
        prompts,
        brand_name_for_about_prompt(brand, variations),
        country_iso=brand.country_iso,
    )


def _legacy_sync_texts_only(db: Session, brand: Brand, texts: List[str], max_slots: int, _plan: str) -> None:
    """Compat: lista de strings → todos incluidos en el análisis."""
    rows = [PromptLine(text=t, included_in_scan=True) for t in texts]
    _sync_analysis_prompt_rows(db, brand, rows, max_slots)


# --- Marcas ---


@router.get("/brands")
def list_brands(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    accessible = list_accessible_brands(db, user.id)
    if is_ios_companion(request):
        accessible = limit_brands_for_ios_companion(accessible, getattr(user, "active_brand_id", None))
    if not accessible:
        active_id = getattr(user, "active_brand_id", None)
        plan = effective_plan(user)
        return {
            "brands": [],
            "active_brand_id": active_id,
            "max_brands": max_brands_for_context(request, user),
            "plan": plan,
            "native_app_free": is_native_free_client(request),
        }
    ids = [ab.brand.id for ab in accessible]
    loaded = (
        db.query(Brand)
        .options(joinedload(Brand.variations))
        .filter(Brand.id.in_(ids))
        .all()
    )
    by_id = {b.id: b for b in loaded}
    active_id = getattr(user, "active_brand_id", None)
    plan = effective_plan(user)
    ai_names = latest_ai_display_names_for_brands(db, ids)
    owner_ids = list({b.user_id for b in by_id.values() if getattr(b, "user_id", None)})
    owners = (
        {u.id: u for u in db.query(User).filter(User.id.in_(owner_ids)).all()}
        if owner_ids
        else {}
    )
    admin_brand_ids = [
        b.id
        for b in by_id.values()
        if effective_plan(owners.get(b.user_id) or user) == PLAN_ADMIN
    ]
    visibility_by_brand = _last_primary_visibility_by_brand(db, admin_brand_ids)
    out_brands = []
    for ab in accessible:
        b = by_id.get(ab.brand.id) or ab.brand
        row = {
            "id": b.id,
            "url": b.url,
            "official_name": (getattr(b, "official_name", None) or "").strip() or None,
            "display_name": brand_display_name(
                db, b, ai_name=ai_names.get(b.id), ai_resolved=True
            ),
            "country_iso": b.country_iso,
            "is_active": b.id == active_id,
            "variations": [v.variation for v in (b.variations or [])],
            "access_role": ab.role,
            "is_shared": ab.role != ROLE_OWNER,
        }
        owner_u = owners.get(getattr(b, "user_id", None)) or user
        if effective_plan(owner_u) == PLAN_ADMIN:
            row["dashboard_visibility_override_pct"] = getattr(b, "dashboard_visibility_override_pct", None)
            row["last_scan_visibility_pct"] = visibility_by_brand.get(b.id)
        if analysis_provider_feature_enabled(owner_u):
            row.update(analysis_list_pref_payload(b, owner_u))
        out_brands.append(row)
    payload = {
        "brands": out_brands,
        "active_brand_id": active_id,
        "max_brands": max_brands_for_context(request, user),
        "plan": plan,
        "native_app_free": is_native_free_client(request),
    }
    if analysis_provider_feature_enabled(user):
        payload["analysis_provider_feature_enabled"] = True
    return payload


def _set_active_brand(
    body: ActiveBrandBody,
    db: Session,
    user: User,
):
    b = ensure_brand_accessible(db, user.id, body.brand_id)
    if not b:
        raise HTTPException(status_code=404, detail="Marca no encontrada")
    user.active_brand_id = b.id
    db.commit()
    return {"ok": True, "active_brand_id": b.id}


@router.put("/active-brand")
def set_active_brand_put(
    body: ActiveBrandBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return _set_active_brand(body, db, user)


@router.post("/active-brand")
def set_active_brand_post(
    body: ActiveBrandBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Mismo comportamiento que PUT; algunos proxies/CDN bloquean PUT."""
    return _set_active_brand(body, db, user)


def _step1_trial_new_brand_forbidden() -> HTTPException:
    return HTTPException(
        status_code=403,
        detail="En el plan de prueba no podés crear marcas nuevas por acá. Usá Configuración para tu proyecto o pasá a Inicial o Profesional en Perfil.",
    )


def _step1_brand_limit_reached(plan: str, limit: int) -> HTTPException:
    if plan == PLAN_PRUEBA:
        return HTTPException(
            status_code=400,
            detail="En el plan de prueba no podés agregar otra marca. Contratá Inicial o Profesional en Perfil.",
        )
    return HTTPException(
        status_code=400,
        detail=f"Tu plan permite hasta {limit} marca(s). Mejorá tu plan para agregar más.",
    )


@router.post("/brands")
def create_brand(
    body: NewBrandBody,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    plan = effective_plan(user)
    native_free = is_native_free_client(request)
    if not native_free and plan == PLAN_PRUEBA:
        raise _step1_trial_new_brand_forbidden()
    limit = max_brands_for_context(request, user)
    count = db.query(Brand).filter(Brand.user_id == user.id).count()
    if count >= limit:
        raise _step1_brand_limit_reached(plan, limit)
    url_stripped = body.url.strip()
    if not url_stripped:
        raise HTTPException(status_code=400, detail="Completa la URL de la marca.")
    if not normalized_brand_url_key(url_stripped):
        raise HTTPException(status_code=400, detail="URL inválida.")
    _assert_brand_url_allowed(url_stripped)
    conflict = brand_url_conflict_for_user(db, user.id, url_stripped)
    if conflict:
        raise HTTPException(
            status_code=400,
            detail="Ya tienes un proyecto con ese sitio (misma URL o dominio). Cada marca debe ser un sitio distinto.",
        )
    brand = Brand(
        user_id=user.id,
        url=url_stripped,
        country_iso=body.country_iso.upper()[:2],
    )
    db.add(brand)
    db.flush()
    _keywords_or_extract_from_url(db, brand, body.keywords)
    db.commit()
    db.refresh(brand)
    _apply_brand_creation_analysis_providers(
        db, user, brand, body.analysis_providers, body.runs_per_llm, apply_defaults=True
    )
    # No cambiar active_brand_id: agregar marca no debe mover el contexto del dashboard;
    # el front puede llamar PUT /setup/active-brand si el usuario va a configurar esa marca.
    return {"brand_id": brand.id, "url": brand.url, "country_iso": brand.country_iso}


@router.delete("/brands/{brand_id}")
def delete_brand(
    brand_id: str,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Elimina una marca del usuario y reasigna la activa si hace falta."""
    if not is_native_free_client(request) and effective_plan(user) == PLAN_PRUEBA:
        raise HTTPException(
            status_code=403,
            detail="En el plan de prueba no podés eliminar marcas.",
        )
    brand = ensure_brand_owned(db, user.id, brand_id)
    if not brand:
        raise HTTPException(status_code=404, detail="Marca no encontrada")
    others = [b for b in list_user_brands(db, user.id) if b.id != brand_id]
    if getattr(user, "active_brand_id", None) == brand_id:
        user.active_brand_id = others[0].id if others else None
    db.delete(brand)
    db.commit()
    db.refresh(user)
    return {"ok": True, "active_brand_id": getattr(user, "active_brand_id", None)}


# --- Paso 1 ---


def _phone_required_for_new_registration(db: Session, user: User) -> bool:
    """El celular se pide (y es obligatorio) hasta el primer análisis o un acceso compartido."""
    if (user.phone or "").strip():
        return False
    if user_has_any_completed_scan(db, user.id):
        return False
    if user_has_shared_brand_access(db, user.id):
        return False
    return True


def _apply_user_phone_if_needed(
    db: Session,
    user: User,
    country_iso: str,
    phone_input: Optional[str],
    phone_country_iso: Optional[str] = None,
) -> None:
    """Guarda el celular del alta. Obligatorio si todavía se lo pedimos en el setup."""
    if (user.phone or "").strip():
        return
    if not (phone_input or "").strip():
        if _phone_required_for_new_registration(db, user):
            raise HTTPException(status_code=400, detail="Ingresa tu número de celular.")
        return
    dial_iso = (phone_country_iso or country_iso or "").strip().upper()[:2] or country_iso
    e164, err = normalize_phone_e164(dial_iso, phone_input)
    if err:
        raise HTTPException(status_code=400, detail=err)
    user.phone = e164
    db.flush()
    try:
        from app.integrations.mailerlite import schedule_mailerlite_sync_for_user

        schedule_mailerlite_sync_for_user(user)
    except Exception:
        logger.exception("MailerLite sync tras guardar teléfono falló para %s", user.email)


@router.get("/countries")
def list_countries():
    return [
        {"code": k, "name": v, "dial_code": COUNTRY_DIAL_CODES.get(k, "")}
        for k, v in sorted(COUNTRY_NAMES.items())
    ]


@router.post("/brand")
def create_or_update_brand_step1(
    body: Step1Body,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    Sin marca activa: crea la primera y la activa.
    Con marca activa y mismo sitio (mismo dominio normalizado): actualiza URL/país/keywords de esa marca.
    Con marca activa y otro sitio: crea una marca nueva (límites de plan como POST /setup/brands),
    activa la nueva y no modifica la marca anterior.
    """
    url_stripped = body.url.strip()
    if not url_stripped:
        raise HTTPException(status_code=400, detail="Completa la URL de la marca.")
    if not normalized_brand_url_key(url_stripped):
        raise HTTPException(status_code=400, detail="URL inválida.")

    brand = get_active_brand(db, user)
    created_new = False
    should_validate_url = True
    if brand:
        same_domain = normalized_brand_url_key(brand.url) == normalized_brand_url_key(url_stripped)
        url_unchanged = (brand.url or "").strip() == url_stripped
        should_validate_url = not (same_domain and url_unchanged)
    if should_validate_url:
        _assert_brand_url_allowed(url_stripped)

    native_free = is_native_free_client(request)
    if not brand:
        plan = effective_plan(user)
        if db.query(Brand).filter(Brand.user_id == user.id).count() >= max_brands_for_context(request, user):
            raise HTTPException(status_code=400, detail="Límite de marcas alcanzado")
        conflict = brand_url_conflict_for_user(db, user.id, url_stripped)
        if conflict:
            raise HTTPException(
                status_code=400,
                detail="Ya tienes un proyecto con ese sitio (misma URL o dominio). Cada marca debe ser un sitio distinto.",
            )
        brand = Brand(user_id=user.id, url=url_stripped, country_iso=body.country_iso.upper()[:2])
        db.add(brand)
        db.flush()
        user.active_brand_id = brand.id
        created_new = True
    else:
        old_key = normalized_brand_url_key(brand.url)
        new_key = normalized_brand_url_key(url_stripped)
        if old_key == new_key:
            conflict = brand_url_conflict_for_user(
                db, user.id, url_stripped, exclude_brand_id=brand.id
            )
            if conflict:
                raise HTTPException(
                    status_code=400,
                    detail="Ya tienes otro proyecto con ese sitio (misma URL o dominio). Elige una URL distinta o cambia de marca activa.",
                )
            cc_new = body.country_iso.upper()[:2]
            url_changed = brand.url != url_stripped
            country_changed = brand.country_iso != cc_new
            brand.url = url_stripped
            brand.country_iso = cc_new
            if url_changed or country_changed:
                brand.ahrefs_cache = None
                flag_modified(brand, "ahrefs_cache")
        else:
            plan = effective_plan(user)
            if not native_free and plan == PLAN_PRUEBA:
                raise _step1_trial_new_brand_forbidden()
            limit = max_brands_for_context(request, user)
            count = db.query(Brand).filter(Brand.user_id == user.id).count()
            if count >= limit:
                raise _step1_brand_limit_reached(plan, limit)
            conflict = brand_url_conflict_for_user(db, user.id, url_stripped)
            if conflict:
                raise HTTPException(
                    status_code=400,
                    detail="Ya tienes un proyecto con ese sitio (misma URL o dominio). Cada marca debe ser un sitio distinto.",
                )
            new_brand = Brand(
                user_id=user.id,
                url=url_stripped,
                country_iso=body.country_iso.upper()[:2],
            )
            db.add(new_brand)
            db.flush()
            user.active_brand_id = new_brand.id
            brand = new_brand
            created_new = True
    _apply_user_phone_if_needed(
        db, user, body.country_iso, body.phone, body.phone_country_iso
    )
    keywords_limited = _keywords_or_extract_from_url(db, brand, body.keywords)
    db.commit()
    db.refresh(brand)
    _apply_brand_creation_analysis_providers(
        db,
        user,
        brand,
        body.analysis_providers,
        body.runs_per_llm,
        apply_defaults=created_new,
    )
    return {"brand_id": brand.id, "url": brand.url, "country_iso": brand.country_iso, "keywords": keywords_limited}


@router.get("/brand")
def get_brand(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No brand configured")
    ab = get_accessible_brand(db, user.id, brand.id)
    role = ab.role if ab else ROLE_OWNER
    keywords = [k.keyword for k in brand.keywords]
    variations = [v.variation for v in brand.variations]
    prompts = [
        {
            "id": p.id,
            "text": p.text,
            "order": p.order,
            "included_in_scan": getattr(p, "included_in_scan", True),
            "prompt_set": getattr(p, "prompt_set", None) or "primary",
        }
        for p in active_analysis_prompts(brand)
    ]
    plan_user = user_for_plan_limits(db, user, brand)
    plan = effective_plan(plan_user)
    out = {
        "brand_id": brand.id,
        "url": brand.url,
        "official_name": (getattr(brand, "official_name", None) or "").strip() or None,
        "country_iso": brand.country_iso,
        "keywords": keywords,
        "variations": variations,
        "prompts": prompts,
        "plan": plan,
        "max_prompt_slots": max_prompt_slots_for_context(request, plan_user),
        "is_admin_plan": plan == PLAN_ADMIN,
        "access_role": role,
        "can_edit_brand": can_edit_brand_config(role),
        "can_run_scans": can_run_scans(role),
    }
    if plan == PLAN_ADMIN:
        out["dashboard_visibility_override_pct"] = getattr(brand, "dashboard_visibility_override_pct", None)
        out["last_scan_visibility_pct"] = _last_completed_scan_visibility_pct(db, brand.id)
        owner_u = user_for_plan_limits(db, user, brand)
        out.update(_admin_analysis_pref_payload(db, brand, owner_u))
    return out


@router.patch("/brands/{brand_id}/official-name")
def patch_brand_official_name(
    brand_id: str,
    body: OfficialNameBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    bid = (brand_id or "").strip()
    ab = get_accessible_brand(db, user.id, bid)
    if not ab or not can_edit_brand_config(ab.role):
        raise HTTPException(status_code=404, detail="Marca no encontrada")
    brand = ab.brand
    raw = (body.official_name or "").strip()
    if len(raw) > 200:
        raise HTTPException(
            status_code=400,
            detail="El nombre oficial no puede superar 200 caracteres.",
        )
    brand.official_name = raw or None
    db.commit()
    db.refresh(brand)
    return {
        "ok": True,
        "official_name": (brand.official_name or "").strip() or None,
    }


@router.patch("/brands/{brand_id}/dashboard-visibility-override")
def patch_dashboard_visibility_override(
    brand_id: str,
    body: DashboardVisibilityOverrideBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    bid = (brand_id or "").strip()
    brand = ensure_brand_owned(db, user.id, bid)
    if not brand:
        raise HTTPException(status_code=404, detail="Marca no encontrada")
    owner_u = user_for_plan_limits(db, user, brand)
    if effective_plan(owner_u) != PLAN_ADMIN:
        raise HTTPException(status_code=403, detail="Solo plan Admin")
    if body.visibility_pct is None:
        brand.dashboard_visibility_override_pct = None
    else:
        try:
            v = float(body.visibility_pct)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Valor inválido")
        if v < 0 or v > 100:
            raise HTTPException(status_code=400, detail="La visibilidad debe estar entre 0 y 100")
        brand.dashboard_visibility_override_pct = round(v, 1)
    db.commit()
    db.refresh(brand)
    return {
        "ok": True,
        "dashboard_visibility_override_pct": brand.dashboard_visibility_override_pct,
        "last_scan_visibility_pct": _last_completed_scan_visibility_pct(db, brand.id),
    }


@router.patch("/brands/{brand_id}/analysis-provider")
def patch_brand_analysis_provider(
    brand_id: str,
    body: AnalysisProviderBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    bid = (brand_id or "").strip()
    ab = get_accessible_brand(db, user.id, bid)
    if not ab:
        raise HTTPException(status_code=404, detail="Marca no encontrada")
    has_providers = body.providers is not None or body.provider is not None
    if not has_providers and body.runs_per_llm is None:
        raise HTTPException(status_code=400, detail="Elegí al menos un LLM para analizar.")
    providers = get_brand_analysis_providers(db, ab.brand)
    if has_providers:
        if body.providers is not None:
            providers = set_brand_analysis_providers(db, user, ab.brand, body.providers)
        else:
            providers = set_brand_analysis_providers(db, user, ab.brand, body.provider)
    runs = get_brand_runs_per_llm(ab.brand, plan=effective_plan(user), db=db)
    if body.runs_per_llm is not None:
        runs = set_brand_runs_per_llm(db, user, ab.brand, body.runs_per_llm)
    payload = {
        "ok": True,
        "analysis_providers": providers,
        "analysis_provider": providers[0] if providers else None,
        "available_analysis_providers": available_providers_for_brand(db, ab.brand),
        "scan_llm_configured": bool(providers),
        "runs_per_llm": runs,
    }
    return payload


# --- Paso 2: suggest and update ---


@router.post("/validate-brand-url")
def validate_brand_url_endpoint(
    body: ValidateBrandUrlBody,
    user: User = Depends(get_current_user),
):
    """Comprueba que la URL sea un sitio propio accesible (sin persistir)."""
    ok, detail = validate_brand_url((body.url or "").strip())
    if ok:
        return {"ok": True}
    return {"ok": False, "detail": detail}


@router.post("/url-brand-hints")
def url_brand_hints(
    body: UrlBrandHintsBody,
    user: User = Depends(get_current_user),
):
    """Título SEO de la URL + variantes de marca (OpenAI), sin persistir."""
    url = (body.url or "").strip()
    if not url:
        raise HTTPException(status_code=400, detail="Completa la URL.")
    title = fetch_page_title(url)
    variations = suggest_brand_variations(url, body.country_iso.upper()[:2], page_title=title)
    return {"page_title": title, "variations": variations}


@router.post("/suggest")
def suggest_variations_and_prompts(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="Configure brand first (Paso 1)")
    ab = get_accessible_brand(db, user.id, brand.id)
    if not ab or not can_edit_brand_config(ab.role):
        raise HTTPException(status_code=403, detail="No tenés permiso para modificar esta marca.")
    n_prompts = min(FIRST_SETUP_PROMPT_COUNT, max_prompt_slots_for_context(request, user))
    keywords_clean = _keywords_or_extract_from_url(db, brand, None)
    title = fetch_page_title(brand.url)
    variations = suggest_brand_variations(brand.url, brand.country_iso, page_title=title)
    raw_prompts = suggest_analysis_prompts_count(
        keywords_clean, brand.country_iso, n_prompts, url=brand.url
    )
    prompts = filter_suggested_prompt_strings(raw_prompts)
    prompts = _maybe_trial_brand_first_prompt(db, user, brand, prompts, variations)
    if keywords_clean and not prompts:
        raise HTTPException(
            status_code=400,
            detail=(
                "Las sugerencias automáticas no cumplen la longitud mínima por prompt "
                f"({ANALYSIS_PROMPT_MIN_LEN} caracteres). Probá otras palabras clave o escribí los prompts a mano."
            ),
        )
    db.query(BrandVariation).filter(BrandVariation.brand_id == brand.id).delete()
    for v in variations:
        db.add(BrandVariation(brand_id=brand.id, variation=v))
    rows = [PromptLine(text=p, included_in_scan=True) for p in prompts]
    _sync_analysis_prompt_rows(db, brand, rows, n_prompts)
    db.commit()
    db.refresh(brand)
    return {
        "variations": variations,
        "prompts": [
            {"text": r.text, "order": i, "included_in_scan": r.included_in_scan}
            for i, r in enumerate(rows)
        ],
    }


@router.post("/suggest-prompt")
def suggest_prompt_only(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="Configure brand first (Paso 1)")
    ab = get_accessible_brand(db, user.id, brand.id)
    if not ab or not can_edit_brand_config(ab.role):
        raise HTTPException(status_code=403, detail="No tenés permiso para modificar esta marca.")
    n_prompts = min(FIRST_SETUP_PROMPT_COUNT, max_prompt_slots_for_context(request, user))
    keywords_clean = _keywords_or_extract_from_url(db, brand, None)
    raw_prompts = suggest_analysis_prompts_count(
        keywords_clean, brand.country_iso, n_prompts, url=brand.url
    )
    prompts = filter_suggested_prompt_strings(raw_prompts)
    prompts = _maybe_trial_brand_first_prompt(db, user, brand, prompts)
    if keywords_clean and not prompts:
        raise HTTPException(
            status_code=400,
            detail=(
                "Las sugerencias automáticas no cumplen la longitud mínima por prompt "
                f"({ANALYSIS_PROMPT_MIN_LEN} caracteres). Probá otras palabras clave o escribí los prompts a mano."
            ),
        )
    existing = active_analysis_prompts(brand)
    preserved_included = [getattr(p, "included_in_scan", False) for p in existing[:n_prompts]]
    preserved_sets = [getattr(p, "prompt_set", None) or "primary" for p in existing[:n_prompts]]
    rows = []
    for i, t in enumerate(prompts):
        if i < len(preserved_included):
            inc = preserved_included[i]
            prompt_set = preserved_sets[i]
        else:
            inc = True
            prompt_set = "primary"
        rows.append(PromptLine(text=t, included_in_scan=inc, prompt_set=prompt_set))
    from app.dashboard.prompt_sets import viewer_may_use_secondary

    _sync_analysis_prompt_rows(
        db,
        brand,
        rows,
        n_prompts,
        allow_secondary=viewer_may_use_secondary(user),
    )
    db.commit()
    db.refresh(brand)
    return {
        "prompts": [
            {
                "text": p.text,
                "order": i,
                "included_in_scan": p.included_in_scan,
                "prompt_set": p.prompt_set,
            }
            for i, p in enumerate(rows)
        ]
    }


@router.get("/corpus-prompts")
def corpus_prompts_for_trial(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Prompts ya medidos para una cuenta de prueba. Vacío si no hay ranking de ese mes."""
    if not is_trial_plan_user(user):
        return {"ready": False, "rubro": None, "prompts": []}
    brand = get_active_brand(db, user)
    if not brand:
        return {"ready": False, "rubro": None, "prompts": []}
    from app.corpus.lookup import suggestions_for_keywords

    keywords = [row.keyword for row in brand.keywords]
    return suggestions_for_keywords(brand.country_iso, keywords)


@router.put("/brand/{brand_id}/variations")
def update_variations(
    brand_id: str,
    body: VariationsBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    from app.dashboard.recalc_mentions import (
        schedule_recalculate_mentions_for_brand_async,
        snapshot_variations_for_brand,
    )

    bid = (brand_id or "").strip()
    ab = get_accessible_brand(db, user.id, bid)
    if not ab or not can_edit_brand_config(ab.role):
        raise HTTPException(status_code=404, detail="Brand not found")
    brand = ab.brand
    old_snapshot = snapshot_variations_for_brand(db, brand_id)
    new_vars = [v.strip() for v in (body.variations or []) if v and str(v).strip()]
    if not new_vars:
        raise HTTPException(status_code=400, detail="Agregá al menos una variación de marca.")
    db.query(BrandVariation).filter(BrandVariation.brand_id == brand.id).delete(
        synchronize_session=False
    )
    for v in new_vars:
        db.add(BrandVariation(brand_id=brand.id, variation=v))
    db.commit()
    out: dict = {"variations": new_vars}
    if sorted(old_snapshot) != sorted(new_vars):
        try:
            schedule_recalculate_mentions_for_brand_async(brand_id)
            out["mention_recalc"] = {"status": "started"}
        except Exception:
            logger.exception("mention_recalc async no arrancó brand_id=%s", brand_id)
            out["mention_recalc"] = {"error": "recalc_start_failed"}
    return out


@router.put("/brand/{brand_id}/prompts")
def update_prompts(
    brand_id: str,
    body: PromptsBody,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    real: User = Depends(get_real_actor_user),
):
    bid = (brand_id or "").strip()
    ab = get_accessible_brand(db, user.id, bid)
    if not ab or not can_edit_brand_config(ab.role):
        raise HTTPException(status_code=404, detail="Brand not found")
    brand = ab.brand
    plan_user = user_for_plan_limits(db, user, brand)
    if is_brand_append_busy(brand.id):
        raise HTTPException(
            status_code=409,
            detail="Ya se está procesando un prompt adicional para esta marca.",
        )
    if is_brand_prompt_recalc_busy(brand.id):
        raise HTTPException(
            status_code=409,
            detail="Se están actualizando las métricas del análisis tras un cambio de prompts. Esperá unos segundos.",
        )
    max_slots = max_prompt_slots_for_context(request, plan_user)
    if effective_plan(plan_user) == PLAN_ADMIN:
        max_slots = max(max_slots, len(body.prompts))
    if len(body.prompts) > max_slots:
        raise HTTPException(
            status_code=400,
            detail=f"Tu plan permite hasta {max_slots} prompt(s) por marca.",
        )
    if body.prompts:
        has_included_with_text = any(
            (pl.text or "").strip() and bool(pl.included_in_scan) for pl in body.prompts
        )
        if not has_included_with_text:
            # Borrado total: [] o solo filas con id sin texto (eliminar desde /prompts).
            only_deletions = all(not (pl.text or "").strip() for pl in body.prompts)
            if not only_deletions:
                raise HTTPException(
                    status_code=400,
                    detail="Marcá al menos un prompt incluido en el análisis.",
                )
    for i, pl in enumerate(body.prompts):
        if (getattr(pl, "id", None) or "").strip() and not (pl.text or "").strip():
            continue
        err = prompt_text_validation_error(pl.text or "", line_index_1based=i + 1)
        if err:
            raise HTTPException(status_code=400, detail=err)
    from app.dashboard.prompt_sets import viewer_may_use_secondary

    before_ids = {p.id for p in brand.analysis_prompts if p.deleted_at is None}
    before_sets = {
        p.id: (getattr(p, "prompt_set", None) or "primary")
        for p in brand.analysis_prompts
        if p.deleted_at is None
    }
    removed_ids = _sync_analysis_prompt_rows(
        db,
        brand,
        body.prompts,
        max_slots,
        allow_secondary=viewer_may_use_secondary(user),
    )
    # Soft delete: los análisis viejos conservan resultados y % original. Solo el último
    # análisis completado se recalcula sin los prompts borrados.
    scan_ids_to_refresh: Set[str] = set()
    if removed_ids:
        from app.dashboard.prompt_sets import PROMPT_SET_PRIMARY, PROMPT_SET_SECONDARY

        for prompt_set in (PROMPT_SET_PRIMARY, PROMPT_SET_SECONDARY):
            latest_sid = latest_completed_scan_id(db, brand.id, prompt_set=prompt_set)
            if latest_sid and (
                db.query(ScanResult.id)
                .filter(ScanResult.scan_id == latest_sid, ScanResult.prompt_id.in_(removed_ids))
                .first()
            ):
                scan_ids_to_refresh.add(latest_sid)
    db.commit()
    db.refresh(brand)
    saved_early = (
        db.query(AnalysisPrompt)
        .filter(AnalysisPrompt.brand_id == brand.id, AnalysisPrompt.deleted_at.is_(None))
        .order_by(AnalysisPrompt.order)
        .all()
    )
    added_ids = [p.id for p in saved_early if p.id not in before_ids and (p.text or "").strip()]
    moved_set_ids = [
        p.id
        for p in saved_early
        if p.id in before_sets
        and (getattr(p, "prompt_set", None) or "primary") != before_sets[p.id]
        and (p.text or "").strip()
    ]
    if moved_set_ids:
        from app.dashboard.prompt_sets import PROMPT_SET_PRIMARY, PROMPT_SET_SECONDARY

        for prompt_set in (PROMPT_SET_PRIMARY, PROMPT_SET_SECONDARY):
            latest_sid = latest_completed_scan_id(db, brand.id, prompt_set=prompt_set)
            if latest_sid:
                scan_ids_to_refresh.add(latest_sid)
    if added_ids:
        scan_id_evt = latest_completed_scan_id(db, brand.id)
        record_audit_event(
            category="scan",
            action="scan.prompts_configured",
            actor_user_id=real.id,
            subject_user_id=user.id,
            resource_type="scan" if scan_id_evt else "brand",
            resource_id=scan_id_evt or brand.id,
            detail={
                "prompt_ids": added_ids,
                "count": len(added_ids),
                "brand_id": brand.id,
                "without_new_scan": True,
                "scan_id": scan_id_evt,
            },
        )
    if scan_ids_to_refresh:
        sids = list(scan_ids_to_refresh)
        set_brand_prompt_recalc_busy(brand.id, True)
        threading.Thread(
            target=prompt_delete_recalc_background_task,
            args=(sids, brand.id, moved_set_ids or None),
            daemon=True,
            name=f"prompt-del-recalc-{brand.id[:8]}",
        ).start()
    saved = (
        db.query(AnalysisPrompt)
        .filter(AnalysisPrompt.brand_id == brand.id, AnalysisPrompt.deleted_at.is_(None))
        .order_by(AnalysisPrompt.order)
        .all()
    )
    return {
        "prompts": [
            {
                "id": p.id,
                "text": p.text,
                "included_in_scan": p.included_in_scan,
                "order": p.order,
                "prompt_set": getattr(p, "prompt_set", None) or "primary",
            }
            for p in saved
        ]
    }


@router.post("/brand/{brand_id}/prompts/move-set")
def move_prompts_to_set(
    brand_id: str,
    body: MovePromptSetBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Mueve prompts ya guardados al otro set, sin borrar el resto ni lanzar un análisis."""
    from app.dashboard.prompt_sets import normalize_prompt_set, viewer_may_use_secondary

    if not viewer_may_use_secondary(user):
        raise HTTPException(status_code=403, detail="Solo el plan admin puede mover prompts de set.")
    bid = (brand_id or "").strip()
    ab = get_accessible_brand(db, user.id, bid)
    if not ab or not can_edit_brand_config(ab.role):
        raise HTTPException(status_code=404, detail="Brand not found")
    if is_brand_prompt_recalc_busy(ab.brand.id):
        raise HTTPException(
            status_code=409,
            detail="Se están actualizando las métricas del análisis tras un cambio de prompts. Espera unos segundos.",
        )
    ids = []
    seen = set()
    for raw in body.prompt_ids or []:
        pid = (raw or "").strip()
        if pid and pid not in seen:
            seen.add(pid)
            ids.append(pid)
    if not ids:
        raise HTTPException(status_code=400, detail="Seleccioná al menos un prompt.")
    target = normalize_prompt_set(body.prompt_set)
    rows = (
        db.query(AnalysisPrompt)
        .filter(
            AnalysisPrompt.brand_id == ab.brand.id,
            AnalysisPrompt.id.in_(ids),
            AnalysisPrompt.deleted_at.is_(None),
        )
        .all()
    )
    if len(rows) != len(ids):
        raise HTTPException(status_code=400, detail="Prompt inválido o no pertenece a la marca.")
    moved = 0
    for row in rows:
        if not (row.text or "").strip():
            continue
        row.prompt_set = target
        moved += 1
    moved_ids = [row.id for row in rows if (row.text or "").strip() and row.prompt_set == target]
    db.commit()
    # El último análisis de cada set deja de contar (o vuelve a contar) esos prompts.
    # El de destino recibe las respuestas que ya existían, sin un análisis nuevo.
    scan_ids_to_refresh: list[str] = []
    if moved_ids:
        from app.dashboard.prompt_sets import PROMPT_SET_PRIMARY, PROMPT_SET_SECONDARY

        for prompt_set in (PROMPT_SET_PRIMARY, PROMPT_SET_SECONDARY):
            latest_sid = latest_completed_scan_id(db, ab.brand.id, prompt_set=prompt_set)
            if latest_sid and latest_sid not in scan_ids_to_refresh:
                scan_ids_to_refresh.append(latest_sid)
    if scan_ids_to_refresh:
        set_brand_prompt_recalc_busy(ab.brand.id, True)
        threading.Thread(
            target=prompt_delete_recalc_background_task,
            args=(scan_ids_to_refresh, ab.brand.id, moved_ids),
            daemon=True,
            name=f"prompt-move-recalc-{ab.brand.id[:8]}",
        ).start()
    return {"ok": True, "moved": moved, "prompt_set": target}


@router.get("/brand/{brand_id}/prompts/deleted")
def list_deleted_prompts(
    brand_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    bid = (brand_id or "").strip()
    ab = get_accessible_brand(db, user.id, bid)
    if not ab:
        raise HTTPException(status_code=404, detail="Brand not found")
    rows = (
        db.query(AnalysisPrompt)
        .filter(AnalysisPrompt.brand_id == ab.brand.id, AnalysisPrompt.deleted_at.isnot(None))
        .order_by(AnalysisPrompt.deleted_at.desc())
        .all()
    )
    rows = [r for r in rows if (r.text or "").strip()]
    # Último análisis completado con resultados de cada prompt borrado → link «Ver análisis».
    last_scan_by_prompt: dict = {}
    ids = [r.id for r in rows]
    if ids:
        pairs = (
            db.query(ScanResult.prompt_id, Scan.id, Scan.started_at)
            .join(Scan, Scan.id == ScanResult.scan_id)
            .filter(
                ScanResult.prompt_id.in_(ids),
                Scan.brand_id == ab.brand.id,
                Scan.finished_at.isnot(None),
            )
            .distinct()
            .all()
        )
        for pid, sid, started_at in pairs:
            prev = last_scan_by_prompt.get(pid)
            if prev is None or (started_at and prev[1] and started_at > prev[1]) or prev[1] is None:
                last_scan_by_prompt[pid] = (sid, started_at)
    return {
        "deleted_prompts": [
            {
                "id": r.id,
                "text": r.text,
                "deleted_at": r.deleted_at.isoformat() if r.deleted_at else None,
                "last_scan_id": (last_scan_by_prompt.get(r.id) or (None, None))[0],
            }
            for r in rows
        ]
    }
