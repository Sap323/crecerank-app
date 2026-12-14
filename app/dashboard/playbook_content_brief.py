"""
Brief de contenido publicable para tareas del playbook GEO (admin testing).
Usa prompts de marca + query fanout + OpenAI (gpt-6-luna por defecto; OPENAI_PLAYBOOK_BRIEF_MODEL).
"""
from __future__ import annotations

import json
import logging
import os
import re
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.dashboard.analytics import openai_chat_sampling_kwargs
from app.dashboard.content_plan_openai import content_plan_output_english
from app.dashboard.content_plan_reddit_serp import (
    _reddit_thread_post_id_key,
    _reddit_thread_meta,
    fetch_reddit_threads_for_content_plan,
    reddit_thread_is_commentable,
)
from app.dashboard.geo_playbook import _reddit_thread_key, citation_sources_for_brand
from app.dashboard.prompt_detail_extras import _collect_fanout_unified
from app.dashboard.scan_api_costs import record_openai_chat_response
from app.setup.ai_logic import _client
from app.setup.models import AnalysisPrompt, Brand

logger = logging.getLogger(__name__)

_DEFAULT_BRIEF_MODEL = "gpt-6-luna"


def _brief_model() -> str:
    return (
        os.getenv("OPENAI_PLAYBOOK_BRIEF_MODEL")
        or os.getenv("OPENAI_CONTENT_PLAN_MODEL")
        or _DEFAULT_BRIEF_MODEL
    ).strip()


def _strip_code_fence(raw: str) -> str:
    s = (raw or "").strip()
    if s.startswith("```"):
        lines = s.split("\n")
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        s = "\n".join(lines).strip()
    return s


def _load_brief_cache(brand: Brand) -> Dict[str, Any]:
    raw = brand.content_recommendations_cache
    if not isinstance(raw, dict):
        return {}
    briefs = raw.get("playbook_briefs")
    return dict(briefs) if isinstance(briefs, dict) else {}


def _save_brief_cache(db: Session, brand: Brand, briefs: Dict[str, Any]) -> None:
    cache = brand.content_recommendations_cache if isinstance(brand.content_recommendations_cache, dict) else {}
    cache = deepcopy(cache)
    cache["playbook_briefs"] = briefs
    brand.content_recommendations_cache = cache
    flag_modified(brand, "content_recommendations_cache")
    db.add(brand)
    db.commit()


def _brand_prompts(db: Session, brand_id: str) -> List[Dict[str, str]]:
    rows = (
        db.query(AnalysisPrompt)
        .filter(AnalysisPrompt.brand_id == brand_id, AnalysisPrompt.deleted_at.is_(None))
        .order_by(AnalysisPrompt.order.asc(), AnalysisPrompt.id.asc())
        .all()
    )
    out: List[Dict[str, str]] = []
    for p in rows:
        text = (p.text or "").strip()
        if not text:
            continue
        out.append({"prompt_id": str(p.id), "text": text[:2000]})
    return out


def _fanout_for_brand(brand: Brand, prompt_texts: List[str]) -> List[str]:
    cache = brand.query_fanout_cache if isinstance(brand.query_fanout_cache, dict) else {}
    prompts_map = cache.get("prompts") if isinstance(cache.get("prompts"), dict) else {}
    merged: List[str] = []
    for row in prompt_texts[:8]:
        pid = row.get("prompt_id")
        text = row.get("text") or ""
        cached = prompts_map.get(str(pid)) if pid is not None else None
        merged.extend(_collect_fanout_unified(cached if isinstance(cached, dict) else None, text))
    seen: set[str] = set()
    out: List[str] = []
    for q in merged:
        k = q.strip().lower()
        if not k or k in seen:
            continue
        seen.add(k)
        out.append(q.strip())
    return out[:12]


