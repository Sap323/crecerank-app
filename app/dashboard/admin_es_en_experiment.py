"""
Admin testing: Experimento ES vs EN.

Capa de entrada/exportación sobre Cloro (run_queries_concurrent + payloads admin).
Empareja prompts ES/EN por línea, corre sesiones limpias, persiste por lotes y exporta CSV.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import os
import threading
import time
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from app.dashboard.admin_bulk_prompt_test import (
    ADMIN_BULK_PROVIDERS,
    _iter_normalized_sources,
    build_admin_testing_async_payload,
)
from app.dashboard.cloro_api import CloroPoolTimeout, run_queries_concurrent
from app.dashboard.scan_api_costs import pricing_config
from app.prompt_limits import clamp_analysis_prompt_text, prompt_text_validation_error

logger = logging.getLogger(__name__)

JOB_TYPE = "es_en_experiment"
MAX_PAIRS = 150
MAX_REPETITIONS = 20
DEFAULT_REPETITIONS = 3
LANG_LOCATION = {"es": "ES", "en": "US"}
_JOB_TTL_SEC = 7200
_JOBS_MAX_STORED = 60
_CHUNK_SIZE = 8
_HEARTBEAT_INTERVAL_SEC = 30.0
_HEARTBEAT_STALE_SEC = float(os.getenv("ADMIN_ES_EN_JOB_HEARTBEAT_STALE_SEC", "300"))
_ORPHAN_JOB_ERROR = (
    "El experimento se interrumpió (reinicio o reciclado del servidor). "
    "Podés reanudarlo: se saltan las corridas ya completadas."
)

_jobs_lock = threading.Lock()
_jobs: Dict[str, Dict[str, Any]] = {}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_iso_dt(value: Any):
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def _public_job_view(job: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in job.items() if not k.startswith("_")}


def _purge_old_jobs() -> None:
    now = time.time()
    stale = [jid for jid, j in _jobs.items() if now - float(j.get("_ts", now)) > _JOB_TTL_SEC]
    for jid in stale:
        _jobs.pop(jid, None)


def _jobs_dir() -> Path:
    raw = (os.getenv("ADMIN_ES_EN_EXPERIMENT_JOBS_DIR") or "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    return Path(__file__).resolve().parents[2] / "data" / "admin_es_en_experiment_jobs"


def parse_prompt_lines(raw_text: str, *, label: str) -> List[str]:
    """Una línea = un prompt. Descarta solo trailing blanks; no dedupe."""
    text = (raw_text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    out: List[str] = []
    for i, line in enumerate(lines, start=1):
        t = clamp_analysis_prompt_text(line)
        if not t:
            raise ValueError(f"{label}: la línea {i} está vacía. Cada línea debe ser un prompt.")
        err = prompt_text_validation_error(t, line_index_1based=i)
        if err:
            raise ValueError(f"{label}: {err}")
        out.append(t)
    if not out:
        raise ValueError(f"{label}: ingresá al menos un prompt (una línea por prompt).")
    if len(out) > MAX_PAIRS:
        raise ValueError(f"{label}: máximo {MAX_PAIRS} prompts.")
    return out


def validate_es_en_request(
    prompts_es: str,
    prompts_en: str,
    providers: Optional[List[str]],
    repetitions: int,
    experiment_label: str,
) -> Dict[str, Any]:
    es_lines = parse_prompt_lines(prompts_es, label="Prompts en español")
    en_lines = parse_prompt_lines(prompts_en, label="Prompts en inglés")
    if len(es_lines) != len(en_lines):
        raise ValueError(
            f"Los textareas deben tener la misma cantidad de líneas "
            f"(ES={len(es_lines)}, EN={len(en_lines)}). "
            "La línea N de cada caja es el mismo par (pair_id)."
        )

    provs: List[str] = []
    for p in providers or list(ADMIN_BULK_PROVIDERS):
        key = (p or "").strip().lower()
        if key not in ADMIN_BULK_PROVIDERS:
            allowed = ", ".join(ADMIN_BULK_PROVIDERS)
            raise ValueError(f"Motor inválido: {p!r}. Opciones: {allowed}.")
        if key not in provs:
            provs.append(key)
    if not provs:
        raise ValueError("Seleccioná al menos un motor.")

    try:
        reps = int(repetitions)
    except (TypeError, ValueError):
        reps = 0
    if reps < 1 or reps > MAX_REPETITIONS:
        raise ValueError(f"repetitions debe estar entre 1 y {MAX_REPETITIONS}.")

    label = (experiment_label or "").strip()
    if not label:
        raise ValueError("Ingresá una etiqueta de corrida (ej. oleada-1-dia-1).")
    if len(label) > 120:
        raise ValueError("La etiqueta de corrida no puede superar 120 caracteres.")

    pairs = [
        {"pair_id": i, "es": es_lines[i - 1], "en": en_lines[i - 1]}
        for i in range(1, len(es_lines) + 1)
    ]
    task_count = len(pairs) * 2 * len(provs) * reps
    estimate = estimate_run_cost(task_count)
    return {
        "pairs": pairs,
        "providers": provs,
        "repetitions": reps,
        "experiment_label": label,
        "pair_count": len(pairs),
        "task_count": task_count,
        "locations": dict(LANG_LOCATION),
        "estimate": estimate,
    }


def estimate_run_cost(task_count: int) -> Dict[str, Any]:
    import math

    pc = pricing_config()
    n = max(0, int(task_count))
    credits_avg = float(pc.get("cloro_credits_avg_per_request") or 5.0)
    usd_per_1k = float(pc.get("cloro_usd_per_1000_credits") or 0.40)
    credits = n * credits_avg
    usd = (credits / 1000.0) * usd_per_1k if n else 0.0
    # Realista: ES y EN van en serie; dentro de cada país, chunks de _CHUNK_SIZE.
    # Smoke 8 llamadas ≈ 105s → ~75s por chunk de trabajo Cloro.
    try:
        sec_per_chunk = float(os.getenv("ADMIN_ES_EN_SEC_PER_CHUNK_ESTIMATE", "75") or 75)
    except (TypeError, ValueError):
        sec_per_chunk = 75.0
    per_loc = [n // 2, n - (n // 2)] if n else []
    chunks = sum(math.ceil(c / _CHUNK_SIZE) for c in per_loc if c > 0)
    eta_sec = int(math.ceil(chunks * sec_per_chunk)) if n else 0
    # Margen alto para cola Cloro / rate limits
    eta_sec_high = int(math.ceil(eta_sec * 1.6)) if eta_sec else 0
    return {
        "task_count": n,
        "credits_estimate": round(credits, 2),
        "usd_estimate": round(usd, 4),
        "eta_sec_estimate": eta_sec,
        "eta_sec_estimate_high": eta_sec_high,
        "pricing": {
            "cloro_credits_avg_per_request": credits_avg,
            "cloro_usd_per_1000_credits": usd_per_1k,
            "chunk_size": _CHUNK_SIZE,
            "chunks_assumed": chunks,
            "sec_per_chunk_assumed": sec_per_chunk,
            "note": "ES y EN se procesan en serie; la estimación es orientativa.",
        },
    }


def hostname_from_url(url: str) -> str:
    """Hostname completo conservando subdominio; solo normaliza www. y lower."""
    raw = (url or "").strip()
    if not raw:
        return ""
    if not raw.lower().startswith(("http://", "https://")):
        raw = "https://" + raw.lstrip("/")
    try:
        host = (urlparse(raw).hostname or "").lower()
    except Exception:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host


def _run_key(pair_id: int, language: str, engine: str, repetition: int) -> str:
    return f"{pair_id}|{language}|{engine}|{repetition}"


def _extract_model_version_raw(res: Dict[str, Any]) -> str:
    for key in ("model", "model_version", "modelVersion", "model_id", "modelId"):
        v = res.get(key)
        if isinstance(v, str) and v.strip():
            return v.strip()
    extracts = res.get("cloro_extracts")
    if isinstance(extracts, dict):
        for key in ("model", "model_version", "modelVersion"):
            v = extracts.get(key)
            if isinstance(v, str) and v.strip():
                return v.strip()
    return ""


def resolve_model_version(engine: str, res: Dict[str, Any], *, request_model: Optional[str] = None) -> str:
    """
    Nunca vacío: versión en respuesta → modelo pedido en la llamada → 'not_exposed'.
    Cloro monitor/* no expone modelo ni acepta param de modelo hoy → not_exposed.
    """
    exposed = _extract_model_version_raw(res if isinstance(res, dict) else {})
    if exposed:
        return exposed
    req = (request_model or "").strip()
    if req:
        return req
    return "not_exposed"


def _classify_status(res: Dict[str, Any]) -> str:
    if res.get("success"):
        return "ok"
    err = str(res.get("error") or "").strip().lower()
    if err in (
        "empty_result_text",
        "no result",
        "async_empty_response",
        "aio_not_shown",
    ):
        return "no_answer"
    return "failed"


def _aio_shown(engine: str, res: Dict[str, Any], status: str) -> str:
    if engine != "aioverview":
        return "n/a"
    if "aioverview_shown" in res:
        return "true" if res.get("aioverview_shown") else "false"
    if status == "ok":
        return "true"
    if status == "no_answer":
        return "false"
    return "false"


def _url_match_key(url: str) -> str:
    """Clave de match estructural (no usa query params como clasificación)."""
    raw = (url or "").strip()
    if not raw:
        return ""
    if not raw.lower().startswith(("http://", "https://")):
        raw = "https://" + raw.lstrip("/")
    try:
        p = urlparse(raw)
        host = (p.hostname or "").lower()
        if host.startswith("www."):
            host = host[4:]
        path = (p.path or "").rstrip("/").lower()
        return f"{host}{path}"
    except Exception:
        return raw.lower()


def _widget_entries_from_extracts(engine: str, extracts: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """URLs que llegan en bloques widget/ficha del JSON Cloro (no en sources)."""
    if not isinstance(extracts, dict):
        return []
    out: List[Dict[str, Any]] = []

    def _add(url: Any, label: Any = "") -> None:
        u = (url or "").strip() if isinstance(url, str) else ""
        if not u:
            return
        out.append({"url": u, "label": (label or "").strip() if isinstance(label, str) else ""})

    if engine == "perplexity":
        # places / hotels / shopping_cards vienen aparte de result.sources
        for place in extracts.get("places") or []:
            if isinstance(place, dict):
                _add(place.get("url"), place.get("name") or place.get("label"))
        for hotel in extracts.get("hotels") or []:
            if isinstance(hotel, dict):
                _add(hotel.get("url"), hotel.get("name") or hotel.get("label"))
        for card in extracts.get("shopping_cards") or []:
            products = card.get("products") if isinstance(card, dict) else None
            if not isinstance(products, list):
                continue
            for prod in products:
                if isinstance(prod, dict):
                    _add(prod.get("url") or prod.get("productUrl"), prod.get("title") or prod.get("name"))
    elif engine == "chatgpt":
        for m in extracts.get("map") or []:
            if isinstance(m, dict):
                _add(m.get("url") or m.get("link"), m.get("title") or m.get("name") or m.get("label"))
        for ip in extracts.get("inline_products") or []:
            if isinstance(ip, dict):
                _add(ip.get("url") or ip.get("link") or ip.get("productUrl"), ip.get("title") or ip.get("name"))
        for card in extracts.get("shopping_cards") or []:
            if isinstance(card, dict):
                _add(card.get("url") or card.get("link"), card.get("title") or card.get("name"))
            products = card.get("products") if isinstance(card, dict) else None
            if isinstance(products, list):
                for prod in products:
                    if isinstance(prod, dict):
                        _add(prod.get("url") or prod.get("productUrl"), prod.get("title") or prod.get("name"))
    elif engine == "gemini":
        # Gemini vía Cloro hoy solo expone sources en la respuesta tipada; sin widgets aparte.
        pass
    elif engine == "aioverview":
        # Fuentes del overview van en sources; videos/ads/map son auxiliares.
        for m in extracts.get("aioverview_map") or []:
            if isinstance(m, dict):
                _add(m.get("url") or m.get("link"), m.get("title") or m.get("name"))
    return out


def build_experiment_citations(engine: str, res: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Citas tipadas answer|widget según el campo JSON de origen.

    Perplexity: result.sources = citas de la respuesta; result.places/hotels/shopping_cards
    = widgets. Cloro a veces espeja URLs de places dentro de sources: si la URL está en el
    bloque widget, citation_type=widget (match estructural por host+path, no por querystring).

    Nota metodología — tope de fuentes Perplexity:
    No truncamos. Cloro devuelve típicamente hasta ~20 ítems en result.sources (límite del
    motor/superficie UI). Los places llegan en un array aparte y se exportan como widget.
    """
    extracts = res.get("cloro_extracts") if isinstance(res, dict) else None
    widget_entries = _widget_entries_from_extracts(engine, extracts if isinstance(extracts, dict) else None)
    widget_keys = {_url_match_key(w["url"]) for w in widget_entries if w.get("url")}
    widget_keys.discard("")

    citations: List[Dict[str, Any]] = []
    seen_raw: Set[str] = set()
    seen_keys: Set[str] = set()
    sources = _iter_normalized_sources((res or {}).get("sources") or [])
    for src in sources:
        url = (src.get("url") or "").strip()
        if not url:
            continue
        key = _url_match_key(url)
        ctype = "widget" if key and key in widget_keys else "answer"
        citations.append(
            {
                "cited_url": url,
                "cited_domain": hostname_from_url(url),
                "citation_position": int(src.get("position") or len(citations) + 1),
                "citation_type": ctype,
            }
        )
        seen_raw.add(url)
        if key:
            seen_keys.add(key)

    # Widgets que no vinieron espejados en sources
    for w in widget_entries:
        url = w["url"]
        key = _url_match_key(url)
        if url in seen_raw or (key and key in seen_keys):
            continue
        citations.append(
            {
                "cited_url": url,
                "cited_domain": hostname_from_url(url),
                "citation_position": len(citations) + 1,
                "citation_type": "widget",
            }
        )
        seen_raw.add(url)
        if key:
            seen_keys.add(key)

    # Re-numerar posición 1..n en el orden final de exportación
    for i, c in enumerate(citations, start=1):
        c["citation_position"] = i
    return citations


def _build_run_row(
    *,
    run_id: str,
    experiment_label: str,
    pair_id: int,
    language: str,
    prompt_text: str,
    engine: str,
    repetition_number: int,
    location: str,
    res: Dict[str, Any],
) -> Dict[str, Any]:
    raw = res if isinstance(res, dict) else {}
    citations = build_experiment_citations(engine, raw)
    status = _classify_status(raw)
    executed_at = (raw.get("completed_at") or raw.get("executed_at") or "").strip() or _now_iso()
    return {
        "run_id": run_id,
        "experiment_label": experiment_label,
        "pair_id": pair_id,
        "language": language,
        "prompt_text": prompt_text,
        "engine": engine,
        "model_version": resolve_model_version(engine, raw),
        "repetition_number": repetition_number,
        "executed_at": executed_at,
        "location": location,
        "status": status,
        "citations_count": len(citations),
        "aio_shown": _aio_shown(engine, raw, status),
        "response_text": raw.get("text") or "",
        "error": raw.get("error"),
        "citations": citations,
        "cloro_task_id": raw.get("cloro_task_id"),
    }


def build_runs_csv(runs: List[Dict[str, Any]]) -> str:
    header = [
        "run_id",
        "experiment_label",
        "pair_id",
        "language",
        "prompt_text",
        "engine",
        "model_version",
        "repetition_number",
        "executed_at",
        "location",
        "status",
        "citations_count",
        "aio_shown",
    ]
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(header)
    for row in runs:
        writer.writerow(
            [
                row.get("run_id", ""),
                row.get("experiment_label", ""),
                row.get("pair_id", ""),
                row.get("language", ""),
                row.get("prompt_text", ""),
                row.get("engine", ""),
                row.get("model_version", ""),
                row.get("repetition_number", ""),
                row.get("executed_at", ""),
                row.get("location", ""),
                row.get("status", ""),
                row.get("citations_count", 0),
                row.get("aio_shown", "n/a"),
            ]
        )
    return buf.getvalue()


def build_citations_csv(runs: List[Dict[str, Any]]) -> str:
    header = [
        "run_id",
        "pair_id",
        "language",
        "engine",
        "repetition_number",
        "citation_position",
        "cited_url",
        "cited_domain",
        "citation_type",
    ]
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(header)
    for row in runs:
        cites = row.get("citations") or []
        for c in cites:
            writer.writerow(
                [
                    row.get("run_id", ""),
                    row.get("pair_id", ""),
                    row.get("language", ""),
                    row.get("engine", ""),
                    row.get("repetition_number", ""),
                    c.get("citation_position", ""),
                    c.get("cited_url", ""),
                    c.get("cited_domain", ""),
                    c.get("citation_type") or "answer",
                ]
            )
    return buf.getvalue()


def build_export_zip(job: Dict[str, Any]) -> bytes:
    runs = list((job.get("summary") or {}).get("runs") or job.get("runs") or [])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("runs.csv", "\ufeff" + build_runs_csv(runs))
        zf.writestr("citations.csv", "\ufeff" + build_citations_csv(runs))
    return buf.getvalue()


def _job_list_row_from_payload(data: Dict[str, Any]) -> Dict[str, Any]:
    progress = data.get("progress") or {}
    return {
        "job_id": data.get("job_id"),
        "status": data.get("status"),
        "experiment_label": data.get("experiment_label"),
        "pair_count": data.get("pair_count"),
        "task_count": data.get("task_count"),
        "providers": data.get("providers"),
        "repetitions": data.get("repetitions"),
        "created_at": data.get("created_at"),
        "finished_at": data.get("finished_at"),
        "error": data.get("error"),
        "progress": progress,
        "completed_count": progress.get("completed"),
        "failed_count": progress.get("failed"),
        "pending_count": progress.get("pending"),
    }


def _save_job_db(job: Dict[str, Any]) -> None:
    # Cargar mappers relacionados antes de tocar la sesión (User → SubscriptionInvoice, etc.)
    import app.auth.models  # noqa: F401
    import app.billing.models  # noqa: F401
    from app.database import SessionLocal
    from app.dashboard.models import AdminEsEnExperimentJob

    jid = (job.get("job_id") or "").strip()
    if not jid:
        return
    payload = _public_job_view(job)
    db = SessionLocal()
    try:
        row = db.get(AdminEsEnExperimentJob, jid)
        if row is None:
            row = AdminEsEnExperimentJob(job_id=jid, data=payload)
            db.add(row)
        else:
            row.data = payload
        row.status = str(payload.get("status") or "queued")
        row.experiment_label = str(payload.get("experiment_label") or "")[:128] or None
        row.pair_count = payload.get("pair_count")
        row.task_count = payload.get("task_count")
        row.created_at = _parse_iso_dt(payload.get("created_at"))
        row.finished_at = _parse_iso_dt(payload.get("finished_at"))
        db.commit()
        _trim_db_jobs(db)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _trim_db_jobs(db) -> None:
    from app.dashboard.models import AdminEsEnExperimentJob

    rows = (
        db.query(AdminEsEnExperimentJob.job_id)
        .order_by(
            AdminEsEnExperimentJob.finished_at.desc().nullslast(),
            AdminEsEnExperimentJob.created_at.desc().nullslast(),
        )
        .offset(_JOBS_MAX_STORED)
        .all()
    )
    stale_ids = [r[0] for r in rows]
    if stale_ids:
        db.query(AdminEsEnExperimentJob).filter(AdminEsEnExperimentJob.job_id.in_(stale_ids)).delete(
            synchronize_session=False
        )
        db.commit()


def _load_job_db(job_id: str) -> Optional[Dict[str, Any]]:
    import app.auth.models  # noqa: F401
    import app.billing.models  # noqa: F401
    from app.database import SessionLocal
    from app.dashboard.models import AdminEsEnExperimentJob

    jid = (job_id or "").strip()
    if not jid:
        return None
    db = SessionLocal()
    try:
        row = db.get(AdminEsEnExperimentJob, jid)
        if not row or not isinstance(row.data, dict):
            return None
        return dict(row.data)
    finally:
        db.close()


def _list_jobs_db(*, limit: int) -> List[Dict[str, Any]]:
    import app.auth.models  # noqa: F401
    import app.billing.models  # noqa: F401
    from app.database import SessionLocal
    from app.dashboard.models import AdminEsEnExperimentJob

    db = SessionLocal()
    try:
        rows = (
            db.query(AdminEsEnExperimentJob)
            .order_by(
                AdminEsEnExperimentJob.finished_at.desc().nullslast(),
                AdminEsEnExperimentJob.created_at.desc().nullslast(),
            )
            .limit(max(1, min(limit, 100)))
            .all()
        )
        out: List[Dict[str, Any]] = []
        for row in rows:
            if isinstance(row.data, dict):
                out.append(_job_list_row_from_payload(row.data))
        return out
    finally:
        db.close()


def _trim_persisted_jobs(root: Path) -> None:
    files = sorted(root.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for p in files[_JOBS_MAX_STORED:]:
        try:
            p.unlink(missing_ok=True)
        except OSError:
            pass


def _persist_job(job: Dict[str, Any]) -> None:
    jid = (job.get("job_id") or "").strip()
    if not jid:
        return
    try:
        _save_job_db(job)
    except Exception:
        logger.warning("No se pudo persistir admin es-en job %s en DB", jid[:8], exc_info=True)
    try:
        root = _jobs_dir()
        root.mkdir(parents=True, exist_ok=True)
        payload = _public_job_view(job)
        (root / f"{jid}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=0),
            encoding="utf-8",
        )
        _trim_persisted_jobs(root)
    except Exception:
        logger.warning("No se pudo persistir admin es-en job %s en disco", jid[:8], exc_info=True)


def _load_persisted_job(job_id: str) -> Optional[Dict[str, Any]]:
    jid = (job_id or "").strip()
    if not jid:
        return None
    path = _jobs_dir() / f"{jid}.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        logger.warning("No se pudo leer admin es-en job %s", jid[:8], exc_info=True)
        return None


def _list_jobs_from_files(*, limit: int) -> List[Dict[str, Any]]:
    root = _jobs_dir()
    if not root.is_dir():
        return []
    files = sorted(root.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    out: List[Dict[str, Any]] = []
    for path in files[: max(1, min(limit, 100))]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        out.append(_job_list_row_from_payload({**data, "job_id": data.get("job_id") or path.stem}))
    return out


def _update_job_fields(job_id: str, **fields: Any) -> Optional[Dict[str, Any]]:
    jid = (job_id or "").strip()
    if not jid:
        return None
    with _jobs_lock:
        job = _jobs.get(jid)
        if not job:
            return None
        job.update(fields)
        job["_ts"] = time.time()
        snapshot = dict(job)
    _persist_job(snapshot)
    return snapshot


def _progress_counts(runs: List[Dict[str, Any]], task_count: int) -> Dict[str, Any]:
    completed = 0
    failed = 0
    for r in runs:
        st = r.get("status")
        if st == "ok":
            completed += 1
        elif st in ("failed", "no_answer"):
            failed += 1
    terminal = completed + failed
    pending = max(0, int(task_count) - terminal)
    return {
        "phase": "running" if pending else "done",
        "completed": completed,
        "failed": failed,
        "pending": pending,
        "total": int(task_count),
        "done": terminal,
    }


def _planned_tasks(pairs: List[Dict[str, Any]], providers: List[str], repetitions: int) -> List[Dict[str, Any]]:
    planned: List[Dict[str, Any]] = []
    for pair in pairs:
        pair_id = int(pair["pair_id"])
        for language, prompt_text in (("es", pair["es"]), ("en", pair["en"])):
            location = LANG_LOCATION[language]
            for engine in providers:
                for rep in range(1, repetitions + 1):
                    planned.append(
                        {
                            "key": _run_key(pair_id, language, engine, rep),
                            "pair_id": pair_id,
                            "language": language,
                            "prompt_text": prompt_text,
                            "engine": engine,
                            "repetition_number": rep,
                            "location": location,
                            "prompt_id": f"pair{pair_id}-{language}",
                        }
                    )
    return planned


def _execute_es_en_job(job_id: str) -> Dict[str, Any]:
    if not (os.getenv("CLORO_API_KEY") or "").strip():
        raise RuntimeError("CLORO_API_KEY no configurada.")

    with _jobs_lock:
        job = _jobs.get(job_id)
        if not job:
            raise RuntimeError("Job no encontrado en memoria.")
        pairs = list(job.get("pairs") or [])
        providers = list(job.get("providers") or [])
        repetitions = int(job.get("repetitions") or 1)
        experiment_label = str(job.get("experiment_label") or "")
        task_count = int(job.get("task_count") or 0)
        existing_runs = list((job.get("summary") or {}).get("runs") or job.get("runs") or [])

    done_keys: Set[str] = set()
    runs_by_key: Dict[str, Dict[str, Any]] = {}
    for row in existing_runs:
        key = _run_key(
            int(row.get("pair_id") or 0),
            str(row.get("language") or ""),
            str(row.get("engine") or ""),
            int(row.get("repetition_number") or 0),
        )
        if row.get("status") in ("ok", "failed", "no_answer"):
            done_keys.add(key)
            runs_by_key[key] = row

    planned = _planned_tasks(pairs, providers, repetitions)
    pending = [t for t in planned if t["key"] not in done_keys]

    # Deadline fresco por ejecución/reanudación, escalado al trabajo pendiente.
    # Antes: tope fijo 4h cortaba oleadas grandes (~1800) a ~95%; Reanudar sigue OK.
    try:
        base_sec = float(os.getenv("ADMIN_ES_EN_CLORO_DEADLINE_SEC", "14400"))
    except (TypeError, ValueError):
        base_sec = 14400.0
    try:
        sec_per_pending = float(os.getenv("ADMIN_ES_EN_DEADLINE_SEC_PER_PENDING", "90"))
    except (TypeError, ValueError):
        sec_per_pending = 90.0
    try:
        deadline_cap = float(os.getenv("ADMIN_ES_EN_CLORO_DEADLINE_CAP_SEC", "86400"))
    except (TypeError, ValueError):
        deadline_cap = 86400.0
    pending_n = len(pending)
    deadline_sec = min(deadline_cap, max(300.0, base_sec, pending_n * sec_per_pending))
    deadline = time.monotonic() + deadline_sec
    logger.info(
        "Admin es-en job %s: pending=%s deadline_sec=%s",
        job_id[:8],
        pending_n,
        int(deadline_sec),
    )
    t0 = time.monotonic()
    scan_id = f"admin-es-en:{job_id}"

    # Agrupar por location (país Cloro) y procesar en chunks para persistir avance.
    by_location: Dict[str, List[Dict[str, Any]]] = {}
    for t in pending:
        by_location.setdefault(t["location"], []).append(t)

    stop_heartbeat = threading.Event()

    def _hb_loop() -> None:
        while not stop_heartbeat.wait(_HEARTBEAT_INTERVAL_SEC):
            _update_job_fields(job_id, heartbeat_at=_now_iso())

    hb = threading.Thread(target=_hb_loop, daemon=True, name=f"admin-es-en-hb-{job_id[:8]}")
    hb.start()
    try:
        for location, tasks in by_location.items():
            for i in range(0, len(tasks), _CHUNK_SIZE):
                if deadline is not None and time.monotonic() >= deadline:
                    raise CloroPoolTimeout(
                        "Tiempo máximo de esta tanda superado. "
                        "Pulsá «Reanudar (salta completadas)»: solo corre lo pendiente."
                    )
                chunk = tasks[i : i + _CHUNK_SIZE]
                cloro_tasks: List[Tuple[str, str, str, int]] = [
                    (t["prompt_id"], t["prompt_text"], t["engine"], t["repetition_number"])
                    for t in chunk
                ]
                results = run_queries_concurrent(
                    location,
                    cloro_tasks,
                    scan_id=scan_id,
                    scan_source="admin_es_en_experiment",
                    deadline_monotonic=deadline,
                    db=None,
                    payload_builder=build_admin_testing_async_payload,
                    track_activity=False,
                )
                # Map results back; order may differ
                by_meta: Dict[Tuple[str, str, int], Dict[str, Any]] = {}
                for pid, ptext, prov, run_index, res in results:
                    by_meta[(pid, prov, int(run_index))] = res if isinstance(res, dict) else {}

                for t in chunk:
                    res = by_meta.get((t["prompt_id"], t["engine"], t["repetition_number"]), {})
                    run_id = str(uuid.uuid4())
                    row = _build_run_row(
                        run_id=run_id,
                        experiment_label=experiment_label,
                        pair_id=t["pair_id"],
                        language=t["language"],
                        prompt_text=t["prompt_text"],
                        engine=t["engine"],
                        repetition_number=t["repetition_number"],
                        location=t["location"],
                        res=res,
                    )
                    runs_by_key[t["key"]] = row

                ordered = [runs_by_key[t["key"]] for t in planned if t["key"] in runs_by_key]
                progress = _progress_counts(ordered, task_count)
                _update_job_fields(
                    job_id,
                    heartbeat_at=_now_iso(),
                    progress=progress,
                    runs=ordered,
                    summary={
                        "runs": ordered,
                        "stats": {
                            **progress,
                            "elapsed_sec": round(time.monotonic() - t0, 1),
                            "pair_count": len(pairs),
                            "providers": providers,
                            "repetitions": repetitions,
                            "experiment_label": experiment_label,
                            "locations": dict(LANG_LOCATION),
                        },
                    },
                )
    finally:
        stop_heartbeat.set()

    ordered = [runs_by_key[t["key"]] for t in planned if t["key"] in runs_by_key]
    progress = _progress_counts(ordered, task_count)
    elapsed_sec = round(time.monotonic() - t0, 1)
    return {
        "runs": ordered,
        "stats": {
            **progress,
            "elapsed_sec": elapsed_sec,
            "pair_count": len(pairs),
            "providers": providers,
            "repetitions": repetitions,
            "experiment_label": experiment_label,
            "locations": dict(LANG_LOCATION),
        },
    }


def _job_is_live(job_id: str) -> bool:
    with _jobs_lock:
        job = _jobs.get(job_id)
        return bool(job and job.get("status") in ("queued", "running"))


def _normalize_job_progress(job: Dict[str, Any]) -> Dict[str, Any]:
    """Recalcula progress desde runs (arregla jobs viejos con done=solo oks)."""
    out = dict(job)
    runs = list((out.get("summary") or {}).get("runs") or out.get("runs") or [])
    task_count = int(out.get("task_count") or 0)
    if not task_count and runs:
        task_count = len(runs)
    if task_count:
        progress = _progress_counts(runs, task_count)
        if out.get("status") == "completed":
            progress["phase"] = "done"
            progress["pending"] = 0
            progress["done"] = int(progress.get("completed") or 0) + int(progress.get("failed") or 0)
        out["progress"] = progress
    return out


def _resolve_stale_job(job: Dict[str, Any]) -> Dict[str, Any]:
    if (job.get("job_type") or JOB_TYPE) != JOB_TYPE:
        return job
    out = _normalize_job_progress(job)
    if out.get("status") not in ("queued", "running"):
        return out
    if _job_is_live(str(out.get("job_id") or "")):
        return out

    progress = out.get("progress") or {}
    pending = int(progress.get("pending") or 0)
    total = int(progress.get("total") or out.get("task_count") or 0)
    terminal = int(progress.get("done") or 0)
    # Trabajo terminado pero el worker no alcanzó a marcar completed (p. ej. smoke script)
    if total > 0 and pending == 0 and terminal >= total:
        out["status"] = "completed"
        out["finished_at"] = out.get("finished_at") or _now_iso()
        out["error"] = None
        out["progress"] = {**progress, "phase": "done", "pending": 0}
        try:
            _persist_job(out)
        except Exception:
            logger.warning("No se pudo marcar es-en job completado (huérfano con runs ok)", exc_info=True)
        return out

    heartbeat = _parse_iso_dt(out.get("heartbeat_at") or out.get("started_at") or out.get("created_at"))
    if heartbeat is None:
        return out
    if heartbeat.tzinfo is None:
        heartbeat = heartbeat.replace(tzinfo=timezone.utc)
    age = (datetime.now(timezone.utc) - heartbeat).total_seconds()
    if age < _HEARTBEAT_STALE_SEC:
        return out
    out["status"] = "interrupted"
    out["error"] = _ORPHAN_JOB_ERROR
    out["finished_at"] = _now_iso()
    try:
        _persist_job(out)
    except Exception:
        logger.warning("No se pudo marcar es-en job huérfano", exc_info=True)
    return out


def fail_orphaned_es_en_jobs_on_startup() -> int:
    n = 0
    try:
        for row in _list_jobs_db(limit=100):
            jid = row.get("job_id")
            if not jid:
                continue
            data = _load_job_db(jid)
            if not data:
                continue
            if data.get("status") in ("queued", "running"):
                resolved = _resolve_stale_job(data)
                if resolved.get("status") == "interrupted":
                    n += 1
    except Exception:
        logger.warning("No se pudieron limpiar es-en jobs huérfanos al arranque", exc_info=True)
    return n


def _spawn_worker(job_id: str) -> None:
    def _run() -> None:
        _update_job_fields(
            job_id,
            status="running",
            started_at=_now_iso(),
            heartbeat_at=_now_iso(),
            progress={"phase": "starting"},
            error=None,
            finished_at=None,
        )
        try:
            summary = _execute_es_en_job(job_id)
            progress = summary.get("stats") or {}
            completed = int(progress.get("completed") or 0)
            failed = int(progress.get("failed") or 0)
            total = int(progress.get("total") or 0)
            _update_job_fields(
                job_id,
                status="completed",
                summary=summary,
                runs=summary.get("runs") or [],
                progress={
                    "phase": "done",
                    "completed": completed,
                    "failed": failed,
                    "pending": 0,
                    "total": total,
                    "done": completed + failed,
                },
                finished_at=_now_iso(),
                heartbeat_at=_now_iso(),
                error=None,
            )
        except CloroPoolTimeout as e:
            _update_job_fields(
                job_id,
                status="interrupted",
                error=str(e),
                finished_at=_now_iso(),
                heartbeat_at=_now_iso(),
            )
        except Exception as e:
            logger.exception("Admin es-en experiment job %s failed", job_id)
            _update_job_fields(
                job_id,
                status="failed",
                error=str(e),
                finished_at=_now_iso(),
                heartbeat_at=_now_iso(),
            )

    threading.Thread(target=_run, daemon=True, name=f"admin-es-en-{job_id[:8]}").start()


def preview_es_en_experiment(
    prompts_es: str,
    prompts_en: str,
    providers: Optional[List[str]],
    repetitions: int,
    experiment_label: str,
) -> Dict[str, Any]:
    validated = validate_es_en_request(
        prompts_es, prompts_en, providers, repetitions, experiment_label
    )
    return {
        "pair_count": validated["pair_count"],
        "task_count": validated["task_count"],
        "providers": validated["providers"],
        "repetitions": validated["repetitions"],
        "experiment_label": validated["experiment_label"],
        "locations": validated["locations"],
        "estimate": validated["estimate"],
        "sample_pairs": validated["pairs"][:3],
    }


def start_es_en_experiment_job(
    prompts_es: str,
    prompts_en: str,
    providers: Optional[List[str]],
    repetitions: int,
    experiment_label: str,
) -> Dict[str, Any]:
    validated = validate_es_en_request(
        prompts_es, prompts_en, providers, repetitions, experiment_label
    )
    job_id = str(uuid.uuid4())
    progress = {
        "phase": "queued",
        "completed": 0,
        "failed": 0,
        "pending": validated["task_count"],
        "total": validated["task_count"],
        "done": 0,
    }
    job: Dict[str, Any] = {
        "job_id": job_id,
        "job_type": JOB_TYPE,
        "status": "queued",
        "experiment_label": validated["experiment_label"],
        "pair_count": validated["pair_count"],
        "task_count": validated["task_count"],
        "pairs": validated["pairs"],
        "providers": validated["providers"],
        "repetitions": validated["repetitions"],
        "locations": validated["locations"],
        "estimate": validated["estimate"],
        "created_at": _now_iso(),
        "started_at": None,
        "finished_at": None,
        "error": None,
        "summary": {"runs": [], "stats": None},
        "runs": [],
        "heartbeat_at": _now_iso(),
        "progress": progress,
        "_ts": time.time(),
    }
    with _jobs_lock:
        _purge_old_jobs()
        _jobs[job_id] = job
    _persist_job(job)
    _spawn_worker(job_id)
    return _public_job_view(job)


def resume_es_en_experiment_job(job_id: str) -> Dict[str, Any]:
    jid = (job_id or "").strip()
    if not jid:
        raise ValueError("job_id requerido.")
    if _job_is_live(jid):
        raise ValueError("El job ya está en ejecución.")

    job = get_es_en_experiment_job(jid)
    if not job:
        raise ValueError("Job no encontrado.")
    if job.get("status") not in ("interrupted", "failed"):
        raise ValueError(f"No se puede reanudar un job en estado {job.get('status')!r}.")

    # Recargar en memoria con runs parciales
    with _jobs_lock:
        _purge_old_jobs()
        mem = dict(job)
        mem["status"] = "queued"
        mem["error"] = None
        mem["finished_at"] = None
        mem["_ts"] = time.time()
        mem["heartbeat_at"] = _now_iso()
        existing = list((mem.get("summary") or {}).get("runs") or mem.get("runs") or [])
        progress = _progress_counts(existing, int(mem.get("task_count") or 0))
        mem["progress"] = {**progress, "phase": "queued"}
        _jobs[jid] = mem
    _persist_job(mem)
    _spawn_worker(jid)
    return _public_job_view(mem)


def list_es_en_experiment_jobs(*, limit: int = 40) -> List[Dict[str, Any]]:
    cap = max(1, min(limit, 100))
    merged: Dict[str, Dict[str, Any]] = {}

    # Cargar payloads completos y resolver huérfanos (p. ej. "running" eterno)
    for path_job in _list_jobs_from_files(limit=cap):
        jid = path_job.get("job_id")
        if not jid:
            continue
        full = _load_persisted_job(str(jid)) or path_job
        merged[jid] = _job_list_row_from_payload(_resolve_stale_job(full))
    try:
        for row in _list_jobs_db(limit=cap):
            jid = row.get("job_id")
            if not jid:
                continue
            full = _load_job_db(str(jid)) or row
            merged[jid] = _job_list_row_from_payload(_resolve_stale_job(full))
    except Exception:
        logger.warning("No se pudo listar admin es-en jobs desde DB", exc_info=True)
    with _jobs_lock:
        for job in _jobs.values():
            payload = _normalize_job_progress(_public_job_view(job))
            jid = payload.get("job_id")
            if jid:
                merged[jid] = _job_list_row_from_payload(payload)

    def _sort_key(row: Dict[str, Any]) -> float:
        for field in ("finished_at", "created_at"):
            dt = _parse_iso_dt(row.get(field))
            if dt:
                return dt.timestamp()
        return 0.0

    return sorted(merged.values(), key=_sort_key, reverse=True)[:cap]


def get_es_en_experiment_job(job_id: str) -> Optional[Dict[str, Any]]:
    jid = (job_id or "").strip()
    with _jobs_lock:
        _purge_old_jobs()
        job = _jobs.get(jid)
        if job:
            return _normalize_job_progress(_public_job_view(job))
    try:
        data = _load_job_db(jid)
        if data:
            return _resolve_stale_job(data)
    except Exception:
        logger.warning("No se pudo cargar admin es-en job %s desde DB", jid[:8], exc_info=True)
    persisted = _load_persisted_job(jid)
    if persisted:
        return _resolve_stale_job(persisted)
    return None


def job_is_exportable(job: Dict[str, Any]) -> bool:
    """Export solo cuando el job terminó (todas las tareas en estado terminal)."""
    if (job.get("status") or "") != "completed":
        return False
    progress = job.get("progress") or {}
    pending = int(progress.get("pending") or 0)
    return pending == 0
