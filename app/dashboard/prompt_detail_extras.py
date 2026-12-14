"""Fan-out Cloro y términos repetidos para la página de detalle de un prompt."""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.dashboard.analytics import openai_chat_sampling_kwargs
from app.dashboard.cloro_query_fanout import (
    FANOUT_FETCH_PROVIDERS,
    load_brand_fanout_cache,
    save_brand_fanout_cache,
    sync_cache_from_finished_scans,
)
from app.dashboard.scan_api_costs import record_openai_chat_response
from app.setup.models import Brand

logger = logging.getLogger(__name__)

FANOUT_MAX = 10
REPEATED_TERMS_MAX = 10
REPEATED_TERMS_MIN_WORDS = 2


def _norm_text(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().casefold())


def filter_fanout_queries(queries: List[str], prompt_text: str, *, max_n: int = FANOUT_MAX) -> List[str]:
    """Excluye queries idénticas al prompt (sin fan-out real)."""
    prompt_norm = _norm_text(prompt_text)
    out: List[str] = []
    seen: set[str] = set()
    for raw in queries or []:
        q = str(raw or "").strip()
        if not q:
            continue
        qn = _norm_text(q)
        if prompt_norm and qn == prompt_norm:
            continue
        if qn in seen:
            continue
        seen.add(qn)
        out.append(q)
        if len(out) >= max_n:
            break
    return out


def merge_fanout_from_providers(
    by_provider: Dict[str, List[str]],
    prompt_text: str,
    *,
    provider_order: Optional[List[str]] = None,
    max_n: int = FANOUT_MAX,
) -> List[str]:
    """Unifica fan-out de varios LLM en una sola lista (máx. max_n), sin duplicados."""
    order = provider_order or list(FANOUT_FETCH_PROVIDERS)
    merged: List[str] = []
    for prov in order:
        merged.extend(by_provider.get(prov) or [])
    return filter_fanout_queries(merged, prompt_text, max_n=max_n)


def _collect_fanout_by_provider(cached_prompt: Optional[Dict[str, Any]], prompt_text: str) -> Dict[str, List[str]]:
    by_prov: Dict[str, List[str]] = {}
    bp = (cached_prompt or {}).get("by_provider") if isinstance(cached_prompt, dict) else {}
    if not isinstance(bp, dict):
        bp = {}
    for prov in FANOUT_FETCH_PROVIDERS:
        merged: List[str] = []
        for ent in bp.get(prov) or []:
            if isinstance(ent, dict):
                merged.extend(ent.get("queries") or [])
        by_prov[prov] = merged
    return by_prov


def _collect_fanout_unified(cached_prompt: Optional[Dict[str, Any]], prompt_text: str) -> List[str]:
    by_prov = _collect_fanout_by_provider(cached_prompt, prompt_text)
    return merge_fanout_from_providers(by_prov, prompt_text, max_n=FANOUT_MAX)


def _collect_branding_labels(
    db: Session,
    brand: Brand,
    *,
    scan: Optional[Any] = None,
    prompt_id: Optional[str] = None,
) -> List[str]:
    from app.dashboard.geo_recommendations import _primary_brand_name
    from app.dashboard.routes import _brand_display_name_for_panel

    labels: List[str] = []
    seen: set[str] = set()

    def add(raw: Optional[str]) -> None:
        s = (raw or "").strip()
        if not s or len(s) < 2:
            return
        k = _norm_text(s)
        if k in seen:
            return
        seen.add(k)
        labels.append(s)

    add(getattr(brand, "official_name", None))
    add(_primary_brand_name(brand))
    if scan is not None:
        add(_brand_display_name_for_panel(db, brand, scan))
    for v in brand.variations or []:
        add(getattr(v, "variation", None))
    url = (brand.url or "").strip()
    if url:
        from urllib.parse import urlparse

        host = (urlparse(url if "://" in url else f"https://{url}").hostname or "").strip()
        if host:
            add(host)
            add(host.removeprefix("www."))

    if scan is not None and isinstance(getattr(scan, "summary", None), dict):
        sm = scan.summary
        for c in sm.get("competitors") or []:
            if isinstance(c, dict):
                add(c.get("name"))
        if prompt_id:
            by_p = sm.get("competitors_by_prompt") or {}
            if isinstance(by_p, dict):
                for c in by_p.get(prompt_id) or []:
                    if isinstance(c, dict):
                        add(c.get("name"))
    return labels