def _brand_keyword_pool(brand: Brand, prompt_texts: List[str]) -> List[str]:
    pool: List[str] = []
    root = brand.ahrefs_cache if isinstance(brand.ahrefs_cache, dict) else {}
    stats = root.get("stats") if isinstance(root.get("stats"), dict) else {}
    for k in stats.get("non_branded_keywords") or []:
        if isinstance(k, str) and k.strip():
            pool.append(k.strip())
    official = (brand.official_name or "").strip()
    if not pool and official:
        pool.append(official[:72])
    if not pool and prompt_texts:
        pool.append(prompt_texts[0][:88])
    return pool[:40]


def _reddit_threads_registry(brand: Brand) -> Dict[str, Any]:
    cache = brand.content_recommendations_cache if isinstance(brand.content_recommendations_cache, dict) else {}
    reg = cache.get("playbook_reddit_threads")
    if not isinstance(reg, dict):
        return {"used_keys": [], "by_task": {}}
    return {
        "used_keys": [str(x) for x in (reg.get("used_keys") or []) if x],
        "by_task": {str(k): str(v) for k, v in (reg.get("by_task") or {}).items() if v},
    }


def _save_reddit_threads_registry(db: Session, brand: Brand, registry: Dict[str, Any]) -> None:
    cache = brand.content_recommendations_cache if isinstance(brand.content_recommendations_cache, dict) else {}
    cache = deepcopy(cache)
    cache["playbook_reddit_threads"] = registry
    brand.content_recommendations_cache = cache
    flag_modified(brand, "content_recommendations_cache")
    db.add(brand)
    db.commit()


def _register_playbook_reddit_thread(
    db: Session,
    brand: Brand,
    *,
    task_id: str,
    thread_url: str,
) -> None:
    tid = (task_id or "").strip()
    url = (thread_url or "").strip()
    if not tid or not url:
        return
    reg = _reddit_threads_registry(brand)
    used = set(reg.get("used_keys") or [])
    by_task = dict(reg.get("by_task") or {})
    by_task[tid] = url
    key = _reddit_thread_key({"thread_url": url})
    if key:
        used.add(key)
    _save_reddit_threads_registry(
        db,
        brand,
        {"used_keys": sorted(used), "by_task": by_task},
    )


def _reddit_thread_row_fast(url: str, title: str = "") -> Optional[Dict[str, str]]:
    """Normaliza URL de hilo sin llamar a Reddit (para carga sync del playbook)."""
    from app.dashboard.content_plan_reddit_serp import _normalize_reddit_thread_url

    u = _normalize_reddit_thread_url((url or "").strip())
    if not u:
        return None
    return {"url": u, "title": str(title or "").strip()}


def _reddit_thread_from_content_plan(
    brand: Brand,
    idea: Optional[Dict[str, Any]],
    *,
    exclude_keys: Optional[Set[str]] = None,
    validate: bool = True,
) -> Optional[Dict[str, str]]:
    idea = idea if isinstance(idea, dict) else {}
    skip = exclude_keys or set()
    cache = brand.content_recommendations_cache if isinstance(brand.content_recommendations_cache, dict) else {}
    plan = cache.get("plan") if isinstance(cache.get("plan"), dict) else {}
    ideas = plan.get("ideas") if isinstance(plan.get("ideas"), list) else []
    order = idea.get("order")

    def _row_ok(row: Dict[str, Any]) -> Optional[Dict[str, str]]:
        url = str(row.get("thread_url") or "").strip()
        if not url:
            return None
        key = _reddit_thread_key({"thread_url": url})
        if key and key in skip:
            return None
        title = str(row.get("title") or row.get("thread_title") or "").strip()
        if not validate:
            return _reddit_thread_row_fast(url, title)
        meta = _reddit_thread_meta(url)
        if not reddit_thread_is_commentable(meta):
            return None
        return {"url": url, "title": title or str((meta or {}).get("title") or "").strip()}

    for row in ideas:
        if not isinstance(row, dict) or str(row.get("channel") or "") != "reddit":
            continue
        if order is not None and row.get("order") != order:
            continue
        picked = _row_ok(row)
        if picked:
            return picked
    for row in ideas:
        if not isinstance(row, dict) or str(row.get("channel") or "") != "reddit":
            continue
        picked = _row_ok(row)
        if picked:
            return picked
    return None


