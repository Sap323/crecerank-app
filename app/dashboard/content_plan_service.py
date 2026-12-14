"""
Generación y persistencia del plan de recomendaciones de contenido por marca.
Se invoca al finalizar un análisis (scan) y desde GET /auth/content-recommendations-plan.
"""
from __future__ import annotations

import logging
import sys
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session, joinedload
from sqlalchemy.orm.attributes import flag_modified

from app.setup.models import Brand, AnalysisPrompt, BrandVariation
from app.dashboard.models import Scan
from app.dashboard.ahrefs_client import (
    ahrefs_api_configured,
    domain_from_brand_url,
    fetch_current_domain_rating,
    fetch_top50_branded_stats,
)
from app.dashboard import dataforseo_client as dfs_client
from app.dashboard.dataforseo_client import fetch_page_text_content_parsing_live
from app.dashboard.content_plan_page_context import (
    build_onpage_excerpt_for_prompt,
    extract_seeds_from_markdown,
    fallback_search_phrases_from_prompts,
    home_url_from_brand_url,
)
from app.dashboard.content_plan_demo import (
    align_reddit_suggested_comments_with_threads,
    build_admin_demo_content_plan,
    build_heuristic_creative_rows,
    content_plan_slots,
    fetch_sitemap_url_count,
    format_reddit_threads_for_openai,
    jsonschema_installed,
    validate_content_plan,
    origin_from_brand_url,
)
from app.dashboard.content_plan_reddit_serp import (
    enrich_reddit_threads_with_body_text,
    fetch_reddit_threads_for_content_plan,
)
from app.dashboard.content_plan_images import attach_visual_assets_to_plan
from app.dashboard.content_plan_openai import content_plan_output_english, generate_plan_creative_copy

logger = logging.getLogger(__name__)


def brand_content_plan_cache_blob(brand: Brand) -> Optional[dict]:
    col = getattr(brand, "content_recommendations_cache", None)
    if isinstance(col, dict) and isinstance(col.get("plan"), dict):
        return col
    root = brand.ahrefs_cache if isinstance(brand.ahrefs_cache, dict) else {}
    legacy = root.get("content_plan_demo_cache")
    if isinstance(legacy, dict) and isinstance(legacy.get("plan"), dict):
        return legacy
    return None


def next_monday_utc_midnight_ms(now: Optional[datetime] = None) -> int:
    now = now or datetime.now(timezone.utc)
    wd = int(now.weekday())
    days = (7 - wd) % 7
    if days == 0:
        days = 7
    nxt = now + timedelta(days=days)
    nxt = nxt.replace(hour=0, minute=0, second=0, microsecond=0)
    return int(nxt.timestamp() * 1000)


def _resolve_target_scan_id(db: Session, brand_id: str, scan_id: Optional[str]) -> Optional[str]:
    sid = (scan_id or "").strip()
    if sid:
        row = (
            db.query(Scan.id)
            .filter(Scan.id == sid, Scan.brand_id == brand_id, Scan.finished_at.isnot(None))
            .scalar()
        )
        return str(row) if row else None
    from app.dashboard.prompt_sets import PROMPT_SET_PRIMARY, prompt_set_column_equals

    row = (
        db.query(Scan.id)
        .filter(
            Scan.brand_id == brand_id,
            Scan.finished_at.isnot(None),
            prompt_set_column_equals(Scan.prompt_set, PROMPT_SET_PRIMARY),
        )
        .order_by(Scan.started_at.desc())
        .limit(1)
        .scalar()
    )
    return str(row) if row else None