def _term_matches_branding(term: str, branding_labels: List[str]) -> bool:
    tn = _norm_text(term)
    if not tn:
        return True
    for label in branding_labels:
        ln = _norm_text(label)
        if not ln or len(ln) < 2:
            continue
        if tn == ln:
            return True
        shorter, longer = (tn, ln) if len(tn) <= len(ln) else (ln, tn)
        if len(shorter) >= 3 and shorter in longer:
            return True
    return False


def _term_word_count(s: str) -> int:
    return len(re.findall(r"\S+", (s or "").strip()))


def _filter_repeated_terms(
    terms: List[str],
    branding_labels: List[str],
    *,
    min_words: int,
) -> List[str]:
    out: List[str] = []
    seen: set[str] = set()
    for item in terms or []:
        s = str(item or "").strip()
        if not s or _term_word_count(s) < min_words:
            continue
        if _term_matches_branding(s, branding_labels):
            continue
        k = _norm_text(s)
        if k in seen:
            continue
        seen.add(k)
        out.append(s)
        if len(out) >= REPEATED_TERMS_MAX:
            break
    return out


def filter_repeated_terms_branding(terms: List[str], branding_labels: List[str]) -> List[str]:
    multi = _filter_repeated_terms(terms, branding_labels, min_words=REPEATED_TERMS_MIN_WORDS)
    if multi:
        return multi
    return _filter_repeated_terms(terms, branding_labels, min_words=1)


def _response_texts_for_prompt(db: Session, scan_id: str, prompt_id: str) -> List[str]:
    from app.dashboard.models import RawResponse, ScanResult

    rows = (
        db.query(RawResponse)
        .join(ScanResult, RawResponse.scan_result_id == ScanResult.id)
        .filter(ScanResult.scan_id == scan_id, ScanResult.prompt_id == prompt_id)
        .all()
    )
    out: List[str] = []
    for r in rows:
        t = (getattr(r, "response_text", None) or "").strip()
        if t:
            out.append(t)
    return out


def _read_cached_repeated_terms(cached_prompt: Optional[Dict[str, Any]], scan_id: str) -> Optional[List[str]]:
    if not isinstance(cached_prompt, dict):
        return None
    rt = cached_prompt.get("repeated_terms")
    if not isinstance(rt, dict):
        return None
    if str(rt.get("scan_id") or "") != str(scan_id):
        return None
    terms = rt.get("terms")
    if not isinstance(terms, list):
        return None
    return [str(x).strip() for x in terms if str(x).strip()]


def _write_cached_repeated_terms(
    cache: Dict[str, Any],
    *,
    prompt_id: str,
    prompt_text: str,
    scan_id: str,
    terms: List[str],
) -> None:
    prompts = cache.setdefault("prompts", {})
    if not isinstance(prompts, dict):
        prompts = {}
        cache["prompts"] = prompts
    row = prompts.setdefault(prompt_id, {"prompt_text": prompt_text, "by_provider": {}})
    row["prompt_text"] = prompt_text
    row["repeated_terms"] = {
        "scan_id": scan_id,
        "terms": list(terms)[:REPEATED_TERMS_MAX],
    }


