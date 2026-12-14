"""
Admin bulk prompt lab: Cloro async only, minimal payloads (sin shopping / extras),
agrega fuentes por LLM según relevancia (posición) y frecuencia.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from app.dashboard.cloro_api import CloroPoolTimeout, run_queries_concurrent
from app.dashboard.geo_recommendations import geo_source_url_dedup_key
from app.dashboard.llm_scan_config import CLORO_PROVIDERS_BASE
from app.dashboard.source_insights import heuristic_url_category, is_youtube_source
from app.prompt_limits import (
    ANALYSIS_PROMPT_MAX_LEN,
    ANALYSIS_PROMPT_MIN_LEN,
    clamp_analysis_prompt_text,
    prompt_text_validation_error,
)

logger = logging.getLogger(__name__)

ADMIN_BULK_PROVIDERS: Tuple[str, ...] = (*CLORO_PROVIDERS_BASE, "perplexity")
ADMIN_BULK_RUNS_PER_LLM = 1
ADMIN_BULK_MAX_PROMPTS = 250
ADMIN_BULK_TOP_SOURCES = 10
_JOB_TTL_SEC = 3600
JOB_TYPE = "bulk_prompt_sources"
_HEARTBEAT_INTERVAL_SEC = 30.0
_HEARTBEAT_STALE_SEC = float(os.getenv("ADMIN_BULK_JOB_HEARTBEAT_STALE_SEC", "300"))
_ORPHAN_JOB_ERROR = (
    "El análisis se interrumpió (reinicio o reciclado del servidor). "
    "Volvé a ejecutarlo; con muchos prompts probá en tandas más chicas."
)

_PROVIDER_LABELS_ES = {
    "chatgpt": "ChatGPT",
    "aioverview": "Google AI Overview",
    "gemini": "Gemini",
    "perplexity": "Perplexity",
    "aimode": "Google AI Mode",
    "bingaimode": "Bing AI Mode",
    "copilot": "Copilot",
    "claude": "Claude",
}

_CATEGORY_LABELS_ES = {
    "ugc": "UGC (redes y foros)",
    "corporate": "sitios corporativos",
    "editorial": "medios, listados y reseñas",
    "reference": "referencia (enciclopedias)",
    "own_brand": "marca propia",
    "other": "otros sitios",
}

_CATEGORY_ORDER = ("own_brand", "corporate", "editorial", "ugc", "reference", "other")

_ADMIN_BULK_JOBS_MAX_STORED = 80

_jobs_lock = threading.Lock()
_jobs: Dict[str, Dict[str, Any]] = {}


def build_admin_testing_async_payload(provider: str, prompt: str, country: str) -> Dict[str, Any]:
    """Payload admin: país + texto; ChatGPT pide markdown para no aplanar tablas."""
    p = (provider or "").strip().lower()
    cc = (country or "US").upper()
    if p == "aioverview":
        return {
            "query": prompt,
            "country": cc,
            "include": {"aioverview": {"markdown": True}},
        }
    if p == "perplexity":
        return {
            "prompt": prompt,
            "country": cc,
            "include": {"markdown": True, "sources": True},
        }
    if p == "chatgpt":
        # Sin markdown, Cloro a veces aplana tablas pegando celdas ("Dageno AIPeec AI").
        return {
            "prompt": prompt,
            "country": cc,
            "include": {"markdown": True},
        }
    return {"prompt": prompt, "country": cc}


def _domain_from_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    if not raw.lower().startswith(("http://", "https://")):
        raw = "https://" + raw.lstrip("/")
    try:
        host = (urlparse(raw).netloc or "").lower()
        if host.startswith("www."):
            host = host[4:]
        return host
    except Exception:
        return ""


def _position_relevance(position: Optional[Any]) -> float:
    try:
        pos = int(position) if position is not None else 0
    except (TypeError, ValueError):
        pos = 0
    if pos < 1:
        return 35.0
    return max(5.0, 105.0 - (pos - 1) * 10.0)


def _iter_normalized_sources(sources: Any) -> List[Dict[str, Any]]:
    if isinstance(sources, dict):
        sources = list(sources.values())
    if not isinstance(sources, list):
        return []
    out: List[Dict[str, Any]] = []
    for idx, raw in enumerate(sources):
        if isinstance(raw, str):
            url = raw.strip()
            if url:
                out.append({"url": url, "label": "", "position": idx + 1})
            continue
        if not isinstance(raw, dict):
            continue
        url = (raw.get("url") or raw.get("link") or "").strip()
        if not url:
            continue
        pos = raw.get("position")
        if pos is None:
            pos = idx + 1
        out.append(
            {
                "url": url,
                "label": (raw.get("label") or raw.get("title") or "").strip(),
                "position": pos,
            }
        )
    return out


def _dominant_category(counts: Counter) -> str:
    if not counts:
        return "other"
    return counts.most_common(1)[0][0]


def _rollup_url_buckets_to_domains(
    url_buckets: Dict[str, Dict[str, Any]],
    *,
    min_avg_relevance: float = 15.0,
) -> Dict[str, Dict[str, Any]]:
    """Agrupa URLs bajo dominio; suma citas y relevancia."""
    by_domain: Dict[str, Dict[str, Any]] = {}
    for _url_key, b in url_buckets.items():
        domain = (b.get("domain") or "").strip().lower()
        if not domain:
            continue
        dom = by_domain.get(domain)
        if not dom:
            dom = {
                "domain": domain,
                "citation_count": 0,
                "prompt_ids": set(),
                "sum_relevance": 0.0,
                "category_counts": Counter(),
                "urls": Counter(),
            }
            by_domain[domain] = dom
        dom["citation_count"] += int(b["citation_count"])
        dom["sum_relevance"] += float(b["sum_relevance"])
        dom["prompt_ids"] |= set(b["prompt_ids"])
        cat = str(b.get("url_category") or "other")
        dom["category_counts"][cat] += int(b["citation_count"])
        dom["urls"][b["url"]] += int(b["citation_count"])

    out: Dict[str, Dict[str, Any]] = {}
    for domain, dom in by_domain.items():
        count = int(dom["citation_count"])
        if count < 1:
            continue
        avg_rel = float(dom["sum_relevance"]) / count
        if avg_rel < min_avg_relevance:
            continue
        urls = [{"url": u, "count": int(n)} for u, n in dom["urls"].most_common()]
        rep_url = urls[0]["url"] if urls else ""
        out[domain] = {
            "domain": domain,
            "citation_count": count,
            "url_count": len(dom["urls"]),
            "prompt_count": len(dom["prompt_ids"]),
            "avg_relevance": round(avg_rel, 1),
            "score": round(avg_rel * count, 1),
            "url_category": _dominant_category(dom["category_counts"]),
            "representative_url": rep_url,
            "urls": urls,
            "sample_urls": urls[:5],
        }
    return out


def build_bulk_insights(
    by_provider: Dict[str, List[Dict[str, Any]]],
    category_by_provider: Dict[str, Dict[str, int]],
    *,
    country_iso: str,
    prompt_count: int,
) -> Dict[str, Any]:
    """Conclusiones cualitativas sin LLM extra (heurísticas sobre agregados)."""
    by_prov_insights: Dict[str, List[str]] = {}
    global_lines: List[str] = []

    cc = (country_iso or "").upper()
    global_lines.append(
        f"Análisis de {prompt_count} prompts con país {cc}: las citas reflejan qué sitios usa cada modelo en ese mercado."
    )

    dominant_by_llm: List[Tuple[str, str, float]] = []

    for prov in ADMIN_BULK_PROVIDERS:
        plabel = _PROVIDER_LABELS_ES.get(prov, prov)
        lines: List[str] = []
        top = by_provider.get(prov) or []
        cats = category_by_provider.get(prov) or {}
        total_cat = sum(int(v) for v in cats.values())
        if total_cat <= 0:
            by_prov_insights[prov] = [f"{plabel} no devolvió fuentes citables en esta corrida."]
            continue

        dominant_cat = max(cats, key=lambda k: cats[k])
        dom_pct = (cats[dominant_cat] / total_cat) * 100.0
        dominant_by_llm.append((prov, dominant_cat, dom_pct))
        cat_label = _CATEGORY_LABELS_ES.get(dominant_cat, dominant_cat)
        lines.append(
            f"En {plabel}, el {dom_pct:.0f}% de las citas son {cat_label}: este modelo se apoya sobre todo en ese tipo de fuente."
        )

        if top:
            lead = top[0]
            lines.append(
                f"El dominio más citado es «{lead['domain']}» ({lead['citation_count']} menciones en "
                f"{lead.get('url_count', 1)} URL distintas, presente en {lead['prompt_count']} prompts)."
            )
            if len(top) >= 3:
                top3_cites = sum(r["citation_count"] for r in top[:3])
                share_top3 = (top3_cites / total_cat) * 100.0
                lines.append(
                    f"Los 3 dominios principales concentran el {share_top3:.0f}% de todas las citas: "
                    "pocos actores explican gran parte del panorama."
                )

        ugc_pct = (cats.get("ugc", 0) / total_cat) * 100.0
        ref_pct = (cats.get("reference", 0) / total_cat) * 100.0
        edit_pct = (cats.get("editorial", 0) / total_cat) * 100.0
        corp_pct = (cats.get("corporate", 0) / total_cat) * 100.0
        if ugc_pct >= 30:
            lines.append(
                "UGC pesa fuerte (Reddit, redes, foros): para ganar visibilidad conviene participar en "
                "conversaciones y contenido generado por la comunidad."
            )
        if ref_pct >= 25:
            lines.append(
                "Predominan fuentes de referencia (enciclopedias y similares): reforzá autoridad con "
                "contenido factual y bien estructurado."
            )
        if edit_pct >= 25:
            lines.append(
                "Predominan medios, listados y reseñas (G2, prensa tech, comparadores): conviene presencia en "
                "artículos, rankings y cobertura editorial del rubro."
            )
        if corp_pct >= 25:
            lines.append(
                "Muchas citas vienen de webs corporativas del sector: la competencia informativa en sitios "
                "de marca y agencias es relevante en esta categoría."
            )

        by_prov_insights[prov] = lines

    if len(dominant_by_llm) >= 2:
        by_cat: Dict[str, List[str]] = defaultdict(list)
        for prov, cat, pct in dominant_by_llm:
            by_cat[cat].append(f"{_PROVIDER_LABELS_ES.get(prov, prov)} ({pct:.0f}% {cat})")
        if len(by_cat) == 1:
            only_cat = next(iter(by_cat))
            global_lines.append(
                f"Los cuatro modelos coinciden en priorizar {_CATEGORY_LABELS_ES.get(only_cat, only_cat)}."
            )
        else:
            parts = []
            for cat, provs in by_cat.items():
                parts.append(f"{_CATEGORY_LABELS_ES.get(cat, cat)}: {', '.join(provs)}")
            global_lines.append(
                "Cada LLM prioriza tipos de fuente distintos — " + "; ".join(parts) + "."
            )

    all_domains: Counter = Counter()
    for prov in ADMIN_BULK_PROVIDERS:
        for row in by_provider.get(prov) or []:
            all_domains[row["domain"]] += int(row["citation_count"])
    if all_domains:
        cross = [d for d, _ in all_domains.most_common(5)]
        global_lines.append(
            f"Dominios que más se repiten entre modelos en el top: {', '.join(cross[:3])}."
        )

    return {"global": global_lines, "by_provider": by_prov_insights}


def aggregate_top_sources_by_provider(
    cloro_results: List[Tuple[str, str, str, int, dict]],
    *,
    top_n: int = ADMIN_BULK_TOP_SOURCES,
) -> Tuple[Dict[str, List[Dict[str, Any]]], Dict[str, Dict[str, int]], Dict[str, Any]]:
    """
    Por proveedor: agrega por dominio (sin repetir dominio en top N), suma todas las URLs del dominio.
    Incluye breakdown por tipo de fuente para gráfico de torta.
    """
    by_provider_urls: Dict[str, Dict[str, Dict[str, Any]]] = defaultdict(dict)
    category_by_provider: Dict[str, Counter] = defaultdict(Counter)
    tasks_total = len(cloro_results)
    tasks_success = 0
    tasks_failed = 0

    for prompt_id, _ptext, provider, _run_index, res in cloro_results:
        if res.get("success"):
            tasks_success += 1
        else:
            tasks_failed += 1
            continue
        prov = (provider or "").strip().lower()
        for entry in _iter_normalized_sources(res.get("sources") or []):
            url = entry["url"]
            key = geo_source_url_dedup_key(url)
            if not key:
                continue
            rel = _position_relevance(entry.get("position"))
            label = entry.get("label") or ""
            if is_youtube_source(url=url, label=label):
                cat = "ugc"
            else:
                cat = heuristic_url_category(url, competitor_domains=[], brand_domain="")
            category_by_provider[prov][cat] += 1

            bucket = by_provider_urls[prov].get(key)
            if not bucket:
                bucket = {
                    "url": url,
                    "domain": _domain_from_url(url),
                    "label": entry.get("label") or "",
                    "citation_count": 0,
                    "prompt_ids": set(),
                    "sum_relevance": 0.0,
                    "url_category": cat,
                }
                by_provider_urls[prov][key] = bucket
            bucket["citation_count"] += 1
            bucket["sum_relevance"] += rel
            bucket["prompt_ids"].add(prompt_id)
            if not bucket.get("label") and entry.get("label"):
                bucket["label"] = entry["label"]

    by_provider_out: Dict[str, List[Dict[str, Any]]] = {}
    unique_domains_total = 0
    category_out: Dict[str, Dict[str, int]] = {}

    for prov in ADMIN_BULK_PROVIDERS:
        domain_map = _rollup_url_buckets_to_domains(by_provider_urls.get(prov, {}))
        unique_domains_total += len(domain_map)
        rows = sorted(
            domain_map.values(),
            key=lambda r: (-r["score"], -r["citation_count"], r["domain"]),
        )
        ranked = []
        for i, row in enumerate(rows[:top_n], start=1):
            ranked.append({**row, "rank": i})
        by_provider_out[prov] = ranked
        category_out[prov] = {k: int(v) for k, v in category_by_provider.get(prov, Counter()).items()}

    stats = {
        "tasks_total": tasks_total,
        "tasks_success": tasks_success,
        "tasks_failed": tasks_failed,
        "unique_domains_total": unique_domains_total,
        "providers": list(ADMIN_BULK_PROVIDERS),
    }
    return by_provider_out, category_out, stats


def _normalize_prompt_lines(raw: List[str]) -> List[str]:
    seen: Set[str] = set()
    out: List[str] = []
    for line in raw or []:
        t = clamp_analysis_prompt_text(line)
        if not t or t in seen:
            continue
        seen.add(t)
        out.append(t)
        if len(out) >= ADMIN_BULK_MAX_PROMPTS:
            break
    return out


def validate_bulk_prompt_request(country_iso: str, prompts: List[str]) -> Tuple[str, List[str]]:
    cc = (country_iso or "").strip().upper()
    if len(cc) != 2 or not cc.isalpha():
        raise ValueError("country_iso debe ser un código ISO de 2 letras (ej. AR, MX).")
    lines = _normalize_prompt_lines(prompts)
    if not lines:
        raise ValueError("Ingresá al menos un prompt (una línea por prompt).")
    for i, t in enumerate(lines, start=1):
        err = prompt_text_validation_error(t, line_index_1based=i)
        if err:
            raise ValueError(err)
    return cc, lines


def _purge_old_jobs() -> None:
    now = time.time()
    stale = [jid for jid, j in _jobs.items() if now - float(j.get("_ts", now)) > _JOB_TTL_SEC]
    for jid in stale:
        _jobs.pop(jid, None)


def _is_bulk_job(data: Dict[str, Any]) -> bool:
    jt = (data or {}).get("job_type")
    return jt not in ("brand_overlap",)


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
        name=f"admin-bulk-prompts-hb-{job_id[:8]}",
    )
    beat_thread.start()
    try:
        yield
    finally:
        stop.set()
        beat_thread.join(timeout=1.0)


def _resolve_stale_job(job: Dict[str, Any]) -> Dict[str, Any]:
    if not _is_bulk_job(job):
        return job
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


def fail_orphaned_bulk_prompt_jobs_on_startup() -> int:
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
            if not isinstance(row.data, dict) or not _is_bulk_job(row.data):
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
        logger.warning("No se pudieron limpiar bulk prompt jobs huérfanos al arranque", exc_info=True)
    finally:
        db.close()
    if failed:
        logger.warning("Bulk prompts: %s job(s) huérfano(s) marcados como failed al arranque", failed)
    return failed


def _bulk_jobs_dir() -> Path:
    raw = (os.getenv("ADMIN_BULK_JOBS_DIR") or "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    return Path(__file__).resolve().parents[2] / "data" / "admin_bulk_prompt_jobs"


def _job_list_row_from_payload(data: Dict[str, Any]) -> Dict[str, Any]:
    prompts = data.get("prompts") or []
    preview = ""
    if isinstance(prompts, list) and prompts:
        preview = str(prompts[0])[:120]
    return {
        "job_id": data.get("job_id"),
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
        _trim_db_jobs(db)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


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


def _trim_db_jobs(db) -> None:
    from app.dashboard.models import AdminBulkPromptJob

    rows = (
        db.query(AdminBulkPromptJob.job_id)
        .order_by(
            AdminBulkPromptJob.finished_at.desc().nullslast(),
            AdminBulkPromptJob.created_at.desc().nullslast(),
        )
        .offset(_ADMIN_BULK_JOBS_MAX_STORED)
        .all()
    )
    stale_ids = [r[0] for r in rows]
    if stale_ids:
        db.query(AdminBulkPromptJob).filter(AdminBulkPromptJob.job_id.in_(stale_ids)).delete(
            synchronize_session=False
        )
        db.commit()


def _load_job_db(job_id: str) -> Optional[Dict[str, Any]]:
    from app.database import SessionLocal
    from app.dashboard.models import AdminBulkPromptJob

    jid = (job_id or "").strip()
    if not jid:
        return None
    db = SessionLocal()
    try:
        row = db.get(AdminBulkPromptJob, jid)
        if not row or not isinstance(row.data, dict) or not _is_bulk_job(row.data):
            return None
        return dict(row.data)
    finally:
        db.close()


def _list_jobs_db(*, limit: int) -> List[Dict[str, Any]]:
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
            .limit(max(1, min(limit, 100)))
            .all()
        )
        out: List[Dict[str, Any]] = []
        for row in rows:
            if isinstance(row.data, dict) and _is_bulk_job(row.data):
                out.append(_job_list_row_from_payload(row.data))
        return out
    finally:
        db.close()


def _persist_job(job: Dict[str, Any]) -> None:
    """Guarda job en Postgres (y en disco si terminó) para reabrirlo después."""
    jid = (job.get("job_id") or "").strip()
    if not jid:
        return
    try:
        _save_job_db(job)
    except Exception:
        logger.warning("No se pudo persistir admin bulk job %s en DB", jid[:8], exc_info=True)
    if job.get("status") not in ("completed", "failed"):
        return
    try:
        root = _bulk_jobs_dir()
        root.mkdir(parents=True, exist_ok=True)
        payload = _public_job_view(job)
        (root / f"{jid}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=0),
            encoding="utf-8",
        )
        _trim_persisted_jobs(root)
    except Exception:
        logger.warning("No se pudo persistir admin bulk job %s en disco", jid[:8], exc_info=True)


def _trim_persisted_jobs(root: Path) -> None:
    files = sorted(root.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for p in files[_ADMIN_BULK_JOBS_MAX_STORED:]:
        try:
            p.unlink(missing_ok=True)
        except OSError:
            pass


def _load_persisted_job(job_id: str) -> Optional[Dict[str, Any]]:
    jid = (job_id or "").strip()
    if not jid:
        return None
    path = _bulk_jobs_dir() / f"{jid}.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        logger.warning("No se pudo leer admin bulk job %s", jid[:8], exc_info=True)
        return None


def _list_jobs_from_files(*, limit: int) -> List[Dict[str, Any]]:
    root = _bulk_jobs_dir()
    if not root.is_dir():
        return []
    files = sorted(root.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    out: List[Dict[str, Any]] = []
    for path in files[: max(1, min(limit, 100))]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict) or not _is_bulk_job(data):
            continue
        row = _job_list_row_from_payload({**data, "job_id": data.get("job_id") or path.stem})
        out.append(row)
    return out


def list_persisted_bulk_jobs(*, limit: int = 40) -> List[Dict[str, Any]]:
    """Lista análisis guardados (memoria + Postgres + disco), más recientes primero."""
    cap = max(1, min(limit, 100))
    merged: Dict[str, Dict[str, Any]] = {}

    for row in _list_jobs_from_files(limit=cap):
        jid = row.get("job_id")
        if jid:
            merged[jid] = row

    try:
        for row in _list_jobs_db(limit=cap):
            jid = row.get("job_id")
            if jid:
                merged[jid] = row
    except Exception:
        logger.warning("No se pudo listar admin bulk jobs desde DB", exc_info=True)

    with _jobs_lock:
        for job in _jobs.values():
            payload = _public_job_view(job)
            jid = payload.get("job_id")
            if jid:
                merged[jid] = _job_list_row_from_payload(payload)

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
            full = get_bulk_job(str(row.get("job_id") or ""))
            if full and _is_bulk_job(full):
                row = _job_list_row_from_payload(full)
        out.append(row)
    return out


def get_bulk_job(job_id: str) -> Optional[Dict[str, Any]]:
    jid = (job_id or "").strip()
    with _jobs_lock:
        _purge_old_jobs()
        job = _jobs.get(jid)
        if job and _is_bulk_job(job):
            return _resolve_stale_job(_public_job_view(job))
    try:
        data = _load_job_db(jid)
        if data and _is_bulk_job(data):
            return _resolve_stale_job(data)
    except Exception:
        logger.warning("No se pudo cargar admin bulk job %s desde DB", jid[:8], exc_info=True)
    persisted = _load_persisted_job(jid)
    if persisted and _is_bulk_job(persisted):
        return _resolve_stale_job(persisted)
    return None


def _public_job_view(job: Dict[str, Any]) -> Dict[str, Any]:
    out = {k: v for k, v in job.items() if not k.startswith("_")}
    return out


def start_bulk_prompt_sources_job(country_iso: str, prompts: List[str]) -> Dict[str, Any]:
    cc, lines = validate_bulk_prompt_request(country_iso, prompts)
    job_id = str(uuid.uuid4())
    task_count = len(lines) * len(ADMIN_BULK_PROVIDERS) * ADMIN_BULK_RUNS_PER_LLM
    job: Dict[str, Any] = {
        "job_id": job_id,
        "job_type": JOB_TYPE,
        "status": "queued",
        "country_iso": cc,
        "prompt_count": len(lines),
        "prompts": lines,
        "task_count": task_count,
        "providers": list(ADMIN_BULK_PROVIDERS),
        "runs_per_llm": ADMIN_BULK_RUNS_PER_LLM,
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
        _purge_old_jobs()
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
            summary = _execute_bulk_job(cc, lines, job_id=job_id)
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
            logger.exception("Admin bulk prompt sources job %s failed", job_id)
            with _jobs_lock:
                j = _jobs.get(job_id)
                if j:
                    j["status"] = "failed"
                    j["error"] = str(e)
                    j["finished_at"] = datetime.now(timezone.utc).isoformat()
                    _persist_job(j)

    threading.Thread(target=_run, daemon=True, name=f"admin-bulk-prompts-{job_id[:8]}").start()
    return _public_job_view(job)


def _execute_bulk_job(country_iso: str, prompts: List[str], *, job_id: str) -> Dict[str, Any]:
    if not (os.getenv("CLORO_API_KEY") or "").strip():
        raise RuntimeError("CLORO_API_KEY no configurada.")

    tasks: List[Tuple[str, str, str, int]] = []
    for idx, text in enumerate(prompts):
        pid = f"p{idx + 1}"
        for prov in ADMIN_BULK_PROVIDERS:
            for run_index in range(1, ADMIN_BULK_RUNS_PER_LLM + 1):
                tasks.append((pid, text, prov, run_index))

    scan_id = f"admin-bulk:{job_id}"
    try:
        deadline_sec = float(os.getenv("ADMIN_BULK_CLORO_DEADLINE_SEC", "7200"))
    except (TypeError, ValueError):
        deadline_sec = 7200.0
    deadline = time.monotonic() + max(300.0, deadline_sec)

    t0 = time.monotonic()
    with _job_heartbeat(job_id, "cloro"):
        _touch_job_progress(job_id, phase="cloro", done=0, total=len(tasks))
        results = run_queries_concurrent(
            country_iso,
            tasks,
            scan_id=scan_id,
            scan_source="admin_bulk_test",
            deadline_monotonic=deadline,
            db=None,
            payload_builder=build_admin_testing_async_payload,
            track_activity=False,
        )
    _touch_job_progress(job_id, phase="summarizing", done=len(tasks), total=len(tasks))
    elapsed_sec = round(time.monotonic() - t0, 1)

    by_provider, category_by_provider, stats = aggregate_top_sources_by_provider(results)
    insights = build_bulk_insights(
        by_provider,
        category_by_provider,
        country_iso=country_iso,
        prompt_count=len(prompts),
    )
    return {
        "by_provider": by_provider,
        "category_by_provider": category_by_provider,
        "insights": insights,
        "stats": {**stats, "elapsed_sec": elapsed_sec},
        "prompts_sample": prompts[:5],
        "prompt_count": len(prompts),
    }
