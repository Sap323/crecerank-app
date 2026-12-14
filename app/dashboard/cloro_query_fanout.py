"""
Query fan-out de Cloro (searchQueries) por proveedor — caché en brands.query_fanout_cache.
https://docs.cloro.dev/guides/providers#query-fan-out-support
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.dashboard.llm_scan_config import RUNS_PER_LLM
from app.setup.models import AnalysisPrompt, Brand

logger = logging.getLogger(__name__)

CACHE_VERSION = 1

QUERY_FANOUT_PROVIDER_META: Dict[str, Dict[str, Any]] = {
    "chatgpt": {
        "supported": True,
        "fetch_live": True,
        "request_note": "include.searchQueries: true",
        "docs": "https://docs.cloro.dev/api-reference/endpoint/monitor-chatgpt",
    },
    "perplexity": {
        "supported": True,
        "fetch_live": True,
        "request_note": "Incluido en monitor/perplexity",
        "docs": "https://docs.cloro.dev/api-reference/endpoint/monitor-perplexity",
    },
    "aioverview": {
        "supported": False,
        "fetch_live": False,
        "request_note": "Sin query fan-out",
        "docs": "https://docs.cloro.dev/guides/providers#query-fan-out-support",
    },
    "gemini": {
        "supported": False,
        "fetch_live": False,
        "request_note": "Sin query fan-out",
        "docs": "https://docs.cloro.dev/guides/providers#query-fan-out-support",
    },
}

FANOUT_FETCH_PROVIDERS: Tuple[str, ...] = ("chatgpt", "perplexity")


def _add_query_item(item: Any, out: List[str]) -> None:
    """Acepta string directo (Perplexity post-jul-2026) u objeto con .query/.text/…"""
    if isinstance(item, str):
        s = item.strip()
        if s:
            out.append(s)
    elif isinstance(item, dict):
        for key in ("query", "text", "searchQuery", "search_query", "q"):
            v = item.get(key)
            if isinstance(v, str) and v.strip():
                out.append(v.strip())
                return


def _dedupe_queries(queries: List[str]) -> List[str]:
    seen: set[str] = set()
    deduped: List[str] = []
    for q in queries:
        k = q.casefold()
        if k not in seen:
            seen.add(k)
            deduped.append(q)
    return deduped


def extract_search_queries_from_cloro_result(res: Any) -> List[str]:
    """
    Fan-out de búsqueda web (no map).
    ChatGPT: result.searchQueries. Perplexity (desde ~15 jul 2026): result.search_model_queries
    como array de strings (antes objetos con .query).
    """
    if not isinstance(res, dict):
        return []
    out: List[str] = []

    def _walk(obj: Any) -> None:
        if not isinstance(obj, dict):
            return
        # mapSearchQueries es distinto (tool de mapas); no mezclar con fan-out web.
        for key in (
            "searchQueries",
            "search_queries",
            "search_model_queries",
            "searchModelQueries",
            "queryFanout",
            "query_fan_out",
            "fanOutQueries",
        ):
            raw = obj.get(key)
            if isinstance(raw, list):
                for x in raw:
                    _add_query_item(x, out)
            elif isinstance(raw, str) and raw.strip():
                out.append(raw.strip())
        for sub_key in ("aioverview", "google", "chatgpt", "perplexity", "gemini", "grok", "result"):
            sub = obj.get(sub_key)
            if isinstance(sub, dict):
                _walk(sub)

    _walk(res)
    return _dedupe_queries(out)


def extract_map_search_queries_from_cloro_result(res: Any) -> List[str]:
    """
    ChatGPT map tool queries (include.searchQueries: true → result.mapSearchQueries).
    Distinto de searchQueries (fan-out web). Puede venir vacío en formato mobile-web.
    """
    if not isinstance(res, dict):
        return []
    out: List[str] = []

    def _walk(obj: Any) -> None:
        if not isinstance(obj, dict):
            return
        for key in ("mapSearchQueries", "map_search_queries"):
            raw = obj.get(key)
            if isinstance(raw, list):
                for x in raw:
                    _add_query_item(x, out)
            elif isinstance(raw, str) and raw.strip():
                out.append(raw.strip())
        for sub_key in ("chatgpt", "result"):
            sub = obj.get(sub_key)
            if isinstance(sub, dict):
                _walk(sub)

    _walk(res)
    return _dedupe_queries(out)


def merge_search_queries_into_extracts(provider: str, res: dict, extracts: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    base = dict(extracts) if isinstance(extracts, dict) else {}
    queries = extract_search_queries_from_cloro_result(res)
    if queries:
        base["search_queries"] = queries
    map_queries = extract_map_search_queries_from_cloro_result(res)
    if map_queries:
        base["map_search_queries"] = map_queries
    meta = QUERY_FANOUT_PROVIDER_META.get((provider or "").strip().lower())
    if meta:
        base["query_fanout_supported"] = bool(meta.get("supported"))
    return base


def _queries_from_stored_extracts(extracts: Any) -> List[str]:
    if not isinstance(extracts, dict):
        return []
    sq = extracts.get("search_queries")
    if isinstance(sq, list):
        return [str(x).strip() for x in sq if isinstance(x, (str, int, float)) and str(x).strip()]
    return []


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _empty_cache() -> Dict[str, Any]:
    return {"version": CACHE_VERSION, "updated_at": _now_iso(), "prompts": {}}


def load_brand_fanout_cache(brand: Brand) -> Dict[str, Any]:
    raw = brand.query_fanout_cache
    if not isinstance(raw, dict):
        return _empty_cache()
    prompts = raw.get("prompts")
    if not isinstance(prompts, dict):
        return _empty_cache()
    return {"version": CACHE_VERSION, "updated_at": raw.get("updated_at"), "prompts": dict(prompts)}


def save_brand_fanout_cache(db: Session, brand: Brand, cache: Dict[str, Any]) -> None:
    cache["version"] = CACHE_VERSION
    cache["updated_at"] = _now_iso()
    brand.query_fanout_cache = cache
    flag_modified(brand, "query_fanout_cache")
    db.add(brand)


def _entry_key(ent: Dict[str, Any]) -> str:
    return "|".join(
        [
            str(ent.get("source") or ""),
            str(ent.get("scan_id") or ""),
            str(ent.get("provider") or ""),
            str(ent.get("run_index") or ""),
            str(ent.get("fetched_at") or "")[:19],
        ]
    )


def _merge_provider_entries(existing: List[Dict[str, Any]], new_entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_key: Dict[str, Dict[str, Any]] = {}
    for ent in existing or []:
        if isinstance(ent, dict):
            by_key[_entry_key(ent)] = ent
    for ent in new_entries or []:
        if isinstance(ent, dict):
            by_key[_entry_key(ent)] = ent
    return list(by_key.values())


def upsert_fanout_in_cache(
    cache: Dict[str, Any],
    *,
    prompt_id: str,
    prompt_text: str,
    provider: str,
    queries: List[str],
    source: str,
    scan_id: Optional[str] = None,
    run_index: Optional[int] = None,
    raw_response_id: Optional[str] = None,
    cloro_error: Optional[str] = None,
) -> None:
    prov = (provider or "").strip().lower()
    if prov not in FANOUT_FETCH_PROVIDERS and prov not in QUERY_FANOUT_PROVIDER_META:
        return
    prompts = cache.setdefault("prompts", {})
    if not isinstance(prompts, dict):
        prompts = {}
        cache["prompts"] = prompts
    row = prompts.setdefault(
        prompt_id,
        {"prompt_text": prompt_text, "by_provider": {}},
    )
    row["prompt_text"] = prompt_text
    by_prov = row.setdefault("by_provider", {})
    if not isinstance(by_prov, dict):
        by_prov = {}
        row["by_provider"] = by_prov
    ent = {
        "queries": list(queries or []),
        "query_count": len(queries or []),
        "source": source,
        "provider": prov,
        "scan_id": scan_id,
        "run_index": run_index,
        "raw_response_id": raw_response_id,
        "fetched_at": _now_iso(),
        "cloro_error": cloro_error,
    }
    by_prov[prov] = _merge_provider_entries(
        by_prov.get(prov) if isinstance(by_prov.get(prov), list) else [],
        [ent],
    )


def record_fanout_from_raw_response(
    db: Session,
    brand: Brand,
    *,
    prompt_id: str,
    prompt_text: str,
    provider: str,
    cloro_extracts: Any,
    scan_id: str,
    run_index: int,
    raw_response_id: Optional[str],
) -> None:
    prov = (provider or "").strip().lower()
    if prov not in FANOUT_FETCH_PROVIDERS:
        return
    queries = _queries_from_stored_extracts(cloro_extracts)
    if not queries:
        return
    cache = load_brand_fanout_cache(brand)
    upsert_fanout_in_cache(
        cache,
        prompt_id=prompt_id,
        prompt_text=prompt_text,
        provider=prov,
        queries=queries,
        source="scan",
        scan_id=scan_id,
        run_index=run_index,
        raw_response_id=raw_response_id,
    )
    save_brand_fanout_cache(db, brand, cache)


def get_first_brand_prompt(db: Session, brand: Brand) -> Optional[AnalysisPrompt]:
    """Primer prompt de la marca (order asc, id asc)."""
    return (
        db.query(AnalysisPrompt)
        .filter(AnalysisPrompt.brand_id == brand.id, AnalysisPrompt.deleted_at.is_(None))
        .order_by(AnalysisPrompt.order.asc(), AnalysisPrompt.id.asc())
        .first()
    )


def sync_cache_from_finished_scans(
    db: Session,
    brand: Brand,
    *,
    max_scans: int = 5,
    prompt_id: Optional[str] = None,
) -> int:
    """Importa search_queries de raw_responses (solo chatgpt/perplexity) al caché de marca."""
    from app.dashboard.models import RawResponse, Scan, ScanResult

    scan_ids = [
        s.id
        for s in (
            db.query(Scan)
            .filter(Scan.brand_id == brand.id, Scan.finished_at.isnot(None))
            .order_by(Scan.finished_at.desc())
            .limit(max(1, min(max_scans, 10)))
            .all()
        )
    ]
    if not scan_ids:
        return 0
    cache = load_brand_fanout_cache(brand)
    n = 0
    q = (
        db.query(RawResponse, ScanResult, Scan)
        .join(ScanResult, RawResponse.scan_result_id == ScanResult.id)
        .join(Scan, ScanResult.scan_id == Scan.id)
        .filter(Scan.id.in_(scan_ids))
        .filter(ScanResult.provider.in_(list(FANOUT_FETCH_PROVIDERS)))
    )
    if prompt_id:
        q = q.filter(ScanResult.prompt_id == prompt_id)
    rows = q.all()
    for raw, sr, scan in rows:
        queries = _queries_from_stored_extracts(raw.cloro_extracts)
        if not queries:
            continue
        upsert_fanout_in_cache(
            cache,
            prompt_id=sr.prompt_id,
            prompt_text=(raw.prompt or "")[:2000],
            provider=sr.provider,
            queries=queries,
            source="scan",
            scan_id=scan.id,
            run_index=int(sr.run_index or 1),
            raw_response_id=raw.id,
        )
        n += 1
    save_brand_fanout_cache(db, brand, cache)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    return n


def prompt_ids_with_finished_scans(db: Session, brand_id: str) -> Set[str]:
    from app.dashboard.models import Scan, ScanResult

    rows = (
        db.query(ScanResult.prompt_id)
        .join(Scan, ScanResult.scan_id == Scan.id)
        .filter(Scan.brand_id == brand_id, Scan.finished_at.isnot(None))
        .distinct()
        .all()
    )
    return {str(r[0]) for r in rows if r and r[0]}


def _row_from_cache_prompt(
    prompt: AnalysisPrompt,
    cached: Optional[Dict[str, Any]],
    *,
    analyzed: bool,
) -> Dict[str, Any]:
    by_prov: Dict[str, List[Dict[str, Any]]] = {}
    if isinstance(cached, dict):
        raw_bp = cached.get("by_provider")
        if isinstance(raw_bp, dict):
            for prov, entries in raw_bp.items():
                if prov in FANOUT_FETCH_PROVIDERS or (QUERY_FANOUT_PROVIDER_META.get(prov) or {}).get("supported"):
                    by_prov[prov] = entries if isinstance(entries, list) else []
    all_unique: List[str] = []
    seen: set[str] = set()
    for entries in by_prov.values():
        for ent in entries:
            if not isinstance(ent, dict):
                continue
            for q in ent.get("queries") or []:
                k = str(q).casefold()
                if k not in seen:
                    seen.add(k)
                    all_unique.append(str(q))
    return {
        "prompt_id": prompt.id,
        "prompt_text": (cached or {}).get("prompt_text") or prompt.text,
        "order": int(prompt.order or 0),
        "included_in_scan": bool(prompt.included_in_scan),
        "analyzed": analyzed,
        "by_provider": by_prov,
        "all_queries_unique": all_unique,
        "total_unique_queries": len(all_unique),
        "status": "cached",
    }


def _row_has_stored_scan_queries(row: Dict[str, Any]) -> bool:
    for entries in (row.get("by_provider") or {}).values():
        if not isinstance(entries, list):
            continue
        for ent in entries:
            if not isinstance(ent, dict):
                continue
            if ent.get("source") == "scan" and (ent.get("queries") or []):
                return True
    return False


def get_query_fanout_panel(
    db: Session,
    brand: Brand,
    *,
    max_scans: int = 5,
) -> Dict[str, Any]:
    """Admin test: solo el 1.er prompt; lee searchQueries de análisis terminados (sin Cloro live)."""
    from app.dashboard.cloro_api import CLORO_API_KEY

    first = get_first_brand_prompt(db, brand)
    if not first:
        return {
            "ok": True,
            "brand_id": brand.id,
            "first_prompt_only": True,
            "cache_updated_at": None,
            "country_iso": (brand.country_iso or "US").strip().upper() or "US",
            "max_scans": max_scans,
            "runs_per_llm": RUNS_PER_LLM,
            "cloro_configured": bool((CLORO_API_KEY or "").strip()),
            "provider_meta": QUERY_FANOUT_PROVIDER_META,
            "fanout_providers": list(FANOUT_FETCH_PROVIDERS),
            "prompts": [],
            "docs_url": "https://docs.cloro.dev/guides/providers#query-fan-out-support",
            "hint": "La marca no tiene prompts guardados.",
        }

    sync_cache_from_finished_scans(db, brand, max_scans=max_scans, prompt_id=first.id)
    db.refresh(brand)
    cache = load_brand_fanout_cache(brand)
    analyzed_ids = prompt_ids_with_finished_scans(db, brand.id)
    cached = (cache.get("prompts") or {}).get(first.id) if isinstance(cache.get("prompts"), dict) else None
    row = _row_from_cache_prompt(first, cached, analyzed=first.id in analyzed_ids)
    has_stored = _row_has_stored_scan_queries(row)

    hint = (
        "Datos leídos de análisis ya guardados (raw_responses.cloro_extracts). "
        "No hace falta un análisis nuevo si el último scan se ejecutó con searchQueries."
    )
    if first.id in analyzed_ids and not has_stored and not row.get("all_queries_unique"):
        hint = (
            "Hay análisis terminados pero sin searchQueries guardados (scan anterior al cambio). "
            "Opciones: «Cloro en vivo» abajo (solo este prompt) o correr un análisis nuevo en la marca."
        )

    return {
        "ok": True,
        "brand_id": brand.id,
        "first_prompt_only": True,
        "first_prompt_id": first.id,
        "cache_updated_at": cache.get("updated_at"),
        "country_iso": (brand.country_iso or "US").strip().upper() or "US",
        "max_scans": max_scans,
        "runs_per_llm": RUNS_PER_LLM,
        "cloro_configured": bool((CLORO_API_KEY or "").strip()),
        "provider_meta": QUERY_FANOUT_PROVIDER_META,
        "fanout_providers": list(FANOUT_FETCH_PROVIDERS),
        "prompts": [row],
        "has_stored_scan_queries": has_stored,
        "hint": hint,
        "docs_url": "https://docs.cloro.dev/guides/providers#query-fan-out-support",
    }


def fetch_prompt_fanout_live(db: Session, brand: Brand, prompt: AnalysisPrompt) -> Dict[str, Any]:
    """Cloro live solo chatgpt + perplexity; persiste en query_fanout_cache (admin: 1.er prompt)."""
    from app.dashboard.cloro_api import CLORO_API_KEY, _query_llm, _query_one

    first = get_first_brand_prompt(db, brand)
    if first and first.id != prompt.id:
        return {
            "ok": False,
            "error": "En testing solo se permite query fan-out live del primer prompt de la marca.",
            "prompt_id": prompt.id,
            "first_prompt_id": first.id,
        }

    text = (prompt.text or "").strip()
    if not text:
        return {"ok": False, "error": "Prompt vacío", "prompt_id": prompt.id}
    if not (CLORO_API_KEY or "").strip():
        return {"ok": False, "error": "CLORO_API_KEY no configurada", "prompt_id": prompt.id}

    country = (brand.country_iso or "US").strip().upper() or "US"
    cache = load_brand_fanout_cache(brand)

    for prov in FANOUT_FETCH_PROVIDERS:
        try:
            # Perplexity: DataForSEO live (fan_out_queries). ChatGPT sigue en Cloro.
            result = _query_llm(text, country, prov) if prov == "perplexity" else _query_one(text, country, prov)
            extracts = result.get("cloro_extracts") if isinstance(result, dict) else None
            queries = _queries_from_stored_extracts(extracts)
            err = None if result.get("success") else (result.get("error") or "error")
            upsert_fanout_in_cache(
                cache,
                prompt_id=prompt.id,
                prompt_text=text,
                provider=prov,
                queries=queries,
                source="live",
                cloro_error=err,
            )
        except Exception as e:
            logger.warning("query fanout live %s prompt %s: %s", prov, prompt.id, e)
            upsert_fanout_in_cache(
                cache,
                prompt_id=prompt.id,
                prompt_text=text,
                provider=prov,
                queries=[],
                source="live",
                cloro_error=str(e)[:500],
            )

    save_brand_fanout_cache(db, brand, cache)
    db.commit()
    db.refresh(brand)

    row = _row_from_cache_prompt(
        prompt,
        (load_brand_fanout_cache(brand).get("prompts") or {}).get(prompt.id),
        analyzed=True,
    )
    row["status"] = "live_done"
    return {"ok": True, "prompt": row}