def extract_repeated_terms_openai(
    prompt_text: str,
    response_texts: List[str],
    branding_labels: Optional[List[str]] = None,
) -> List[str]:
    from app.setup.ai_logic import _client

    chunks = [(t or "").strip()[:4000] for t in (response_texts or []) if (t or "").strip()]
    if not chunks:
        return []
    combined = "\n---\n".join(chunks)[:50000]
    branding_block = ""
    labels = [x.strip() for x in (branding_labels or []) if x and str(x).strip()]
    if labels:
        branding_block = (
            "\nExcluí términos que sean nombres de marca propia o de competidores mencionados. "
            "Marcas a excluir: "
            + ", ".join(labels[:40])
            + ".\n"
        )
    user_prompt = f"""Analizá estas respuestas de distintos modelos de IA al mismo prompt del usuario.

Prompt del usuario:
{(prompt_text or '')[:900]}

Respuestas (separadas por ---):
{combined}
{branding_block}
Extraé hasta {REPEATED_TERMS_MAX} frases cortas que se repiten o son centrales en las respuestas.
Priorizá frases de 2 a 3 palabras; si no hay suficientes, podés incluir términos de una palabra.
Excluí stopwords vacías, saludos, nombres de marcas (propias o competidores) y texto casi idéntico al prompt original.
Priorizá keywords útiles (productos, servicios, ubicaciones, categorías, intención de búsqueda).
Respondé SOLO JSON válido, sin markdown: {{"terms": ["término 1", "término 2"]}}"""

    try:
        response = _client().chat.completions.create(
            model="gpt-6-luna",
            messages=[{"role": "user", "content": user_prompt}],
            **openai_chat_sampling_kwargs(0.2, model="gpt-6-luna"),
        )
        record_openai_chat_response(response)
        raw = (response.choices[0].message.content or "").strip()
        if raw.startswith("```"):
            lines = raw.split("\n")
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            raw = "\n".join(lines)
        data = json.loads(raw)
        terms_raw = data.get("terms") if isinstance(data, dict) else []
        if not isinstance(terms_raw, list):
            return []
        out: List[str] = []
        seen: set[str] = set()
        for item in terms_raw:
            s = str(item or "").strip()
            if not s or len(s) > 80:
                continue
            k = _norm_text(s)
            if k in seen:
                continue
            seen.add(k)
            out.append(s)
            if len(out) >= REPEATED_TERMS_MAX:
                break
        return filter_repeated_terms_branding(out, labels)
    except Exception as e:
        logger.warning("repeated terms OpenAI failed: %s", e)
        return []


def get_prompt_detail_extras(
    db: Session,
    brand: Brand,
    *,
    prompt_id: str,
    prompt_text: str,
    scan_id: Optional[str] = None,
) -> Dict[str, Any]:
    from app.dashboard.models import Scan

    scan = db.query(Scan).filter(Scan.id == scan_id).first() if scan_id else None
    branding_labels = _collect_branding_labels(db, brand, scan=scan, prompt_id=prompt_id)

    sync_cache_from_finished_scans(db, brand, max_scans=8, prompt_id=prompt_id)
    db.refresh(brand)
    cache = load_brand_fanout_cache(brand)
    cached_prompt = (cache.get("prompts") or {}).get(prompt_id) if isinstance(cache.get("prompts"), dict) else None
    text = (prompt_text or (cached_prompt or {}).get("prompt_text") or "").strip()

    fanout = _collect_fanout_unified(cached_prompt if isinstance(cached_prompt, dict) else None, text)

    repeated_terms: List[str] = []
    if scan_id:
        cached_terms = _read_cached_repeated_terms(cached_prompt if isinstance(cached_prompt, dict) else None, scan_id)
        if cached_terms is not None:
            repeated_terms = filter_repeated_terms_branding(cached_terms, branding_labels)
        else:
            texts = _response_texts_for_prompt(db, scan_id, prompt_id)
            repeated_terms = extract_repeated_terms_openai(text, texts, branding_labels)
            _write_cached_repeated_terms(
                cache,
                prompt_id=prompt_id,
                prompt_text=text,
                scan_id=scan_id,
                terms=repeated_terms,
            )
            save_brand_fanout_cache(db, brand, cache)
            try:
                db.commit()
            except Exception:
                db.rollback()
                raise

    return {
        "prompt_id": prompt_id,
        "scan_id": scan_id,
        "query_fanout": fanout,
        "repeated_terms": repeated_terms[:REPEATED_TERMS_MAX],
    }