def build_and_persist_content_recommendations_for_brand(
    db: Session,
    brand: Brand,
    *,
    scan_id: Optional[str] = None,
    with_images: bool = False,
    respect_weekly_lock: bool = True,
    force_regenerate: bool = False,
) -> Dict[str, Any]:
    """
    Construye el plan (OpenAI + Reddit SERP) y lo guarda en brand.content_recommendations_cache.
    Retorna metadatos; no lanza HTTPException.
    """
    domain = domain_from_brand_url(brand.url or "")
    if not domain:
        return {"ok": False, "skipped": True, "reason": "invalid_brand_url", "plan": None}

    target_scan_id = _resolve_target_scan_id(db, brand.id, scan_id)
    cache_blob = brand_content_plan_cache_blob(brand)
    cache_scan_matches = (
        isinstance(cache_blob, dict)
        and str(cache_blob.get("scan_id") or "") == str(target_scan_id or "")
    )

    if (
        not force_regenerate
        and isinstance(cache_blob, dict)
        and isinstance(cache_blob.get("plan"), dict)
        and cache_scan_matches
    ):
        return {
            "ok": True,
            "skipped": True,
            "reason": "cache_hit",
            "plan": deepcopy(cache_blob["plan"]),
            "copy_source": cache_blob.get("copy_source") or "openai",
            "scan_id": target_scan_id,
            "cached": True,
        }

    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    if respect_weekly_lock and not force_regenerate:
        regen_lock = None
        if isinstance(cache_blob, dict) and str(cache_blob.get("scan_id") or "") == str(target_scan_id or ""):
            _rl = cache_blob.get("lock_until_ms")
            if isinstance(_rl, (int, float)):
                regen_lock = int(_rl)
        if regen_lock is not None and regen_lock > now_ms:
            return {
                "ok": False,
                "skipped": True,
                "reason": "weekly_lock",
                "plan": None,
                "scan_id": target_scan_id,
                "lock_until_ms": regen_lock,
            }

    prompt_rows: List[Tuple[str, str]] = []
    from app.dashboard.prompt_sets import PROMPT_SET_PRIMARY, prompt_set_column_equals

    q_prompts = (
        db.query(AnalysisPrompt)
        .filter(
            AnalysisPrompt.brand_id == brand.id,
            AnalysisPrompt.deleted_at.is_(None),
            prompt_set_column_equals(AnalysisPrompt.prompt_set, PROMPT_SET_PRIMARY),
        )
        .order_by(AnalysisPrompt.order.asc(), AnalysisPrompt.id.asc())
        .all()
    )
    for p in q_prompts:
        txt = (getattr(p, "text", None) or "").strip()
        if txt:
            prompt_rows.append((p.id, txt))

    ahrefs_dr: Optional[float] = None
    ahrefs_sample: List[str] = []
    ahrefs_error: Optional[str] = None
    skip_ahrefs_api = False
    if target_scan_id:
        scan_row = db.query(Scan).filter(Scan.id == target_scan_id).first()
        if scan_row is not None:
            from app.dashboard.ahrefs_client import should_skip_ahrefs_for_trial_auto_scan

            skip_ahrefs_api = should_skip_ahrefs_for_trial_auto_scan(db, brand, scan_row)
    if skip_ahrefs_api:
        cache = brand.ahrefs_cache if isinstance(getattr(brand, "ahrefs_cache", None), dict) else {}
        v = cache.get("domain_rating")
        if v is not None:
            try:
                ahrefs_dr = float(v)
            except (TypeError, ValueError):
                ahrefs_dr = None
        kw = cache.get("keyword_stats") if isinstance(cache.get("keyword_stats"), dict) else {}
        ahrefs_sample = list(kw.get("non_branded_keywords") or [])[:40]
        logger.info(
            "content plan: Ahrefs API omitido (trial auto-scan) brand=%s scan=%s",
            brand.id[:8] if brand.id else "?",
            str(target_scan_id)[:8],
        )
    elif ahrefs_api_configured():
        try:
            ahrefs_dr = fetch_current_domain_rating(domain)
            stats = fetch_top50_branded_stats(domain, (brand.country_iso or "US").lower()[:2])
            if isinstance(stats, dict):
                ahrefs_sample = list(stats.get("non_branded_keywords") or [])[:40]
        except Exception as e:
            ahrefs_error = str(e)
    else:
        ahrefs_error = "Falta AHREFS_API_KEY"

    origin = origin_from_brand_url(brand.url or "")
    inv_count, inv_source, inv_notes = fetch_sitemap_url_count(origin)

    cc = (brand.country_iso or "").strip().upper()[:2] or "AR"
    locale_guess = None
    if cc == "AR":
        locale_guess = "es-AR"
    elif cc == "US":
        locale_guess = "en-US"
    elif cc == "CA":
        locale_guess = "en-CA"
    elif cc in ("MX", "ES", "CO", "CL", "PE", "UY", "PY", "BO", "EC", "CR", "GT", "HN", "NI", "PA", "SV", "DO", "VE", "CU"):
        locale_guess = "es-" + cc

    variation_rows = (
        db.query(BrandVariation)
        .filter(BrandVariation.brand_id == brand.id)
        .order_by(BrandVariation.variation.asc())
        .limit(24)
        .all()
    )
    brand_variations = [v.variation.strip() for v in variation_rows if getattr(v, "variation", None) and v.variation.strip()]

    slots = content_plan_slots()
    prompt_texts_only = [t for _, t in prompt_rows]
    english_plan_copy = content_plan_output_english(cc, prompt_texts_only)
    official = (brand.official_name or "").strip() or domain

    home_url = home_url_from_brand_url(brand.url or "")
    page_md = ""
    if dfs_client.configured() and home_url:
        try:
            page_md = fetch_page_text_content_parsing_live(home_url) or ""
        except Exception:
            page_md = ""
    page_seeds = extract_seeds_from_markdown(page_md, domain)
    on_excerpt = build_onpage_excerpt_for_prompt(page_md)

    plan_kw_pool = [k.strip() for k in ahrefs_sample if isinstance(k, str) and k.strip()]
    if not plan_kw_pool:
        plan_kw_pool = list(page_seeds[:20])
    if not plan_kw_pool:
        plan_kw_pool = fallback_search_phrases_from_prompts(prompt_rows, official)
    if not plan_kw_pool:
        plan_kw_pool = [official[:72]]

    reddit_threads, reddit_err = fetch_reddit_threads_for_content_plan(
        country_iso=cc,
        ahrefs_keywords=plan_kw_pool,
        prompt_texts=prompt_texts_only,
        max_threads=10,
        min_threads=4,
        serp_depth=20,
        page_markdown=page_md,
        domain=domain,
    )
    reddit_threads = enrich_reddit_threads_with_body_text(reddit_threads)
    reddit_ctx = format_reddit_threads_for_openai(slots, reddit_threads, english_output=english_plan_copy)
    creative_openai = generate_plan_creative_copy(
        slots=slots,
        official_name=official,
        domain=domain,
        country_iso=cc,
        brand_variations=brand_variations,
        prompt_texts=prompt_texts_only,
        ahrefs_keywords=plan_kw_pool,
        on_page_excerpt=on_excerpt,
        reddit_slot_context=reddit_ctx,
        english_output=english_plan_copy,
    )
    if creative_openai:
        creative_rows = creative_openai
        copy_source = "openai"
    else:
        creative_rows = build_heuristic_creative_rows(
            kw_pool=plan_kw_pool,
            country_iso=cc,
            domain=domain,
            page_topic_seeds=page_seeds,
            english_output=english_plan_copy,
            reddit_threads=reddit_threads,
            commercial_name=official,
        )
        copy_source = "heuristic"

    creative_rows = align_reddit_suggested_comments_with_threads(
        creative_rows,
        slots,
        reddit_threads,
        domain=domain,
        commercial_name=official,
        english_output=english_plan_copy,
    )

    plan = build_admin_demo_content_plan(
        brand_domain=domain,
        brand_display_name=(brand.official_name or "").strip() or None,
        brand_locale=locale_guess,
        country_iso=cc,
        prompt_rows=prompt_rows,
        ahrefs_sample_keywords=plan_kw_pool,
        ahrefs_dr=ahrefs_dr,
        inventory_urls_count=inv_count,
        inventory_source=inv_source,
        inventory_notes=inv_notes,
        creative_rows=creative_rows,
        precalc_reddit_threads=reddit_threads,
        precalc_reddit_fetch_err=reddit_err,
        page_topic_seeds=page_seeds,
        english_plan_copy=english_plan_copy,
    )
    schema_ok, schema_errors = validate_content_plan(plan)

    images_meta: Dict[str, Any] = {"attempted": False, "with_images": bool(with_images)}
    if with_images and isinstance(plan.get("ideas"), list) and plan["ideas"]:
        images_meta = attach_visual_assets_to_plan(
            plan["ideas"],
            brand_display=official,
            domain=domain,
        )
        images_meta["with_images"] = True
        schema_ok, schema_errors = validate_content_plan(plan)

    plan_for_cache = deepcopy(plan)
    if isinstance(plan_for_cache, dict):
        for idea in plan_for_cache.get("ideas") or []:
            if isinstance(idea, dict) and "visual_assets" in idea:
                idea.pop("visual_assets", None)

    new_lock_ms = 0 if not respect_weekly_lock else next_monday_utc_midnight_ms()
    plan_blob = {
        "scan_id": target_scan_id,
        "plan": plan_for_cache,
        "prompts_used": len(prompt_rows),
        "ahrefs_error": ahrefs_error,
        "sitemap_origin": origin,
        "copy_source": copy_source,
        "lock_until_ms": new_lock_ms,
    }
    existing = brand.content_recommendations_cache if isinstance(brand.content_recommendations_cache, dict) else {}
    if isinstance(existing, dict):
        if isinstance(existing.get("playbook_briefs"), dict):
            plan_blob["playbook_briefs"] = deepcopy(existing["playbook_briefs"])
        if isinstance(existing.get("playbook_reddit_threads"), dict):
            plan_blob["playbook_reddit_threads"] = deepcopy(existing["playbook_reddit_threads"])
    brand.content_recommendations_cache = plan_blob
    flag_modified(brand, "content_recommendations_cache")
    if isinstance(brand.ahrefs_cache, dict) and "content_plan_demo_cache" in brand.ahrefs_cache:
        ahrefs_root = dict(brand.ahrefs_cache)
        ahrefs_root.pop("content_plan_demo_cache", None)
        brand.ahrefs_cache = ahrefs_root or None
        flag_modified(brand, "ahrefs_cache")
    db.add(brand)
    db.commit()
    db.refresh(brand)

    return {
        "ok": True,
        "skipped": False,
        "reason": "built",
        "plan": plan,
        "copy_source": copy_source,
        "scan_id": target_scan_id,
        "schema_valid": schema_ok,
        "schema_errors": schema_errors,
        "images": images_meta,
        "prompts_used": len(prompt_rows),
        "ahrefs_error": ahrefs_error,
        "sitemap_origin": origin,
        "cached": False,
        "lock_until_ms": new_lock_ms,
        "jsonschema_installed": jsonschema_installed(),
        "python_executable": sys.executable,
    }


def warm_content_plan_after_scan(db: Session, brand: Brand, scan: Scan) -> None:
    """Llamar al terminar el análisis (fase finalizing): plan listo antes de abrir accionables."""
    if not scan or not scan.id:
        return
    try:
        db.refresh(brand)
        result = build_and_persist_content_recommendations_for_brand(
            db,
            brand,
            scan_id=str(scan.id),
            with_images=False,
            respect_weekly_lock=False,
            force_regenerate=True,
        )
        if result.get("ok"):
            logger.info(
                "content plan post-scan brand=%s scan=%s copy=%s cached=%s",
                brand.id[:8],
                scan.id[:8],
                result.get("copy_source"),
                result.get("skipped"),
            )
        else:
            logger.warning(
                "content plan post-scan omitido brand=%s scan=%s reason=%s",
                brand.id[:8],
                scan.id[:8],
                result.get("reason"),
            )
    except Exception:
        logger.exception("content plan post-scan falló brand=%s scan=%s", brand.id, scan.id)
