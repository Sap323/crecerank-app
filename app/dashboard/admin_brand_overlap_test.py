"""
Admin Testing: overlap de marcas recomendadas entre LLMs (Cloro).
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from app.dashboard.admin_bulk_prompt_test import (
    ADMIN_BULK_PROVIDERS,
    build_admin_testing_async_payload,
)
from app.dashboard.analytics import (
    OPENAI_ANALYTICS_MODEL,
    _normalize_competitor_domain_hostname,
    _strip_openai_json_fence,
    extract_recommended_brands_openai,
    openai_chat_sampling_kwargs,
)
from app.dashboard.cloro_api import CloroPoolTimeout, run_queries_concurrent
from app.dashboard.scan_api_costs import record_openai_chat_response
from app.prompt_limits import (
    clamp_analysis_prompt_text,
    prompt_text_validation_error,
)

logger = logging.getLogger(__name__)

JOB_TYPE = "brand_overlap"
ADMIN_BRAND_OVERLAP_MAX_PROMPTS = 100
ADMIN_BRAND_OVERLAP_RUNS_PER_LLM = 1
LLM_SOURCES: Tuple[str, ...] = ADMIN_BULK_PROVIDERS
BRAND_OVERLAP_SOURCES: Tuple[str, ...] = LLM_SOURCES
_JOB_TTL_SEC = 3600
_ADMIN_JOBS_MAX_STORED = 80
_HEARTBEAT_INTERVAL_SEC = 30.0
_HEARTBEAT_STALE_SEC = float(os.getenv("ADMIN_BRAND_OVERLAP_HEARTBEAT_STALE_SEC", "300"))
_ORPHAN_JOB_ERROR = (
    "El análisis se interrumpió (reinicio o reciclado del servidor). "
    "Volvé a ejecutarlo; con muchos prompts probá en tandas más chicas."
)

_jobs_lock = threading.Lock()
_jobs: Dict[str, Dict[str, Any]] = {}


def extract_organic_results(serp: Optional[Dict[str, Any]], *, max_items: int = 10) -> List[Dict[str, Any]]:
    """Top N orgánicos de DataForSEO SERP advanced."""
    if not serp or not isinstance(serp, dict):
        return []
    items = serp.get("items")
    if not isinstance(items, list):
        return []
    out: List[Dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        t = it.get("type")
        if t and str(t).lower() not in ("organic", "organic_result"):
            if it.get("rank_group") is None or not (it.get("url") or it.get("domain")):
                continue
        raw_url = (it.get("url") or "").strip()
        domain = (it.get("domain") or "").strip().lower()
        if not domain and raw_url:
            try:
                domain = (urlparse(raw_url).netloc or "").lower()
                if domain.startswith("www."):
                    domain = domain[4:]
            except Exception:
                domain = ""
        rank = it.get("rank_group") or it.get("rank_absolute") or (len(out) + 1)
        try:
            rank = int(rank)
        except (TypeError, ValueError):
            rank = len(out) + 1
        title = (it.get("title") or it.get("extended_title") or "").strip()
        snippet = (
            it.get("description") or it.get("snippet") or it.get("extended_snippet") or ""
        ).strip()
        out.append(
            {
                "rank": rank,
                "url": raw_url,
                "domain": domain,
                "title": title,
                "snippet": snippet,
            }
        )
        if len(out) >= max_items:
            break
    return out


def canonical_brand_key(brand: str, domain: Optional[str] = None) -> str:
    dom = _normalize_competitor_domain_hostname(domain or "")
    if dom:
        return dom.lower()
    return (brand or "").strip().lower()


def normalize_brand_rows(raw_items: List[dict]) -> List[Dict[str, Any]]:
    seen: Set[str] = set()
    out: List[Dict[str, Any]] = []
    for item in raw_items or []:
        if not isinstance(item, dict):
            continue
        brand = str(item.get("brand") or "").strip()
        if not brand or len(brand) < 2:
            continue
        domain = _normalize_competitor_domain_hostname(item.get("domain") or "") or None
        key = canonical_brand_key(brand, domain)
        if not key or key in seen:
            continue
        seen.add(key)
        row: Dict[str, Any] = {
            "key": key,
            "brand": brand,
            "position": int(item.get("position") or 1),
        }
        if domain:
            row["domain"] = domain
        out.append(row)
    out.sort(key=lambda x: (x.get("position") or 99, x.get("brand") or ""))
    return out


def brand_keys_from_rows(rows: List[Dict[str, Any]]) -> Set[str]:
    return {str(r.get("key") or "").strip() for r in rows if r.get("key")}


def compute_overlap_pair(
    rows_a: List[Dict[str, Any]],
    rows_b: List[Dict[str, Any]],
) -> Dict[str, Any]:
    keys_a = brand_keys_from_rows(rows_a)
    keys_b = brand_keys_from_rows(rows_b)
    inter = keys_a & keys_b
    union = keys_a | keys_b
    by_key: Dict[str, Dict[str, Any]] = {}
    for r in rows_a + rows_b:
        k = r.get("key")
        if k and k not in by_key:
            by_key[k] = {"key": k, "brand": r.get("brand") or k}

    def _rows_for_keys(keys: Set[str]) -> List[Dict[str, Any]]:
        return [by_key[k] for k in sorted(keys) if k in by_key]

    jaccard = round(len(inter) / len(union), 4) if union else 0.0
    overlap_pct_a = round(len(inter) / len(keys_a), 4) if keys_a else 0.0
    overlap_pct_b = round(len(inter) / len(keys_b), 4) if keys_b else 0.0
    return {
        "intersection": _rows_for_keys(inter),
        "only_a": _rows_for_keys(keys_a - keys_b),
        "only_b": _rows_for_keys(keys_b - keys_a),
        "jaccard": jaccard,
        "overlap_pct_a": overlap_pct_a,
        "overlap_pct_b": overlap_pct_b,
        "count_a": len(keys_a),
        "count_b": len(keys_b),
        "count_intersection": len(inter),
    }


def compute_overlap_pairs_for_prompt(brands_by_source: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    pairs: Dict[str, Any] = {}
    for src_a, src_b in combinations(BRAND_OVERLAP_SOURCES, 2):
        key = f"{src_a}__{src_b}"
        pairs[key] = compute_overlap_pair(
            brands_by_source.get(src_a) or [],
            brands_by_source.get(src_b) or [],
        )
    return pairs


def compute_jaccard_matrix(
    brands_by_source: Dict[str, List[Dict[str, Any]]],
) -> Dict[str, Dict[str, float]]:
    matrix: Dict[str, Dict[str, float]] = {}
    for src_a in BRAND_OVERLAP_SOURCES:
        matrix[src_a] = {}
        for src_b in BRAND_OVERLAP_SOURCES:
            if src_a == src_b:
                matrix[src_a][src_b] = 1.0
            else:
                pair_key = f"{src_a}__{src_b}" if src_a < src_b else f"{src_b}__{src_a}"
                # compute on the fly
                pair = compute_overlap_pair(
                    brands_by_source.get(src_a) or [],
                    brands_by_source.get(src_b) or [],
                )
                matrix[src_a][src_b] = pair["jaccard"]
    return matrix


def extract_brands_from_serp_openai(prompt: str, organic_results: List[Dict[str, Any]]) -> List[dict]:
    from app.setup.ai_logic import _client

    if not organic_results:
        return []
    blocks = []
    for row in organic_results:
        blocks.append(
            f"[#{row.get('rank')}] {row.get('title') or ''} | {row.get('snippet') or ''} | {row.get('domain') or ''}"
        )
    serp_block = "\n".join(blocks)
    user_prompt = f"""Analizá estos resultados orgánicos de Google para la búsqueda "{prompt}".
