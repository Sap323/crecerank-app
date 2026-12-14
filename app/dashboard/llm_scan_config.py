"""
Repeticiones por LLM y lista de proveedores según plan.
Perplexity + Google AI Mode: Profesional, Agencia y admin (5 IAs de pago).
Claude y Bing AI Mode: solo plan admin. Copilot está pausado (Cloro lo discontinuó) y no se ofrece ni se corre.
Bing AI Mode ocupa ese hueco: POST /v1/monitor/bing/aimode (Copilot Search en Bing).

Perplexity se consulta en vivo por DataForSEO mientras Cloro monitor/perplexity falla.
PERPLEXITY_ENGINE=cloro vuelve a Cloro sin tocar el resto de los LLMs.
"""
import os
from typing import Any, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.auth.models import User
from app.plans import (
    PLAN_ADMIN,
    PLAN_AGENCIA,
    PLAN_PROFESIONAL,
    default_runs_per_llm_for_plan,
    effective_plan,
)

RUNS_PER_LLM = 2
MIN_RUNS_PER_LLM = 1
MAX_RUNS_PER_LLM = 5


def clamp_runs_per_llm(value: Any) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return RUNS_PER_LLM
    return max(MIN_RUNS_PER_LLM, min(MAX_RUNS_PER_LLM, n))


def validate_runs_per_llm(value: Any) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Cantidad de corridas inválida") from None
    if n < MIN_RUNS_PER_LLM or n > MAX_RUNS_PER_LLM:
        raise HTTPException(
            status_code=400,
            detail=f"Elegí entre {MIN_RUNS_PER_LLM} y {MAX_RUNS_PER_LLM} corridas por prompt y LLM.",
        )
    return n


def _owner_plan_for_brand(brand, db: Optional[Session] = None) -> Optional[str]:
    user = None
    if db is not None:
        user_id = getattr(brand, "user_id", None)
        if user_id:
            user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        try:
            user = getattr(brand, "user", None)
        except Exception:
            user = None
    if not user:
        return None
    return effective_plan(user)


def get_brand_runs_per_llm(brand, plan: Optional[str] = None, db: Optional[Session] = None) -> int:
    """Corridas configuradas para el próximo análisis (Pro/Agencia: 3; resto: 2)."""
    raw = getattr(brand, "runs_per_llm", None)
    if raw is not None:
        return clamp_runs_per_llm(raw)
    resolved = (plan or "").strip().lower() or _owner_plan_for_brand(brand, db=db)
    return default_runs_per_llm_for_plan(resolved)


def runs_per_llm_for_scan(scan, brand=None, db: Optional[Session] = None) -> int:
    """Corridas usadas en un análisis (snapshot en summary, si no config de marca)."""
    sm = getattr(scan, "summary", None) if scan is not None else None
    sm = sm if isinstance(sm, dict) else {}
    raw = sm.get("runs_per_llm")
    if raw is None:
        prog = sm.get("progressive")
        if isinstance(prog, dict):
            raw = prog.get("runs_per_llm")
    if raw is not None:
        return clamp_runs_per_llm(raw)
    if brand is not None:
        return get_brand_runs_per_llm(brand, db=db)
    return RUNS_PER_LLM


CLORO_PROVIDERS_BASE: Tuple[str, ...] = ("chatgpt", "aioverview", "gemini")

# Profesional / Agencia / Admin — Perplexity (DataForSEO live) + AI Mode (Cloro)
PAID_PLUS_PROVIDERS: Tuple[str, ...] = ("perplexity", "aimode")

# Solo plan Admin. Copilot sigue en el orden histórico, pero no se ofrece ni se corre.
PAUSED_SCAN_PROVIDERS: Tuple[str, ...] = ("copilot",)
ADMIN_SCAN_PROVIDERS: Tuple[str, ...] = ("bingaimode", "claude")

# Claude siempre. Perplexity entra si perplexity_via_dataforseo().
DATAFORSEO_LLM_PROVIDERS: Tuple[str, ...] = ("claude",)

_PAID_FIVE_IA_PLANS = (PLAN_PROFESIONAL, PLAN_AGENCIA, PLAN_ADMIN)


def scan_providers_for_user(user) -> List[str]:
    """Proveedores del plan, sin consultar la base."""
    out = list(CLORO_PROVIDERS_BASE)
    plan = effective_plan(user) if user else None
    if plan in _PAID_FIVE_IA_PLANS:
        out.extend(PAID_PLUS_PROVIDERS)
    if plan == PLAN_ADMIN:
        out.extend(ADMIN_SCAN_PROVIDERS)
    paused = set(PAUSED_SCAN_PROVIDERS)
    return [p for p in out if p not in paused]


def scan_providers_for_brand(db: Session, brand) -> List[str]:
    user = None
    user_id = getattr(brand, "user_id", None)
    if user_id:
        user = db.query(User).filter(User.id == user_id).first()
    return scan_providers_for_user(user)


# Alias histórico usado en panel, filtros y rutas
cloro_providers_for_brand = scan_providers_for_brand


def perplexity_via_dataforseo() -> bool:
    """True salvo PERPLEXITY_ENGINE=cloro (vuelve al monitor de Cloro)."""
    raw = (os.getenv("PERPLEXITY_ENGINE") or "dataforseo").strip().lower()
    return raw not in ("cloro", "cloro.dev")


def is_dataforseo_llm_provider(provider: str) -> bool:
    p = (provider or "").strip().lower()
    if p == "perplexity":
        return perplexity_via_dataforseo()
    return p in DATAFORSEO_LLM_PROVIDERS


def build_cloro_tasks_for_prompts(
    db: Session, brand, prompts, runs_per_llm: Optional[int] = None
) -> List[Tuple[str, str, str, int]]:
    from app.setup.analysis_provider_pref import get_brand_scan_providers

    providers = get_brand_scan_providers(db, brand)
    runs = (
        clamp_runs_per_llm(runs_per_llm)
        if runs_per_llm is not None
        else get_brand_runs_per_llm(brand, db=db)
    )
    tasks: List[Tuple[str, str, str, int]] = []
    for prompt in prompts:
        for prov in providers:
            for run_index in range(1, runs + 1):
                tasks.append((prompt.id, prompt.text, prov, run_index))
    return tasks
