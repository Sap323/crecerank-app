"""
Preferencia de LLM por marca (plan admin): qué modelos se analizan y filtro de dashboard.
Persistida en users.analysis_provider_by_brand del dueño de la marca.
"""
from __future__ import annotations

from typing import List, Optional, Union

from fastapi import HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.auth.models import User
from app.dashboard.analytics import _normalize_provider
from app.dashboard.llm_scan_config import (
    get_brand_runs_per_llm,
    scan_providers_for_brand,
    scan_providers_for_user,
    validate_runs_per_llm,
)
from app.plans import PLAN_ADMIN, effective_plan
from app.setup.models import Brand

PROVIDER_ORDER = ("chatgpt", "aioverview", "gemini", "perplexity", "bingaimode", "copilot", "aimode", "claude")

# Marca nueva de un admin: ChatGPT, Google AI Overview y Gemini, 2 corridas.
# Después se cambia en Perfil, marca por marca.
NEW_BRAND_DEFAULT_PROVIDERS = ("chatgpt", "aioverview", "gemini")
NEW_BRAND_DEFAULT_RUNS = 2

# Defaults cuando el admin no configuró LLM por marca (análisis automático / marcas legacy).
_ADMIN_DEFAULT_PROVIDERS_BY_EMAIL = {
    "owner@example.com": "__all_plan__",
    "admin@example.com": ("chatgpt", "aioverview", "gemini", "perplexity"),
}

SCAN_LLM_NOT_CONFIGURED_MSG = (
    "Configurá al menos un LLM para analizar en Perfil → Marcas antes de ejecutar un análisis."
)


def _sorted_providers(providers_iterable):
    normalized = [_normalize_provider(p) for p in providers_iterable]
    return sorted(
        {x for x in normalized if x},
        key=lambda p: (PROVIDER_ORDER.index(p) if p in PROVIDER_ORDER else 99, p),
    )


def _pref_map(user: User) -> dict:
    raw = getattr(user, "analysis_provider_by_brand", None)
    return dict(raw) if isinstance(raw, dict) else {}


def _read_providers_from_pref(val) -> Optional[List[str]]:
    """Normaliza valor guardado (string legacy o lista) a lista ordenada o None."""
    if val is None or val == "":
        return None
    if isinstance(val, str):
        p = _normalize_provider(val)
        return [p] if p else None
    if isinstance(val, (list, tuple)):
        out = _sorted_providers(val)
        return out or None
    return None


def _brand_owner(db: Session, brand: Brand) -> Optional[User]:
    if not brand or not brand.user_id:
        return None
    return db.query(User).filter(User.id == brand.user_id).first()


def _owner_default_analysis_providers(db: Session, brand: Brand, owner: User) -> Optional[List[str]]:
    """Prefs por defecto según email del dueño admin (sin persistir)."""
    if not owner or not analysis_provider_feature_enabled(owner):
        return None
    email = (getattr(owner, "email", None) or "").strip().lower()
    if not email:
        return None
    default = _ADMIN_DEFAULT_PROVIDERS_BY_EMAIL.get(email)
    if default is None:
        return None
    allowed = scan_providers_for_brand(db, brand)
    if default == "__all_plan__":
        return _sorted_providers(allowed)
    return _sorted_providers(p for p in default if p in allowed)


def analysis_provider_feature_enabled(user: User) -> bool:
    return effective_plan(user) == PLAN_ADMIN


def brand_requires_scan_llm_selection(db: Session, brand: Brand) -> bool:
    owner = _brand_owner(db, brand)
    return bool(owner and analysis_provider_feature_enabled(owner))


def get_user_analysis_providers(user: User, brand_id: str) -> Optional[List[str]]:
    """Devuelve providers guardados del usuario o None. Ignora si no es admin."""
    if not analysis_provider_feature_enabled(user):
        return None
    bid = (brand_id or "").strip()
    if not bid:
        return None
    return _read_providers_from_pref(_pref_map(user).get(bid))


def get_brand_analysis_providers(db: Session, brand: Brand) -> Optional[List[str]]:
    """Prefs del dueño de la marca (filtro dashboard / UI). Incluye defaults por email admin."""
    owner = _brand_owner(db, brand)
    if not owner:
        return None
    stored = get_user_analysis_providers(owner, brand.id)
    if stored:
        allowed = set(scan_providers_for_brand(db, brand))
        filtered = _sorted_providers(p for p in stored if p in allowed)
        if filtered:
            return filtered
    return _owner_default_analysis_providers(db, brand, owner)


def get_user_analysis_provider(user: User, brand_id: str) -> Optional[str]:
    """Compat: primer provider de la lista o None."""
    providers = get_user_analysis_providers(user, brand_id)
    if not providers:
        return None
    return providers[0]


def validate_analysis_provider(provider: Optional[str]) -> Optional[str]:
    if provider is None or provider == "":
        return None
    p = _normalize_provider(str(provider).strip())
    if not p or p not in PROVIDER_ORDER:
        raise HTTPException(status_code=400, detail="Provider LLM inválido")
    return p


def validate_analysis_providers(providers: Optional[Union[str, List[str]]]) -> List[str]:
    """Al menos un LLM válido; rechaza null/lista vacía."""
    if providers is None:
        raise HTTPException(status_code=400, detail="Elegí al menos un LLM para analizar.")
    if isinstance(providers, str):
        if not providers.strip():
            raise HTTPException(status_code=400, detail="Elegí al menos un LLM para analizar.")
        return [validate_analysis_provider(providers)]
    if not isinstance(providers, (list, tuple)):
        raise HTTPException(status_code=400, detail="Lista de providers inválida")
    if len(providers) == 0:
        raise HTTPException(status_code=400, detail="Elegí al menos un LLM para analizar.")
    out: List[str] = []
    for item in providers:
        p = validate_analysis_provider(item if item is not None else "")
        if p and p not in out:
            out.append(p)
    if not out:
        raise HTTPException(status_code=400, detail="Elegí al menos un LLM para analizar.")
    return _sorted_providers(out)