def _reddit_thread_row_from_url(url: str) -> Optional[Dict[str, str]]:
    u = (url or "").strip()
    if not u:
        return None
    meta = _reddit_thread_meta(u)
    if not reddit_thread_is_commentable(meta):
        return None
    return {"url": u, "title": str((meta or {}).get("title") or "").strip()}


def _reddit_source_relevance_score(source: Dict[str, Any]) -> float:
    rel = float(source.get("relevance_score") or 0)
    meta = source.get("relevance_meta") if isinstance(source.get("relevance_meta"), dict) else {}
    cites = int(meta.get("citations_domain_scan") or meta.get("citations_domain") or 0)
    domain_rel = float(meta.get("domain_relevance_pct") or 0)
    return rel * 1.5 + domain_rel * 1.2 + cites * 15.0


def _reddit_threads_from_citation_sources(
    sources: Optional[List[Dict[str, Any]]],
    *,
    exclude_keys: Optional[Set[str]] = None,
    validate: bool = True,
) -> List[Dict[str, str]]:
    """Hilos Reddit ya citados como fuentes en el análisis (prioridad por relevancia)."""
    skip = exclude_keys or set()
    ranked: List[Tuple[float, Dict[str, str]]] = []
    for source in sources or []:
        if not isinstance(source, dict):
            continue
        url = str(source.get("url") or "").strip()
        if not url or "reddit.com" not in url.lower():
            continue
        key = _reddit_thread_key({"thread_url": url})
        if key and key in skip:
            continue
        if validate:
            validated = _reddit_thread_row_from_url(url)
        else:
            title = str(source.get("title") or source.get("domain") or "").strip()
            validated = _reddit_thread_row_fast(url, title)
        if not validated:
            continue
        ranked.append((_reddit_source_relevance_score(source), validated))
    ranked.sort(key=lambda row: -row[0])
    out: List[Dict[str, str]] = []
    seen: Set[str] = set()
    for _, thread in ranked:
        key = _reddit_thread_key({"thread_url": thread["url"]})
        if key and key in seen:
            continue
        if key:
            seen.add(key)
        out.append(thread)
    return out


def _resolve_reddit_thread(
    brand: Brand,
    prompts: List[Dict[str, str]],
    idea: Optional[Dict[str, Any]],
    *,
    task_id: str = "",
    exclude_keys: Optional[Set[str]] = None,
    citation_sources: Optional[List[Dict[str, Any]]] = None,
    validate: bool = True,
    allow_serp: bool = True,
) -> Optional[Dict[str, str]]:
    idea = idea if isinstance(idea, dict) else {}
    reg = _reddit_threads_registry(brand)
    by_task = reg.get("by_task") if isinstance(reg.get("by_task"), dict) else {}
    tid = (task_id or "").strip()

    def _row_from_url(url: str, title: str = "") -> Optional[Dict[str, str]]:
        if validate:
            return _reddit_thread_row_from_url(url)
        return _reddit_thread_row_fast(url, title)

    if tid and tid in by_task:
        url = str(by_task[tid] or "").strip()
        if url:
            validated = _row_from_url(url)
            if validated:
                return validated

    skip = set(exclude_keys or []) | set(reg.get("used_keys") or [])

    existing = str(idea.get("thread_url") or "").strip()
    if existing:
        validated = _row_from_url(existing, str(idea.get("thread_title") or idea.get("title") or ""))
        if validated:
            key = _reddit_thread_key({"thread_url": validated["url"]})
            if not key or key not in skip:
                return validated

    from_plan = _reddit_thread_from_content_plan(brand, idea, exclude_keys=skip, validate=validate)
    if from_plan and from_plan.get("url"):
        if validate:
            validated = _reddit_thread_row_from_url(str(from_plan["url"]))
            if validated:
                return validated
        return from_plan

    for thread in _reddit_threads_from_citation_sources(
        citation_sources, exclude_keys=skip, validate=validate
    ):
        return thread

    if not allow_serp:
        return None

    prompt_texts = [p["text"] for p in prompts if p.get("text")]
    cc = (brand.country_iso or "AR").strip().upper()[:2]
    domain = (brand.url or "").replace("https://", "").replace("http://", "").strip("/")
    try:
        threads, _err = fetch_reddit_threads_for_content_plan(
            country_iso=cc,
            ahrefs_keywords=_brand_keyword_pool(brand, prompt_texts),
            prompt_texts=prompt_texts,
            max_threads=12,
            min_threads=1,
            serp_depth=32,
            domain=domain,
            serp_months_windows=[3],
        )
    except Exception as exc:
        logger.warning("playbook reddit thread lookup failed: %s", exc)
        return None
    for row in threads or []:
        if not isinstance(row, dict):
            continue
        url = str(row.get("url") or "").strip()
        if not url:
            continue
        key = _reddit_thread_key({"thread_url": url}) or _reddit_thread_post_id_key(url)
        if key and key in skip:
            continue
        validated = _reddit_thread_row_from_url(url)
        if validated:
            return validated
    return None


