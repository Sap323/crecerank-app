"""Configuración Autopilot (pesos, topes, prioridades). Valores vía env."""
from __future__ import annotations

import os
from typing import Dict


def _fenv(name: str, default: float) -> float:
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _ienv(name: str, default: int) -> int:
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def autopilot_cron_enabled() -> bool:
    return (os.getenv("AUTOPILOT_CRON_ENABLED") or "").strip().lower() in ("1", "true", "yes", "on")


def autopilot_paused_globally() -> bool:
    return (os.getenv("AUTOPILOT_PAUSED") or "").strip().lower() in ("1", "true", "yes", "on")


DEFAULT_ENGINE_WEIGHTS: Dict[str, float] = {
    "chatgpt": 1.0,
    "aioverview": 0.8,
    "gemini": 0.5,
    "perplexity": 0.4,
    "aimode": 0.7,
}


def engine_weights() -> Dict[str, float]:
    raw = (os.getenv("AUTOPILOT_ENGINE_WEIGHTS") or "").strip()
    if not raw:
        return dict(DEFAULT_ENGINE_WEIGHTS)
    out: Dict[str, float] = dict(DEFAULT_ENGINE_WEIGHTS)
    for part in raw.split(","):
        if ":" not in part:
            continue
        k, v = part.split(":", 1)
        key = k.strip().lower()
        try:
            out[key] = float(v.strip())
        except ValueError:
            continue
    return out


def max_candidates_kept() -> int:
    return max(1, min(20, _ienv("AUTOPILOT_MAX_CANDIDATES", 8)))


def max_suggested_per_week() -> int:
    return max(0, min(10, _ienv("AUTOPILOT_MAX_SUGGESTED_PER_WEEK", 3)))


def pending_suggestion_pause_at() -> int:
    return max(1, min(20, _ienv("AUTOPILOT_PENDING_PAUSE_AT", 5)))


def dedupe_days() -> int:
    return max(7, min(180, _ienv("AUTOPILOT_DEDUPE_DAYS", 60)))


def noise_floor_visibility_pp() -> float:
    return max(0.5, min(30.0, _fenv("AUTOPILOT_NOISE_FLOOR_PP", 5.0)))


def monthly_cost_cap_usd_per_brand() -> float:
    return max(0.0, _fenv("AUTOPILOT_MONTHLY_COST_CAP_USD", 50.0))


def monthly_cost_cap_usd_global() -> float:
    return max(0.0, _fenv("AUTOPILOT_MONTHLY_COST_CAP_GLOBAL_USD", 2000.0))


DEFAULT_PROPOSALS_WEEKDAY = 0
DEFAULT_PROPOSALS_HOUR = 9


def proposals_email_weekday() -> int:
    return max(0, min(6, _ienv("AUTOPILOT_PROPOSALS_WEEKDAY", DEFAULT_PROPOSALS_WEEKDAY)))


def proposals_email_hour() -> int:
    return max(0, min(23, _ienv("AUTOPILOT_PROPOSALS_HOUR", DEFAULT_PROPOSALS_HOUR)))


# Prioridad fija del plan (1 = primero). Alineada a accionables GEO:
# directorios → credibilidad → entidad → comentar/redes → técnico → FAQ → refresh → páginas → datos.
PRIORITY_BY_TYPE: Dict[str, int] = {
    "third_party_listing": 1,
    "authority_fix": 2,
    "entity_fix": 3,
    "ugc_comment": 4,
    "social_text": 5,
    "external_content": 6,
    "technical_fix": 7,
    "faq_block": 8,
    "content_refresh": 9,
    "new_page": 10,
    "own_data": 11,
    # legado / insights de caída
    "insight": 6,
}


def priority_rank_for(project_type: str) -> int:
    return int(PRIORITY_BY_TYPE.get((project_type or "").strip().lower(), 11))


EFFORT_BY_TYPE: Dict[str, float] = {
    "third_party_listing": 5.0,
    "authority_fix": 2.0,
    "entity_fix": 2.0,
    "ugc_comment": 1.5,
    "social_text": 2.0,
    "external_content": 3.0,
    "technical_fix": 1.0,
    "faq_block": 2.0,
    "content_refresh": 2.0,
    "new_page": 3.0,
    "own_data": 4.0,
    "insight": 1.0,
}


TECHNICAL_FIX_CHECK_IDS = frozenset(
    {
        "ai_crawlers_access",
        "llms_txt",
        "llm_txt",
        "structured_data",
        "robots_txt",
        "snippet_directives",
        "indexability",
    }
)

# Checks de credibilidad / autoridad (digest o geo cache).
AUTHORITY_CHECK_IDS = frozenset(
    {
        "about_page",
        "sobre_nosotros",
        "author_bio",
        "authors",
        "eeat",
        "credibility",
        "trust_signals",
        "organization_schema",
        "contact_page",
    }
)

# Pipeline statuses (operador → cliente).
STATUS_SUGGESTED = "suggested"
STATUS_SELECTED = "selected"
STATUS_APPROVED_TO_RUN = "approved_to_run"
STATUS_IN_PROGRESS = "in_progress"
STATUS_OPERATOR_REVIEW = "operator_review"
STATUS_WAITING_BRAND_DATA = "waiting_brand_data"
STATUS_WAITING_CLIENT = "waiting_client"
STATUS_CLIENT_APPROVED = "client_approved"
STATUS_APPLIED = "applied"
STATUS_MEASURING = "measuring"
STATUS_DONE = "done"
STATUS_DISCARDED = "discarded"
STATUS_CANDIDATE = "candidate"

OPERATOR_OPEN_STATUSES = frozenset(
    {
        STATUS_CANDIDATE,
        STATUS_SUGGESTED,
        STATUS_SELECTED,
        STATUS_APPROVED_TO_RUN,
        STATUS_IN_PROGRESS,
        STATUS_OPERATOR_REVIEW,
        STATUS_WAITING_BRAND_DATA,
        STATUS_WAITING_CLIENT,
        STATUS_CLIENT_APPROVED,
        STATUS_MEASURING,
    }
)