Extraé SOLO marcas/empresas/productos recomendados o mencionados como opciones.
Si es un listicle ("Top 10 CRM"), extraé cada marca de la lista.
Usá position según el rank del resultado (#1-#10) donde aparece la marca; si una marca aparece en varios, usá el rank más alto (menor número).
Incluí domain si lo inferís del URL o del texto.

Respondé ÚNICAMENTE con JSON válido, sin markdown:
{{"brands": [{{"brand": "...", "position": 1, "domain": "..."}}]}}

Resultados orgánicos:

{serp_block}"""

    try:
        response = _client().chat.completions.create(
            model=OPENAI_ANALYTICS_MODEL,
            messages=[{"role": "user", "content": user_prompt}],
            **openai_chat_sampling_kwargs(0.2),
        )
        record_openai_chat_response(response)
        text = _strip_openai_json_fence(response.choices[0].message.content or "")
        data = json.loads(text)
        items = data.get("brands") if isinstance(data, dict) else []
        if not isinstance(items, list):
            return []
        return [
            {
                "brand": str(x.get("brand", "")).strip(),
                "position": int(x.get("position") or 1),
                **({"domain": str(x.get("domain", "")).strip()} if x.get("domain") else {}),
            }
            for x in items
            if isinstance(x, dict) and x.get("brand")
        ]
    except Exception as e:
        logger.warning("OpenAI extracción marcas SERP falló: %s", e)
        return []


def build_global_summary(prompt_results: List[Dict[str, Any]]) -> Dict[str, Any]:
    union_by_source: Dict[str, Set[str]] = {s: set() for s in BRAND_OVERLAP_SOURCES}
    brand_display: Dict[str, str] = {}
    jaccard_sums: Dict[str, float] = {}
    jaccard_counts: Dict[str, int] = {}

    for pr in prompt_results:
        bbs = pr.get("brands_by_source") or {}
        for src in BRAND_OVERLAP_SOURCES:
            for row in bbs.get(src) or []:
                k = row.get("key")
                if k:
                    union_by_source[src].add(k)
                    brand_display.setdefault(k, row.get("brand") or k)
        for pair_key, pair in (pr.get("overlap_pairs") or {}).items():
            jaccard_sums[pair_key] = jaccard_sums.get(pair_key, 0.0) + float(pair.get("jaccard") or 0)
            jaccard_counts[pair_key] = jaccard_counts.get(pair_key, 0) + 1

    avg_jaccard: Dict[str, float] = {}
    for pair_key, total in jaccard_sums.items():
        n = jaccard_counts.get(pair_key) or 1
        avg_jaccard[pair_key] = round(total / n, 4)

    aggregated_brands = {
        src: [{"key": k, "brand": brand_display.get(k, k)} for k in sorted(union_by_source[src])]
        for src in BRAND_OVERLAP_SOURCES
    }
    aggregated_matrix = compute_jaccard_matrix(
        {src: aggregated_brands[src] for src in BRAND_OVERLAP_SOURCES}
    )

    return {
        "brands_by_source": aggregated_brands,
        "jaccard_matrix": aggregated_matrix,
        "avg_jaccard_by_pair": avg_jaccard,
        "prompt_count": len(prompt_results),
    }


def _normalize_prompt_lines(raw: List[str]) -> List[str]:
    seen: Set[str] = set()
    out: List[str] = []
    for line in raw or []:
        t = clamp_analysis_prompt_text(line)
        if not t or t in seen:
            continue
        seen.add(t)
        out.append(t)
        if len(out) >= ADMIN_BRAND_OVERLAP_MAX_PROMPTS:
            break
    return out


def validate_brand_overlap_request(country_iso: str, prompts: List[str]) -> Tuple[str, List[str]]:
    cc = (country_iso or "").strip().upper()
    if len(cc) != 2 or not cc.isalpha():
        raise ValueError("country_iso debe ser un código ISO de 2 letras (ej. AR, MX).")
    seen: Set[str] = set()
    raw_count = 0
    for line in prompts or []:
        t = clamp_analysis_prompt_text(line)
        if not t or t in seen:
            continue
        seen.add(t)
        raw_count += 1
    if raw_count == 0:
        raise ValueError("Ingresá al menos un prompt (una línea por prompt).")
    if raw_count > ADMIN_BRAND_OVERLAP_MAX_PROMPTS:
        raise ValueError(f"Máximo {ADMIN_BRAND_OVERLAP_MAX_PROMPTS} prompts por corrida.")
    lines = _normalize_prompt_lines(prompts)
    for i, t in enumerate(lines, start=1):
        err = prompt_text_validation_error(t, line_index_1based=i)
        if err:
            raise ValueError(err)
    return cc, lines


def _jobs_dir() -> Path:
    raw = (os.getenv("ADMIN_BULK_JOBS_DIR") or "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    return Path(__file__).resolve().parents[2] / "data" / "admin_brand_overlap_jobs"


def _parse_iso_dt(value: Any):
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    try:
        s = str(value).replace("Z", "+00:00")
        return datetime.fromisoformat(s)
    except (TypeError, ValueError):
        return None


def _public_job_view(job: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in job.items() if not k.startswith("_")}


def _job_is_live_in_process(job_id: str) -> bool:
    jid = (job_id or "").strip()
    if not jid:
        return False
    with _jobs_lock:
        job = _jobs.get(jid)
        return bool(job and job.get("status") in ("queued", "running"))


def _update_job_fields(job_id: str, **fields: Any) -> None:
    jid = (job_id or "").strip()
    if not jid:
        return
    with _jobs_lock:
        job = _jobs.get(jid)
        if not job:
            return
        job.update(fields)
        job["_ts"] = time.time()
        snapshot = dict(job)
    _persist_job(snapshot)


def _touch_job_progress(
    job_id: str,
    *,
    phase: str,
    done: Optional[int] = None,
    total: Optional[int] = None,
) -> None:
    progress: Dict[str, Any] = {"phase": phase}
    if done is not None:
        progress["done"] = int(done)
    if total is not None:
        progress["total"] = int(total)
    _update_job_fields(
        job_id,
        heartbeat_at=datetime.now(timezone.utc).isoformat(),
        progress=progress,
    )


@contextmanager
def _job_heartbeat(job_id: str, phase: str):
    _touch_job_progress(job_id, phase=phase)
    stop = threading.Event()

    def _beat() -> None:
        while not stop.wait(_HEARTBEAT_INTERVAL_SEC):
            _touch_job_progress(job_id, phase=phase)

    beat_thread = threading.Thread(
        target=_beat,
        daemon=True,
        name=f"admin-brand-overlap-hb-{job_id[:8]}",
    )
    beat_thread.start()
    try:
        yield
    finally:
        stop.set()
        beat_thread.join(timeout=1.0)


def _resolve_stale_job(job: Dict[str, Any]) -> Dict[str, Any]:
    """Marca failed solo si el heartbeat en DB lleva demasiado tiempo sin actualizarse."""
    if job.get("status") not in ("queued", "running"):
        return job
    jid = str(job.get("job_id") or "").strip()
    heartbeat = _parse_iso_dt(job.get("heartbeat_at") or job.get("started_at") or job.get("created_at"))
    if heartbeat is None:
        return job
    if heartbeat.tzinfo is None:
        heartbeat = heartbeat.replace(tzinfo=timezone.utc)
    age = (datetime.now(timezone.utc) - heartbeat).total_seconds()
    if age <= _HEARTBEAT_STALE_SEC:
        return job

    stale_job = dict(job)
    stale_job["status"] = "failed"
    stale_job["error"] = _ORPHAN_JOB_ERROR
    stale_job["finished_at"] = datetime.now(timezone.utc).isoformat()
    _persist_job(stale_job)
    with _jobs_lock:
        _jobs.pop(jid, None)
    return stale_job


def fail_orphaned_brand_overlap_jobs_on_startup() -> int:
    """Al arrancar un worker, ningún job in-process sobrevive: fallar todos los running/queued."""
    from app.database import SessionLocal
    from app.dashboard.models import AdminBulkPromptJob

    failed = 0
    db = SessionLocal()
    try:
        rows = (
            db.query(AdminBulkPromptJob)
            .filter(AdminBulkPromptJob.status.in_(("queued", "running")))
            .all()
        )
        for row in rows:
            if not isinstance(row.data, dict) or row.data.get("job_type") != JOB_TYPE:
                continue
            jid = str(row.data.get("job_id") or row.job_id or "").strip()
            if jid and _job_is_live_in_process(jid):
                continue
            stale_job = {**row.data, "job_id": jid or row.job_id}
            stale_job["status"] = "failed"
            stale_job["error"] = _ORPHAN_JOB_ERROR
            stale_job["finished_at"] = datetime.now(timezone.utc).isoformat()
            _persist_job(stale_job)
            failed += 1
    except Exception:
        logger.warning("No se pudieron limpiar brand overlap jobs huérfanos al arranque", exc_info=True)
    finally:
        db.close()
    if failed:
        logger.warning("Brand overlap: %s job(s) huérfano(s) marcados como failed al arranque", failed)
    return failed


def _job_list_row(data: Dict[str, Any]) -> Dict[str, Any]:
    prompts = data.get("prompts") or []
    preview = str(prompts[0])[:120] if isinstance(prompts, list) and prompts else ""
    return {
        "job_id": data.get("job_id"),
        "job_type": JOB_TYPE,
        "status": data.get("status"),
        "country_iso": data.get("country_iso"),
        "prompt_count": data.get("prompt_count"),
        "task_count": data.get("task_count"),
        "created_at": data.get("created_at"),
        "finished_at": data.get("finished_at"),
        "error": data.get("error"),
        "preview_prompt": preview,
    }


def _save_job_db(job: Dict[str, Any]) -> None:
    from app.database import SessionLocal
    from app.dashboard.models import AdminBulkPromptJob

    jid = (job.get("job_id") or "").strip()
    if not jid:
        return
    payload = _public_job_view(job)
    db = SessionLocal()
    try:
        row = db.get(AdminBulkPromptJob, jid)
        if row is None:
            row = AdminBulkPromptJob(job_id=jid, data=payload)
            db.add(row)
        else:
            row.data = payload
        row.status = str(payload.get("status") or "queued")
        row.country_iso = str(payload.get("country_iso") or "US")[:2]
        row.prompt_count = payload.get("prompt_count")
        row.created_at = _parse_iso_dt(payload.get("created_at"))
        row.finished_at = _parse_iso_dt(payload.get("finished_at"))
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _load_job_db(job_id: str) -> Optional[Dict[str, Any]]:
    from app.database import SessionLocal
    from app.dashboard.models import AdminBulkPromptJob

    jid = (job_id or "").strip()
    if not jid:
        return None
    db = SessionLocal()
    try:
        row = db.get(AdminBulkPromptJob, jid)
        if not row or not isinstance(row.data, dict):
            return None
        if row.data.get("job_type") != JOB_TYPE:
            return None
        return dict(row.data)
    finally:
        db.close()


def _persist_job(job: Dict[str, Any]) -> None:
    jid = (job.get("job_id") or "").strip()
    if not jid:
        return
    try:
        _save_job_db(job)
    except Exception:
        logger.warning("No se pudo persistir brand overlap job %s en DB", jid[:8], exc_info=True)
    if job.get("status") not in ("completed", "failed"):
        return
    try:
        root = _jobs_dir()
        root.mkdir(parents=True, exist_ok=True)
        payload = _public_job_view(job)
        (root / f"{jid}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=0),
            encoding="utf-8",
        )
    except Exception:
        logger.warning("No se pudo persistir brand overlap job %s en disco", jid[:8], exc_info=True)


def _load_persisted_job(job_id: str) -> Optional[Dict[str, Any]]:
    jid = (job_id or "").strip()
    path = _jobs_dir() / f"{jid}.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("job_type") == JOB_TYPE:
            return data
    except Exception:
        logger.warning("No se pudo leer brand overlap job %s", jid[:8], exc_info=True)
    return None


def list_brand_overlap_jobs(*, limit: int = 40) -> List[Dict[str, Any]]:
    cap = max(1, min(limit, 100))
    merged: Dict[str, Dict[str, Any]] = {}

    root = _jobs_dir()
    if root.is_dir():
        files = sorted(root.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for path in files[:cap]:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(data, dict) and data.get("job_type") == JOB_TYPE:
                jid = data.get("job_id") or path.stem
                merged[jid] = _job_list_row({**data, "job_id": jid})

    try:
        from app.database import SessionLocal
        from app.dashboard.models import AdminBulkPromptJob

        db = SessionLocal()
        try:
            rows = (
                db.query(AdminBulkPromptJob)
                .order_by(
                    AdminBulkPromptJob.finished_at.desc().nullslast(),
                    AdminBulkPromptJob.created_at.desc().nullslast(),
                )
                .limit(cap * 2)
                .all()
            )
            for row in rows:
                if not isinstance(row.data, dict) or row.data.get("job_type") != JOB_TYPE:
                    continue
                jid = row.data.get("job_id") or row.job_id
                merged[jid] = _job_list_row({**row.data, "job_id": jid})
        finally:
            db.close()
    except Exception:
        logger.warning("No se pudo listar brand overlap jobs desde DB", exc_info=True)

    with _jobs_lock:
        for job in _jobs.values():
            payload = _public_job_view(job)
            if payload.get("job_type") == JOB_TYPE:
                jid = payload.get("job_id")
                if jid:
                    merged[jid] = _job_list_row(payload)

    def _sort_key(row: Dict[str, Any]) -> float:
        for field in ("finished_at", "created_at"):
            dt = _parse_iso_dt(row.get(field))
            if dt:
                return dt.timestamp()
        return 0.0

    rows = sorted(merged.values(), key=_sort_key, reverse=True)[:cap]
    out: List[Dict[str, Any]] = []
    for row in rows:
        if row.get("status") in ("queued", "running"):
            full = get_brand_overlap_job(str(row.get("job_id") or ""))
            if full:
                row = _job_list_row(full)
        out.append(row)
    return out


def get_brand_overlap_job(job_id: str) -> Optional[Dict[str, Any]]:
    jid = (job_id or "").strip()
    with _jobs_lock:
        job = _jobs.get(jid)
        if job and job.get("job_type") == JOB_TYPE:
            return _resolve_stale_job(_public_job_view(job))
    data = _load_job_db(jid)
    if data:
        return _resolve_stale_job(data)
    persisted = _load_persisted_job(jid)
    if persisted:
        return _resolve_stale_job(persisted)
    return None


def _cloro_result_to_raw_entry(result: Dict[str, Any]) -> Dict[str, Any]:
    sources = result.get("sources")
    if not isinstance(sources, list):
        sources = []
    return {
        "text": result.get("text") or "",
        "success": bool(result.get("success")),
        "error": result.get("error"),
        "sources": sources,
        "source_count": len(sources),
        "cloro_task_id": result.get("cloro_task_id"),
        "cloro_request_id": result.get("cloro_request_id"),
    }


def _process_one_prompt(
    prompt: str,
    *,
    country_iso: str,
    cloro_by_provider: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    raw_llm: Dict[str, Any] = {}
    llm_texts: List[str] = []
    provider_order = list(LLM_SOURCES)
    for prov in provider_order:
        entry = _cloro_result_to_raw_entry(cloro_by_provider.get(prov) or {})
        raw_llm[prov] = entry
        llm_texts.append(entry.get("text") or "")

    llm_extractions = extract_recommended_brands_openai(llm_texts, exclude_brands=[])

    brands_by_source: Dict[str, List[Dict[str, Any]]] = {}
    for i, prov in enumerate(provider_order):
        brands_by_source[prov] = normalize_brand_rows(llm_extractions[i] if i < len(llm_extractions) else [])

    overlap_pairs = compute_overlap_pairs_for_prompt(brands_by_source)

    return {
        "prompt": prompt,
        "raw": {
            "llm_responses": raw_llm,
        },
        "brands_by_source": brands_by_source,
        "overlap_pairs": overlap_pairs,
    }


def _execute_brand_overlap_job(country_iso: str, prompts: List[str], *, job_id: str) -> Dict[str, Any]:
    if not (os.getenv("CLORO_API_KEY") or "").strip():
        raise RuntimeError("CLORO_API_KEY no configurada.")

    tasks: List[Tuple[str, str, str, int]] = []
    prompt_ids: List[str] = []
    for idx, text in enumerate(prompts):
        pid = f"p{idx + 1}"
        prompt_ids.append(pid)
        for prov in LLM_SOURCES:
            tasks.append((pid, text, prov, ADMIN_BRAND_OVERLAP_RUNS_PER_LLM))

    scan_id = f"admin-brand-overlap:{job_id}"
    try:
        deadline_sec = float(os.getenv("ADMIN_BULK_CLORO_DEADLINE_SEC", "7200"))
    except (TypeError, ValueError):
        deadline_sec = 7200.0
    deadline = time.monotonic() + max(300.0, deadline_sec)

    t0 = time.monotonic()
    with _job_heartbeat(job_id, "cloro"):
        _touch_job_progress(job_id, phase="cloro", done=0, total=len(tasks))
        cloro_results = run_queries_concurrent(
            country_iso,
            tasks,
            scan_id=scan_id,
            scan_source="admin_brand_overlap_test",
            deadline_monotonic=deadline,
            db=None,
            payload_builder=build_admin_testing_async_payload,
            track_activity=False,
        )

    # Group Cloro results by prompt text and provider
    cloro_by_prompt: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for _prompt_id, prompt_text, provider, _run_index, res in cloro_results:
        pt = (prompt_text or "").strip()
        prov = (provider or "").strip().lower()
        if not pt or prov not in LLM_SOURCES:
            continue
        cloro_by_prompt.setdefault(pt, {})[prov] = res

    prompt_results: List[Dict[str, Any]] = []
    cloro_ok = sum(1 for _pid, _pt, _pr, _ri, res in cloro_results if res.get("success"))
    cloro_fail = len(cloro_results) - cloro_ok

    _touch_job_progress(job_id, phase="extracting_brands", done=0, total=len(prompts))
    openai_workers = min(8, max(1, len(prompts)))
    with _job_heartbeat(job_id, "extracting_brands"):
        with ThreadPoolExecutor(max_workers=openai_workers) as pool:
            futures = {
                pool.submit(
                    _process_one_prompt,
                    prompt,
                    country_iso=country_iso,
                    cloro_by_provider=cloro_by_prompt.get(prompt) or {},
                ): prompt
                for prompt in prompts
            }
            completed = 0
            for fut in as_completed(futures):
                prompt_results.append(fut.result())
                completed += 1
                if completed == len(prompts) or completed % 5 == 0:
                    _touch_job_progress(
                        job_id,
                        phase="extracting_brands",
                        done=completed,
                        total=len(prompts),
                    )

    prompt_results.sort(key=lambda x: prompts.index(x["prompt"]) if x["prompt"] in prompts else 999)
    _touch_job_progress(job_id, phase="summarizing", done=len(prompts), total=len(prompts))
    global_summary = build_global_summary(prompt_results)
    elapsed_sec = round(time.monotonic() - t0, 1)

    return {
        "job_type": JOB_TYPE,
        "prompt_results": prompt_results,
        "global": global_summary,
        "stats": {
            "elapsed_sec": elapsed_sec,
            "cloro_tasks_total": len(cloro_results),
            "cloro_tasks_success": cloro_ok,
            "cloro_tasks_failed": cloro_fail,
            "prompt_count": len(prompts),
        },
    }


def start_brand_overlap_job(country_iso: str, prompts: List[str]) -> Dict[str, Any]:
    cc, lines = validate_brand_overlap_request(country_iso, prompts)
    job_id = str(uuid.uuid4())
    task_count = len(lines) * len(LLM_SOURCES) * ADMIN_BRAND_OVERLAP_RUNS_PER_LLM
    job: Dict[str, Any] = {
        "job_id": job_id,
        "job_type": JOB_TYPE,
        "status": "queued",
        "country_iso": cc,
        "prompt_count": len(lines),
        "prompts": lines,
        "task_count": task_count,
        "providers": list(LLM_SOURCES),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "started_at": None,
        "finished_at": None,
        "error": None,
        "summary": None,
        "heartbeat_at": datetime.now(timezone.utc).isoformat(),
        "progress": {"phase": "queued"},
        "_ts": time.time(),
    }
    with _jobs_lock:
        stale = [jid for jid, j in _jobs.items() if time.time() - float(j.get("_ts", time.time())) > _JOB_TTL_SEC]
        for jid in stale:
            _jobs.pop(jid, None)
        _jobs[job_id] = job
    _persist_job(job)

    def _run() -> None:
        with _jobs_lock:
            j = _jobs.get(job_id)
            if not j:
                return
            j["status"] = "running"
            j["started_at"] = datetime.now(timezone.utc).isoformat()
            j["heartbeat_at"] = j["started_at"]
            j["progress"] = {"phase": "starting"}
            _persist_job(j)
        try:
            summary = _execute_brand_overlap_job(cc, lines, job_id=job_id)
            with _jobs_lock:
                j = _jobs.get(job_id)
                if j:
                    j["status"] = "completed"
                    j["summary"] = summary
                    j["finished_at"] = datetime.now(timezone.utc).isoformat()
                    _persist_job(j)
        except CloroPoolTimeout as e:
            with _jobs_lock:
                j = _jobs.get(job_id)
                if j:
                    j["status"] = "failed"
                    j["error"] = str(e)
                    j["finished_at"] = datetime.now(timezone.utc).isoformat()
                    _persist_job(j)
        except Exception as e:
            logger.exception("Brand overlap job %s failed", job_id)
            with _jobs_lock:
                j = _jobs.get(job_id)
                if j:
                    j["status"] = "failed"
                    j["error"] = str(e)
                    j["finished_at"] = datetime.now(timezone.utc).isoformat()
                    _persist_job(j)

    threading.Thread(
        target=_run,
        daemon=True,
        name=f"admin-brand-overlap-{job_id[:8]}",
    ).start()
    return _public_job_view(job)