def _apply_reddit_thread_to_brief(
    brief: Dict[str, Any], reddit_thread: Optional[Dict[str, str]], *, english: bool = False
) -> Dict[str, Any]:
    if not reddit_thread or not reddit_thread.get("url"):
        return brief
    out = {
        **brief,
        "thread_url": reddit_thread.get("url") or "",
        "thread_title": reddit_thread.get("title") or "",
    }
    if not out.get("summary"):
        out["summary"] = (
            "Comment on the recommended active thread with a helpful, on-topic reply."
            if english
            else "Comentá en el hilo recomendado con una respuesta útil y alineada al tema."
        )
    return out


def _build_reddit_brief_fast(
    *,
    brand: Brand,
    prompts: List[Dict[str, str]],
    idea_context: Optional[Dict[str, Any]],
    task_id: str,
    playbook_slot: str,
    citation_sources: Optional[List[Dict[str, Any]]],
    english: bool,
) -> Tuple[Dict[str, Any], Optional[Dict[str, str]], str]:
    """Brief Reddit sin OpenAI ni SERP — usa copy del playbook + hilos ya conocidos."""
    idea_ctx = idea_context if isinstance(idea_context, dict) else {}
    reddit_thread = _resolve_reddit_thread(
        brand,
        prompts,
        idea_ctx,
        task_id=task_id,
        citation_sources=citation_sources,
        validate=True,
        allow_serp=False,
    )
    if reddit_thread:
        merged_idea = {**idea_ctx, "thread_url": reddit_thread.get("url") or ""}
    else:
        merged_idea = {k: v for k, v in idea_ctx.items() if k not in ("thread_url", "thread_title")}
    brief = _heuristic_brief(
        channel="reddit",
        playbook_slot=playbook_slot,
        idea=merged_idea,
        english=english,
    )
    brief = _apply_reddit_thread_to_brief(brief, reddit_thread, english=english)
    return _sanitize_brief_for_client(brief), reddit_thread, "heuristic"


def _sanitize_brief_for_client(brief: Dict[str, Any]) -> Dict[str, Any]:
    """Quita metadatos técnicos; deja copy accionable para la UI."""
    if not isinstance(brief, dict):
        return {}
    summary = str(brief.get("summary") or brief.get("why_this_works") or "").strip()
    draft = str(brief.get("draft_excerpt") or "").strip()
    mapped = str(brief.get("mapped_prompt") or "").strip()
    # Ignorar UUIDs o ids crudos como "prompt mapeado".
    if mapped and not re.match(r"^[0-9a-f-]{8,}$", mapped, re.I):
        if not summary:
            summary = mapped[:280]
    content_type = str(brief.get("content_type") or "").strip()
    fmt = str(brief.get("format") or "").strip()
    hook = str(brief.get("hook") or "").strip()
    if not summary and hook:
        summary = hook
    outline = brief.get("outline") if isinstance(brief.get("outline"), list) else []
    outline = [str(x).strip() for x in outline if str(x).strip()][:4]
    thread_url = str(brief.get("thread_url") or "").strip()
    thread_title = str(brief.get("thread_title") or "").strip()
    return {
        k: v
        for k, v in {
            "content_type": content_type,
            "format": fmt,
            "summary": summary[:600],
            "draft_excerpt": draft[:1200],
            "outline": outline,
            "thread_url": thread_url,
            "thread_title": thread_title[:200],
        }.items()
        if v
    }