def set_brand_analysis_providers(
    db: Session,
    actor: User,
    brand: Brand,
    providers: Optional[Union[str, List[str]]],
) -> List[str]:
    """Guarda prefs en el dueño de la marca (actor debe ser plan admin)."""
    if not analysis_provider_feature_enabled(actor):
        raise HTTPException(status_code=403, detail="Solo plan Admin")
    owner = _brand_owner(db, brand)
    if not owner:
        raise HTTPException(status_code=404, detail="Marca no encontrada")
    normalized = validate_analysis_providers(providers)
    allowed = set(scan_providers_for_brand(db, brand))
    filtered = [p for p in normalized if p in allowed]
    if not filtered:
        raise HTTPException(status_code=400, detail="Ningún LLM seleccionado está disponible en tu plan.")
    normalized = _sorted_providers(filtered)
    prefs = _pref_map(owner)
    prefs[brand.id] = normalized
    owner.analysis_provider_by_brand = prefs
    flag_modified(owner, "analysis_provider_by_brand")
    db.commit()
    db.refresh(owner)
    return normalized


def set_brand_runs_per_llm(db: Session, actor: User, brand: Brand, value) -> int:
    """Guarda corridas por prompt×LLM en la marca (actor debe ser plan admin)."""
    if not analysis_provider_feature_enabled(actor):
        raise HTTPException(status_code=403, detail="Solo plan Admin")
    owner = _brand_owner(db, brand)
    if not owner:
        raise HTTPException(status_code=404, detail="Marca no encontrada")
    n = validate_runs_per_llm(value)
    brand.runs_per_llm = n
    db.commit()
    db.refresh(brand)
    return n


def set_user_analysis_providers(
    db: Session,
    user: User,
    brand_id: str,
    providers: Optional[Union[str, List[str]]],
) -> List[str]:
    """Compat: guarda en `user` directamente (tests). Preferir set_brand_analysis_providers."""
    if not analysis_provider_feature_enabled(user):
        raise HTTPException(status_code=403, detail="Solo plan Admin")
    bid = (brand_id or "").strip()
    if not bid:
        raise HTTPException(status_code=400, detail="brand_id requerido")
    normalized = validate_analysis_providers(providers)
    prefs = _pref_map(user)
    prefs[bid] = normalized
    user.analysis_provider_by_brand = prefs
    flag_modified(user, "analysis_provider_by_brand")
    db.commit()
    db.refresh(user)
    return normalized


def set_user_analysis_provider(
    db: Session,
    user: User,
    brand_id: str,
    provider: Optional[str],
) -> Optional[str]:
    """Compat: guarda un solo provider."""
    normalized = set_user_analysis_providers(db, user, brand_id, provider)
    return normalized[0] if normalized else None


def available_providers_for_brand(db: Session, brand: Brand) -> List[str]:
    """LLM seleccionables según plan (no depende del último scan)."""
    return _sorted_providers(scan_providers_for_brand(db, brand))


def analysis_list_pref_payload(brand: Brand, owner: User) -> dict:
    """
    Mismos campos que el listado de marcas para un admin, sin consultas extra.
    `owner` ya viene cargado.
    """
    if not owner or not analysis_provider_feature_enabled(owner):
        return {}
    allowed = scan_providers_for_user(owner)
    allowed_set = set(allowed)
    stored = get_user_analysis_providers(owner, brand.id)
    if stored:
        providers = _sorted_providers(p for p in stored if p in allowed_set) or None
    else:
        providers = None
    if not providers:
        email = (getattr(owner, "email", None) or "").strip().lower()
        default = _ADMIN_DEFAULT_PROVIDERS_BY_EMAIL.get(email)
        if default == "__all_plan__":
            providers = _sorted_providers(allowed)
        elif default:
            providers = _sorted_providers(p for p in default if p in allowed)
        else:
            providers = None
    return {
        "analysis_providers": providers,
        "analysis_provider": providers[0] if providers else None,
        "available_analysis_providers": _sorted_providers(allowed),
        "scan_llm_configured": bool(providers),
        "runs_per_llm": get_brand_runs_per_llm(brand, plan=effective_plan(owner), db=None),
    }


def get_brand_scan_providers(db: Session, brand: Brand) -> List[str]:
    """
    Proveedores a ejecutar en el próximo análisis.
    Plan admin: requiere prefs del dueño (>=1 LLM). Otros planes: todos los del plan.
    """
    allowed = scan_providers_for_brand(db, brand)
    if not brand_requires_scan_llm_selection(db, brand):
        return allowed
    selected = get_brand_analysis_providers(db, brand)
    if not selected:
        raise ValueError(SCAN_LLM_NOT_CONFIGURED_MSG)
    intersection = [p for p in selected if p in allowed]
    if not intersection:
        raise ValueError(SCAN_LLM_NOT_CONFIGURED_MSG)
    return _sorted_providers(intersection)


def assert_brand_scan_providers_configured(db: Session, brand: Brand) -> None:
    """HTTP 400 si marca admin no tiene LLM configurados."""
    if not brand_requires_scan_llm_selection(db, brand):
        return
    try:
        providers = get_brand_scan_providers(db, brand)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if not providers:
        raise HTTPException(status_code=400, detail=SCAN_LLM_NOT_CONFIGURED_MSG)