def _heuristic_brief(
    *,
    channel: str,
    playbook_slot: str,
    idea: Optional[Dict[str, Any]],
    english: bool,
) -> Dict[str, Any]:
    idea = idea if isinstance(idea, dict) else {}
    title = str(idea.get("title") or idea.get("playbook_title") or "").strip()
    fmt = str(idea.get("format") or "").strip()
    slot = str(playbook_slot or "").lower()
    if english:
        content_type = {
            "reddit_post": "Participación en Reddit",
            "reddit_comment": "Participación en Reddit",
            "reddit_thread": "Participación en Reddit",
            "youtube": "YouTube video",
            "linkedin_article": "LinkedIn article",
            "gmb_post": "Google Business post",
            "social_carousel": "Social carousel",
        }.get(slot or channel, "Content piece")
    else:
        content_type = {
            "reddit_post": "Participación en Reddit",
            "reddit_comment": "Participación en Reddit",
            "reddit_thread": "Participación en Reddit",
            "youtube": "Video YouTube",
            "linkedin_article": "Artículo LinkedIn",
            "gmb_post": "Post Google Business",
            "social_carousel": "Carrusel RRSS",
        }.get(slot or channel, "Pieza de contenido")
    draft = str(idea.get("suggested_comment") or idea.get("subtitle") or idea.get("objective") or "")[:600]
    summary = draft or (f"Publicá en {content_type} con foco en {title}." if title else f"Publicá en {content_type}.")
    thread_url = str(idea.get("thread_url") or "").strip()
    thread_title = str(idea.get("thread_title") or idea.get("title") or "").strip()
    out = {
        "content_type": content_type,
        "format": fmt or content_type,
        "summary": summary[:600],
        "draft_excerpt": draft,
        "outline": [],
    }
    if thread_url:
        out["thread_url"] = thread_url
    if thread_title:
        out["thread_title"] = thread_title[:200]
    return out


def _apply_thread_to_reddit_item(item: Dict[str, Any], thread: Dict[str, str]) -> None:
    url = str(thread.get("url") or "").strip()
    if not url:
        return
    title = str(thread.get("title") or item.get("thread_title") or item.get("title") or "").strip()
    item["thread_url"] = url
    if title:
        item["thread_title"] = title


def attach_reddit_threads_to_playbook_ui(
    months_ui: List[Dict[str, Any]],
    brand: Brand,
    db: Optional[Session] = None,
    prompts: Optional[List[Dict[str, str]]] = None,
    citation_sources: Optional[List[Dict[str, Any]]] = None,
) -> None:
    """Adjunta hilos Reddit ya conocidos (registro, plan, URL existente). Sin SERP ni HTTP a Reddit."""
    if brand is None or not months_ui:
        return
    if prompts is None:
        prompts = _brand_prompts(db, str(brand.id)) if db is not None else []

    reg = _reddit_threads_registry(brand)
    skip: Set[str] = set(str(k) for k in (reg.get("used_keys") or []) if k)
    by_task = reg.get("by_task") if isinstance(reg.get("by_task"), dict) else {}
    citation_pool = _reddit_threads_from_citation_sources(
        citation_sources, exclude_keys=skip, validate=True
    )

    for month in months_ui:
        if not isinstance(month, dict):
            continue
        for fn in month.get("fortnights") or []:
            if not isinstance(fn, dict):
                continue
            for item in (fn.get("content_integrated") or {}).get("reddit") or []:
                if not isinstance(item, dict):
                    continue
                tid = str(item.get("playbook_task_id") or "")
                if tid and tid in by_task:
                    validated = _reddit_thread_row_from_url(str(by_task[tid] or ""))
                    if validated:
                        _apply_thread_to_reddit_item(item, validated)
                        key = _reddit_thread_key({"thread_url": validated["url"]})
                        if key:
                            skip.add(key)
                        continue
                existing = str(item.get("thread_url") or "").strip()
                if existing:
                    validated = _reddit_thread_row_from_url(existing)
                    if validated:
                        _apply_thread_to_reddit_item(item, validated)
                        key = _reddit_thread_key({"thread_url": validated["url"]})
                        if key:
                            skip.add(key)
                        continue
                    item.pop("thread_url", None)
                    item.pop("thread_title", None)
                from_plan = _reddit_thread_from_content_plan(
                    brand, item, exclude_keys=skip, validate=True
                )
                if from_plan and from_plan.get("url"):
                    _apply_thread_to_reddit_item(item, from_plan)
                    key = _reddit_thread_key({"thread_url": from_plan["url"]})
                    if key:
                        skip.add(key)
                    if db is not None and tid:
                        _register_playbook_reddit_thread(
                            db, brand, task_id=tid, thread_url=str(from_plan["url"])
                        )
                    continue
                for candidate in citation_pool:
                    key = _reddit_thread_key({"thread_url": candidate["url"]})
                    if key and key in skip:
                        continue
                    _apply_thread_to_reddit_item(item, candidate)
                    if key:
                        skip.add(key)
                    if db is not None and tid:
                        _register_playbook_reddit_thread(
                            db, brand, task_id=tid, thread_url=str(candidate["url"])
                        )
                    break
                citation_pool = _reddit_threads_from_citation_sources(
                    citation_sources, exclude_keys=skip, validate=True
                )


def resolve_playbook_reddit_thread(
    db: Session,
    brand: Brand,
    *,
    task_id: str,
    idea: Optional[Dict[str, Any]] = None,
    citation_sources: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Resuelve un hilo Reddit activo (incluye SERP si hace falta) y lo registra por task_id."""
    tid = (task_id or "").strip()
    if not tid:
        return {"ok": False, "error": "task_id requerido"}
    idea = idea if isinstance(idea, dict) else {}
    prompts = _brand_prompts(db, str(brand.id))
    reg = _reddit_threads_registry(brand)
    skip: Set[str] = set(str(k) for k in (reg.get("used_keys") or []) if k)
    resolved = _resolve_reddit_thread(
        brand,
        prompts,
        idea,
        task_id=tid,
        exclude_keys=skip,
        citation_sources=citation_sources,
    )
    if not resolved or not resolved.get("url"):
        return {"ok": False, "error": "no_thread_found"}
    _register_playbook_reddit_thread(db, brand, task_id=tid, thread_url=str(resolved["url"]))
    return {
        "ok": True,
        "thread_url": resolved["url"],
        "thread_title": str(resolved.get("title") or "").strip(),
    }


def _openai_brief(
    *,
    brand: Brand,
    prompts: List[Dict[str, str]],
    fanout: List[str],
    channel: str,
    playbook_slot: str,
    idea: Optional[Dict[str, Any]],
    fortnight_title: str,
    english: bool,
) -> Optional[Dict[str, Any]]:
    if not os.getenv("OPENAI_API_KEY", "").strip():
        return None
    idea = idea if isinstance(idea, dict) else {}
    name = (brand.official_name or brand.url or "").strip()
    domain = (brand.url or "").replace("https://", "").replace("http://", "").strip("/")
    prompts_block = "\n".join(f"- {p['text'][:400]}" for p in prompts[:8]) or "(none)"
    fanout_block = "\n".join(f"- {q}" for q in fanout[:10]) or "(none)"
    idea_json = json.dumps(
        {
            k: idea.get(k)
            for k in (
                "title",
                "subtitle",
                "format",
                "objective",
                "suggested_comment",
                "thread_url",
                "playbook_slot",
                "channel",
            )
            if idea.get(k)
        },
        ensure_ascii=False,
    )
    slot = playbook_slot or channel
    if english:
        system = "You are a senior GEO content strategist. Reply with valid UTF-8 JSON only."
        user = f"""Brand: {name} ({domain})
Fortnight focus: {fortnight_title}
Channel: {channel}
Playbook slot: {slot}
Existing idea metadata: {idea_json}

Brand prompts (context only — do NOT cite IDs or list fan-out queries in the output):
{prompts_block}

Query fanout (context only — do NOT repeat in output):
{fanout_block}

Return JSON exactly:
{{"content_type":"...","format":"...","summary":"...","outline":["..."],"draft_excerpt":"..."}}

Rules:
- summary: 1-2 plain sentences on WHAT to publish and WHY (no technical jargon, no prompt IDs, no fan-out lists).
- reddit_comment: draft_excerpt = publishable comment (2-5 sentences).
- reddit_thread: draft_excerpt = thread title + opening paragraph.
- youtube: draft_excerpt = short intro script; outline = 3-5 section titles max.
- linkedin / gmb / social_media: draft_excerpt = ready-to-publish copy, concise.
- Natural English. Actionable."""
    else:
        system = "Sos estratega senior de contenido GEO. Respondé solo JSON UTF-8 válido."
        user = f"""Marca: {name} ({domain})
Foco quincena: {fortnight_title}
Canal: {channel}
Slot playbook: {slot}
Metadata de idea existente: {idea_json}

Prompts de marca (solo contexto — NO cites IDs ni listes fan-out en la salida):
{prompts_block}

Query fanout (solo contexto — NO repitas en la salida):
{fanout_block}

JSON exacto:
{{"content_type":"...","format":"...","summary":"...","outline":["..."],"draft_excerpt":"..."}}

Reglas:
- summary: 1-2 frases claras sobre QUÉ publicar y POR QUÉ (sin jerga técnica, sin IDs, sin listas fan-out).
- reddit_comment: draft_excerpt = comentario publicable (2-5 frases).
- reddit_thread: draft_excerpt = titular + párrafo de apertura.
- youtube: draft_excerpt = intro corta; outline = 3-5 títulos de sección máx.
- linkedin / gmb / social_media: draft_excerpt = copy listo para publicar, conciso.
- Español natural. Accionable."""
    try:
        model = _brief_model()
        response = _client().chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            **openai_chat_sampling_kwargs(0.65, model=model),
            response_format={"type": "json_object"},
        )
        record_openai_chat_response(response)
        raw = _strip_code_fence(response.choices[0].message.content or "")
        data = json.loads(raw)
        if not isinstance(data, dict):
            return None
        for key in ("content_type", "format", "summary", "outline", "draft_excerpt"):
            if key not in data:
                data[key] = [] if key == "outline" else ""
        return _sanitize_brief_for_client(data)
    except Exception as exc:
        logger.warning("playbook brief OpenAI failed: %s", exc)
        return None


def get_playbook_content_brief(
    db: Session,
    *,
    brand: Brand,
    task_id: str,
    channel: str,
    fortnight_id: str = "",
    playbook_slot: str = "",
    idea_context: Optional[Dict[str, Any]] = None,
    fortnight_title: str = "",
    regenerate: bool = False,
) -> Dict[str, Any]:
    tid = (task_id or "").strip()
    ch = (channel or "").strip().lower()
    if not tid or not ch:
        return {"ok": False, "error": "task_id y channel son requeridos"}

    citation_sources = citation_sources_for_brand(db, str(brand.id))

    briefs = _load_brief_cache(brand)
    if not regenerate and tid in briefs and isinstance(briefs[tid], dict):
        row = briefs[tid]
        cached_brief = row.get("brief") if isinstance(row.get("brief"), dict) else {}
        brief = _sanitize_brief_for_client(cached_brief)
        if ch == "reddit":
            idea_ctx = idea_context if isinstance(idea_context, dict) else {}
            current_url = str(brief.get("thread_url") or idea_ctx.get("thread_url") or "").strip()
            if current_url and not reddit_thread_is_commentable(_reddit_thread_meta(current_url)):
                brief = {k: v for k, v in brief.items() if k not in ("thread_url", "thread_title")}
                current_url = ""
            elif current_url and not brief.get("thread_url"):
                brief = {
                    **brief,
                    "thread_url": current_url,
                    "thread_title": str(idea_ctx.get("thread_title") or idea_ctx.get("title") or "").strip(),
                }
            if not brief.get("thread_url"):
                reddit_thread = _resolve_reddit_thread(
                    brand,
                    _brand_prompts(db, str(brand.id)),
                    idea_context,
                    task_id=tid,
                    citation_sources=citation_sources,
                    validate=True,
                    allow_serp=False,
                )
                if reddit_thread:
                    brief = {
                        **brief,
                        "thread_url": reddit_thread.get("url") or "",
                        "thread_title": reddit_thread.get("title") or "",
                    }
        return {
            "ok": True,
            "brief": brief,
            "cached": True,
            "copy_source": row.get("copy_source", "openai"),
            "generated_at": row.get("generated_at"),
        }

    prompts = _brand_prompts(db, str(brand.id))
    prompt_texts = [p["text"] for p in prompts]
    cc = (brand.country_iso or "AR").strip().upper()[:2]
    english = content_plan_output_english(cc, prompt_texts)
    fanout = _fanout_for_brand(brand, prompts)

    if ch == "reddit" and not regenerate:
        brief, reddit_thread, copy_source = _build_reddit_brief_fast(
            brand=brand,
            prompts=prompts,
            idea_context=idea_context,
            task_id=tid,
            playbook_slot=playbook_slot,
            citation_sources=citation_sources,
            english=english,
        )
        if reddit_thread and reddit_thread.get("url"):
            _register_playbook_reddit_thread(db, brand, task_id=tid, thread_url=str(reddit_thread["url"]))
        generated_at = datetime.now(timezone.utc).isoformat()
        briefs[tid] = {
            "brief": brief,
            "copy_source": copy_source,
            "generated_at": generated_at,
            "channel": ch,
            "playbook_slot": playbook_slot,
        }
        _save_brief_cache(db, brand, briefs)
        return {
            "ok": True,
            "brief": brief,
            "cached": False,
            "copy_source": copy_source,
            "generated_at": generated_at,
        }

    reddit_thread: Optional[Dict[str, str]] = None
    if ch == "reddit":
        reddit_thread = _resolve_reddit_thread(
            brand,
            prompts,
            idea_context,
            task_id=tid,
            citation_sources=citation_sources,
            validate=True,
            allow_serp=True,
        )
        if isinstance(idea_context, dict):
            if reddit_thread:
                idea_context = {**idea_context, "thread_url": reddit_thread.get("url") or ""}
            else:
                idea_context = {k: v for k, v in idea_context.items() if k not in ("thread_url", "thread_title")}

    brief = _openai_brief(
        brand=brand,
        prompts=prompts,
        fanout=fanout,
        channel=ch,
        playbook_slot=playbook_slot,
        idea=idea_context,
        fortnight_title=fortnight_title or fortnight_id,
        english=english,
    )
    copy_source = "openai"
    if not brief:
        brief = _heuristic_brief(
            channel=ch,
            playbook_slot=playbook_slot,
            idea=idea_context,
            english=english,
        )
        copy_source = "heuristic"

    if reddit_thread:
        brief = _apply_reddit_thread_to_brief(brief, reddit_thread, english=english)
        if ch == "reddit" and not brief.get("summary"):
            if english:
                brief["summary"] = "Comment on the recommended active thread (last 3 months) with a helpful, on-topic reply."
            else:
                brief["summary"] = "Comentá en el hilo activo recomendado (últimos 3 meses) con una respuesta útil y alineada al tema."

    brief = _sanitize_brief_for_client(brief)
    if ch == "reddit" and reddit_thread and reddit_thread.get("url"):
        _register_playbook_reddit_thread(db, brand, task_id=tid, thread_url=str(reddit_thread["url"]))
    generated_at = datetime.now(timezone.utc).isoformat()
    briefs[tid] = {
        "brief": brief,
        "copy_source": copy_source,
        "generated_at": generated_at,
        "channel": ch,
        "playbook_slot": playbook_slot,
    }
    _save_brief_cache(db, brand, briefs)

    return {
        "ok": True,
        "brief": brief,
        "cached": False,
        "copy_source": copy_source,
        "generated_at": generated_at,
    }
