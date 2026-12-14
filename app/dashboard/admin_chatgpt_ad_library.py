"""Jobs admin para capturar anuncios de ChatGPT e ingerirlos en la biblioteca."""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from collections import defaultdict
from types import SimpleNamespace
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.auth import models as auth_models  # noqa: F401
from app.setup import models as setup_models  # noqa: F401
from app.billing import models as billing_models  # noqa: F401
from app.dashboard.chatgpt_ad_library import AdIngestContext, ingest_cloro_ads
from app.dashboard.chatgpt_ads_dataforseo import LIVE_USD_PER_TASK, run_chatgpt_scraper_tasks
from app.dashboard.cloro_api import (
    CloroPoolTimeout,
    chatgpt_ad_followup_prompt,
    run_queries_concurrent,
)
from app.dashboard.dataforseo_client import configured as dataforseo_configured
from app.dashboard.models import ChatgptAdLibraryRun, ChatgptAdSeedPrompt

logger = logging.getLogger(__name__)

# Respaldo si Cloro no manda x-credits-charged. Medido en monitor/chatgpt MX
# con include.ads + el follow-up: 10 (el segundo prompt suma +1).
CAPTURE_CREDITS_PER_RUN = 10
CAPTURE_MAX_REPETITIONS = 10
CAPTURE_SAMPLE_SIZES = (50, 200, 500)
CONVERSATION_PROMPT_COUNTS = (1, 3)
_CONVERSATION_PREFIX = "@@crece-conv:"
ENGINE_CLORO = "cloro"
ENGINE_DATAFORSEO = "dataforseo"
CAPTURE_ENGINES = (ENGINE_CLORO, ENGINE_DATAFORSEO)
_JOB_TTL_SEC = 7200
_JOBS_MAX_STORED = 80
_HEARTBEAT_INTERVAL_SEC = 30.0
_HEARTBEAT_STALE_SEC = 300.0
_ORPHAN_JOB_ERROR = (
    "La captura se interrumpió (reinicio o reciclado del servidor). "
    "Los anuncios de esta corrida no se guardaron; vuelve a lanzarla."
)
_jobs_lock = threading.Lock()
_jobs: Dict[str, Dict[str, Any]] = {}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_iso_dt(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def _public(job: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in job.items() if not key.startswith("_")}


def _normalize_engine(value: Any) -> str:
    raw = str(value or ENGINE_CLORO).strip().lower()
    if raw in ("", ENGINE_CLORO, "v1"):
        return ENGINE_CLORO
    if raw in (ENGINE_DATAFORSEO, "dfs", "v2"):
        return ENGINE_DATAFORSEO
    raise ValueError("engine debe ser cloro o dataforseo")


def _job_engine(payload: Optional[Dict[str, Any]]) -> str:
    try:
        return _normalize_engine((payload or {}).get("engine"))
    except ValueError:
        return ENGINE_CLORO


def _purge_old_jobs() -> None:
    now = time.time()
    for job_id in [
        key
        for key, job in _jobs.items()
        if now - float(job.get("_ts", now)) > _JOB_TTL_SEC
    ]:
        _jobs.pop(job_id, None)


def _save_job_db(job: Dict[str, Any]) -> None:
    from app.database import SessionLocal

    payload = _public(job)
    job_id = str(payload.get("job_id") or "").strip()
    country = str(payload.get("country_iso") or "").strip().upper()
    if not job_id or len(country) != 2:
        raise ValueError("job_id y country_iso son obligatorios")
    db = SessionLocal()
    try:
        row = db.get(ChatgptAdLibraryRun, job_id)
        if row is None:
            row = ChatgptAdLibraryRun(job_id=job_id, data=payload)
            db.add(row)
        row.status = str(payload.get("status") or "queued")
        row.country_iso = country
        row.prompt_count = int(payload.get("prompt_count") or 0)
        row.repetitions = int(payload.get("repetitions") or 0)
        row.estimated_credits = int(payload.get("estimated_credits") or 0)
        summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
        consumed = summary.get("credits_consumed")
        row.actual_credits = int(consumed) if isinstance(consumed, (int, float)) else None
        row.created_at = _parse_iso_dt(payload.get("created_at"))
        row.finished_at = _parse_iso_dt(payload.get("finished_at"))
        row.data = payload
        db.commit()
        stale = (
            db.query(ChatgptAdLibraryRun.job_id)
            .order_by(
                ChatgptAdLibraryRun.finished_at.desc().nullslast(),
                ChatgptAdLibraryRun.created_at.desc().nullslast(),
            )
            .offset(_JOBS_MAX_STORED)
            .all()
        )
        if stale:
            stale_ids = [item[0] for item in stale]
            db.query(ChatgptAdLibraryRun).filter(
                ChatgptAdLibraryRun.job_id.in_(stale_ids)
            ).delete(synchronize_session=False)
            db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _persist(job: Dict[str, Any]) -> None:
    try:
        _save_job_db(job)
    except Exception:
        logger.exception("No se pudo persistir ad-library job %s", job.get("job_id"))
        raise


def _job_is_live(job_id: str) -> bool:
    normalized = str(job_id or "").strip()
    if not normalized:
        return False
    with _jobs_lock:
        return normalized in _jobs


def _capture_heartbeat_fresh(job: Dict[str, Any]) -> bool:
    """Otro worker no debe cerrar una captura que sigue latiendo en este u otro proceso."""
    heartbeat = _parse_iso_dt(
        job.get("heartbeat_at") or job.get("started_at") or job.get("created_at")
    )
    if heartbeat is None:
        return False
    if heartbeat.tzinfo is None:
        heartbeat = heartbeat.replace(tzinfo=timezone.utc)
    age = (datetime.now(timezone.utc) - heartbeat).total_seconds()
    return age <= _HEARTBEAT_STALE_SEC


def _touch_capture_heartbeat(job_id: str) -> None:
    with _jobs_lock:
        current = _jobs.get(job_id)
        if current is None or str(current.get("status") or "") not in {"queued", "running"}:
            return
        current["heartbeat_at"] = _utcnow().isoformat()
        current["_ts"] = time.time()
        snapshot = _public(current)
    try:
        _persist(snapshot)
    except Exception:
        logger.exception("No se pudo guardar el latido de la captura %s", job_id)


def _summary_from_progress(job: Dict[str, Any]) -> Dict[str, Any]:
    progress = job.get("progress") if isinstance(job.get("progress"), dict) else {}
    ok = int(progress.get("ok") or 0)
    failed = int(progress.get("failed") or 0)
    with_ads = int(progress.get("with_ads") or 0)
    started = _parse_iso_dt(job.get("started_at"))
    elapsed = None
    if started is not None:
        elapsed = round(
            (datetime.now(timezone.utc) - started.astimezone(timezone.utc)).total_seconds(),
            1,
        )
    country = str(job.get("country_iso") or "").strip().upper()
    return {
        "runs": [],
        "runs_ok": ok,
        "runs_failed": failed,
        "runs_with_ads": with_ads,
        "fill_rate_pct": _rate(with_ads, ok),
        "fill_rate_by_category": {},
        "fill_rate_by_country": {
            country: {
                "runs_ok": ok,
                "runs_failed": failed,
                "runs_with_ads": with_ads,
                "fill_rate_pct": _rate(with_ads, ok),
            }
        }
        if len(country) == 2
        else {},
        "ads_new": 0,
        "ads_known": 0,
        "advertisers_new": 0,
        "impressions_new": 0,
        "asset_errors": 0,
        "credits_consumed": (ok + failed) * CAPTURE_CREDITS_PER_RUN,
        "credits_consumed_is_estimate": True,
        "elapsed_sec": elapsed,
        "recovered_after_orphan": True,
    }


def _failed_runs_message(count: int) -> str:
    failed = int(count or 0)
    if failed == 1:
        return "1 corrida falló tras el reintento"
    return f"{failed} corridas fallaron tras el reintento"


def _status_for_run_tally(runs_ok: Any, runs_failed: Any) -> str:
    """Menos del 10% de fallas deja la captura como completed."""
    failed = int(runs_failed or 0)
    total = int(runs_ok or 0) + failed
    if total <= 0:
        return "failed" if failed else "completed"
    if failed / total < 0.10:
        return "completed"
    return "failed"


def _displayed_status(payload: Dict[str, Any]) -> str:
    status = str(payload.get("status") or "")
    if status != "failed":
        return status
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    runs_ok = summary.get("runs_ok")
    runs_failed = summary.get("runs_failed")
    if runs_ok is None and runs_failed is None:
        progress = payload.get("progress") if isinstance(payload.get("progress"), dict) else {}
        runs_ok = progress.get("ok")
        runs_failed = progress.get("failed")
    if runs_ok is None and runs_failed is None:
        return status
    return _status_for_run_tally(runs_ok, runs_failed)


def _with_displayed_status(payload: Dict[str, Any]) -> Dict[str, Any]:
    shown = dict(payload)
    shown["status"] = _displayed_status(shown)
    return shown


def _mark_job_orphaned(job: Dict[str, Any]) -> Dict[str, Any]:
    stale = dict(job)
    progress = stale.get("progress") if isinstance(stale.get("progress"), dict) else {}
    done = int(progress.get("done") or 0)
    total = int(progress.get("total") or stale.get("task_count") or 0)
    stale["finished_at"] = stale.get("finished_at") or _utcnow().isoformat()
    if total > 0 and done >= total:
        summary = _summary_from_progress(stale)
        stale["summary"] = summary
        stale["status"] = _status_for_run_tally(summary["runs_ok"], summary["runs_failed"])
        stale["error"] = (
            _failed_runs_message(summary["runs_failed"])
            if summary["runs_failed"]
            else None
        )
        stale["warning"] = (
            "Corrida cerrada tras un reinicio del servidor. "
            "El conteo sale del progreso; los anuncios no se reingirieron."
        )
        return stale
    stale["status"] = "failed"
    stale["error"] = _ORPHAN_JOB_ERROR
    return stale


def _resolve_stale_capture_job(job: Dict[str, Any]) -> Dict[str, Any]:
    status = str(job.get("status") or "")
    if status not in {"queued", "running"}:
        return job
    jid = str(job.get("job_id") or "").strip()
    if jid and _job_is_live(jid):
        return job
    if _capture_heartbeat_fresh(job):
        return job
    stale = _mark_job_orphaned(job)
    _persist(stale)
    return stale


def fail_orphaned_ad_library_jobs_on_startup() -> int:
    from app.database import SessionLocal

    failed = 0
    db = SessionLocal()
    try:
        rows = (
            db.query(ChatgptAdLibraryRun)
            .filter(ChatgptAdLibraryRun.status.in_(("queued", "running")))
            .all()
        )
        for row in rows:
            jid = str(row.job_id or "").strip()
            if not jid or _job_is_live(jid):
                continue
            payload = dict(row.data) if isinstance(row.data, dict) else {}
            payload.setdefault("job_id", jid)
            if _capture_heartbeat_fresh(payload):
                continue
            payload["job_id"] = jid
            if not payload.get("country_iso"):
                payload["country_iso"] = row.country_iso
            stale = _mark_job_orphaned(payload)
            _persist(stale)
            failed += 1
    except Exception:
        logger.warning(
            "No se pudieron limpiar ad-library jobs huérfanos al arranque",
            exc_info=True,
        )
    finally:
        db.close()
    if failed:
        logger.warning(
            "Ad library: %s captura(s) huérfana(s) marcada(s) como failed al arranque",
            failed,
        )
    return failed


def _job_list_row(payload: Dict[str, Any]) -> Dict[str, Any]:
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    progress = payload.get("progress") if isinstance(payload.get("progress"), dict) else {}
    return {
        "job_id": payload.get("job_id"),
        "status": _displayed_status(payload),
        "country_iso": payload.get("country_iso"),
        "prompt_count": payload.get("prompt_count"),
        "repetitions": payload.get("repetitions"),
        "task_count": payload.get("task_count"),
        "prompts_per_conversation": payload.get("prompts_per_conversation") or 1,
        "conversation_count": payload.get("conversation_count"),
        "estimated_credits": payload.get("estimated_credits"),
        "created_at": payload.get("created_at"),
        "started_at": payload.get("started_at"),
        "finished_at": payload.get("finished_at"),
        "error": payload.get("error"),
        "fill_rate_pct": summary.get("fill_rate_pct"),
        "ads_new": summary.get("ads_new"),
        "ads_known": summary.get("ads_known"),
        "impressions_new": summary.get("impressions_new"),
        "runs_ok": summary.get("runs_ok"),
        "runs_failed": summary.get("runs_failed"),
        "runs_with_ads": summary.get("runs_with_ads"),
        "recovered_after_orphan": bool(summary.get("recovered_after_orphan")),
        "engine": _job_engine(payload),
        "progress_done": progress.get("done"),
        "progress_total": progress.get("total") or payload.get("task_count"),
        "progress_pct": progress.get("pct"),
    }


def list_capture_jobs(*, limit: int = 40, engine: Optional[str] = None) -> List[Dict[str, Any]]:
    from app.database import SessionLocal

    cap = max(1, min(int(limit), 100))
    merged: Dict[str, Dict[str, Any]] = {}
    db = SessionLocal()
    try:
        rows = (
            db.query(ChatgptAdLibraryRun)
            .order_by(
                ChatgptAdLibraryRun.finished_at.desc().nullslast(),
                ChatgptAdLibraryRun.created_at.desc().nullslast(),
            )
            .limit(_JOBS_MAX_STORED)
            .all()
        )
        for row in rows:
            if isinstance(row.data, dict):
                payload = dict(row.data)
                payload.setdefault("job_id", row.job_id)
                if not payload.get("country_iso"):
                    payload["country_iso"] = row.country_iso
                merged[row.job_id] = _job_list_row(_resolve_stale_capture_job(payload))
    finally:
        db.close()
    with _jobs_lock:
        _purge_old_jobs()
        for job_id, job in _jobs.items():
            merged[job_id] = _job_list_row(_public(job))

    def sort_key(item: Dict[str, Any]) -> float:
        return (_parse_iso_dt(item.get("finished_at") or item.get("created_at")) or datetime.min.replace(
            tzinfo=timezone.utc
        )).timestamp()

    rows = sorted(merged.values(), key=sort_key, reverse=True)
    if engine is not None:
        selected = _normalize_engine(engine)
        rows = [item for item in rows if _job_engine(item) == selected]
    return rows[:cap]


def get_capture_job(job_id: str) -> Optional[Dict[str, Any]]:
    from app.database import SessionLocal

    normalized = str(job_id or "").strip()
    with _jobs_lock:
        _purge_old_jobs()
        if normalized in _jobs:
            return _with_displayed_status(_public(_jobs[normalized]))
    db = SessionLocal()
    try:
        row = db.get(ChatgptAdLibraryRun, normalized)
        if row is None or not isinstance(row.data, dict):
            return None
        payload = dict(row.data)
        payload.setdefault("job_id", normalized)
        if not payload.get("country_iso"):
            payload["country_iso"] = row.country_iso
        return _with_displayed_status(_resolve_stale_capture_job(payload))
    finally:
        db.close()


def delete_capture_job(job_id: str) -> Dict[str, Any]:
    normalized = str(job_id or "").strip()
    if not normalized:
        raise ValueError("job_id es obligatorio")
    job = get_capture_job(normalized)
    if job is None:
        raise KeyError(normalized)
    if str(job.get("status") or "") in {"queued", "running"} and _job_is_live(normalized):
        raise ValueError("No se puede borrar una captura en curso")
    from app.database import SessionLocal

    with _jobs_lock:
        _jobs.pop(normalized, None)
    db = SessionLocal()
    try:
        row = db.get(ChatgptAdLibraryRun, normalized)
        if row is not None:
            db.delete(row)
            db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    return {"ok": True, "job_id": normalized}


def list_seed_prompts(
    *,
    country_iso: Optional[str] = None,
    active_only: bool = False,
) -> List[Dict[str, Any]]:
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        query = db.query(ChatgptAdSeedPrompt)
        if country_iso:
            country = str(country_iso).strip().upper()
            if len(country) != 2 or not country.isalpha():
                raise ValueError("country_iso debe ser ISO-2")
            query = query.filter(ChatgptAdSeedPrompt.country == country)
        if active_only:
            query = query.filter(ChatgptAdSeedPrompt.activo.is_(True))
        rows = query.order_by(
            ChatgptAdSeedPrompt.country,
            ChatgptAdSeedPrompt.categoria,
            ChatgptAdSeedPrompt.prompt_id,
        ).all()
        return [
            {
                "prompt_id": row.prompt_id,
                "pair_id": row.pair_id,
                "prompt_text": row.prompt_text,
                "categoria": row.categoria,
                "intencion": row.intencion,
                "ticket": row.ticket,
                "activo": row.activo,
                "cadencia_dias": row.cadencia_dias,
                "country": row.country,
                "idioma": row.idioma,
                "bloque": row.bloque,
            }
            for row in rows
        ]
    finally:
        db.close()


def _select_prompts(
    *,
    country_iso: str,
    set_mode: str,
    categories: Optional[Sequence[str]],
    block: Optional[str],
    prompt_ids: Optional[Sequence[str]],
    active_only: bool = True,
) -> List[ChatgptAdSeedPrompt]:
    from app.database import SessionLocal

    country = str(country_iso or "").strip().upper()
    if len(country) != 2 or not country.isalpha():
        raise ValueError("country_iso debe ser ISO-2")
    mode = str(set_mode or "").strip().lower()
    if mode not in ("all", "category", "block", "manual"):
        raise ValueError("set_mode debe ser all, category, block o manual")
    db = SessionLocal()
    try:
        query = db.query(ChatgptAdSeedPrompt).filter(ChatgptAdSeedPrompt.country == country)
        if active_only:
            query = query.filter(ChatgptAdSeedPrompt.activo.is_(True))
        if mode == "category":
            selected = sorted({str(value).strip() for value in categories or [] if str(value).strip()})
            if not selected:
                raise ValueError("categories es obligatorio para set_mode=category")
            query = query.filter(ChatgptAdSeedPrompt.categoria.in_(selected))
        elif mode == "block":
            selected_block = str(block or "").strip().lower()
            if selected_block not in ("consumo", "b2b"):
                raise ValueError("block debe ser consumo o b2b")
            query = query.filter(ChatgptAdSeedPrompt.bloque == selected_block)
        elif mode == "manual":
            selected_ids = sorted(
                {str(value).strip().upper() for value in prompt_ids or [] if str(value).strip()}
            )
            if not selected_ids:
                raise ValueError("prompt_ids es obligatorio para set_mode=manual")
            query = query.filter(ChatgptAdSeedPrompt.prompt_id.in_(selected_ids))
        rows = query.order_by(ChatgptAdSeedPrompt.prompt_id).all()
        if not rows:
            raise ValueError(
                "No hay prompts activos para la selección"
                if active_only
                else "No hay prompts para la selección"
            )
        if mode == "manual" and len(rows) != len(set(selected_ids)):
            found = {row.prompt_id for row in rows}
            missing = sorted(set(selected_ids) - found)
            raise ValueError(f"Prompts inexistentes, inactivos o de otro país: {', '.join(missing)}")
        # Copias simples: la sesión se cierra antes de ejecutar el job.
        return [
            ChatgptAdSeedPrompt(
                prompt_id=row.prompt_id,
                pair_id=row.pair_id,
                prompt_text=row.prompt_text,
                categoria=row.categoria,
                intencion=row.intencion,
                ticket=row.ticket,
                activo=row.activo,
                cadencia_dias=row.cadencia_dias,
                country=row.country,
                idioma=row.idioma,
                bloque=row.bloque,
            )
            for row in rows
        ]
    finally:
        db.close()


def _parse_sample_size(value: Any) -> Optional[int]:
    if value in (None, "", 0, "0"):
        return None
    try:
        size = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("sample_size debe ser 50, 200 o 500") from exc
    if size not in CAPTURE_SAMPLE_SIZES:
        raise ValueError("sample_size debe ser 50, 200 o 500")
    return size


def _sample_prompts_round_robin(
    prompts: Sequence[ChatgptAdSeedPrompt],
    sample_size: int,
    offset: int = 0,
) -> List[ChatgptAdSeedPrompt]:
    rows = list(prompts or [])
    if not rows or sample_size <= 0 or sample_size >= len(rows):
        return rows
    grouped: Dict[str, List[ChatgptAdSeedPrompt]] = {}
    for prompt in sorted(
        rows,
        key=lambda item: (
            str(item.categoria or ""),
            0 if item.activo else 1,
            str(item.prompt_id or ""),
        ),
    ):
        grouped.setdefault(str(prompt.categoria or ""), []).append(prompt)
    interleaved: List[ChatgptAdSeedPrompt] = []
    index = 0
    categories = sorted(grouped)
    while True:
        added = False
        for category in categories:
            bucket = grouped[category]
            if index < len(bucket):
                interleaved.append(bucket[index])
                added = True
        if not added:
            break
        index += 1
    start = int(offset or 0) % len(interleaved)
    return [interleaved[(start + step) % len(interleaved)] for step in range(sample_size)]


def _usage_from_payload(payload: Dict[str, Any], *, status: str) -> Tuple[set, set]:
    """Prompts y rubros que una captura de hoy ya intentó."""
    used_ids: set = set()
    used_categories: set = set()
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    runs = summary.get("runs") if isinstance(summary.get("runs"), list) else []
    for item in runs:
        if not isinstance(item, dict):
            continue
        prompt_id = str(item.get("prompt_id") or "").strip()
        if prompt_id:
            used_ids.add(prompt_id)
        for extra in item.get("prompt_ids") or []:
            extra_id = str(extra or "").strip()
            if extra_id:
                used_ids.add(extra_id)
        categoria = str(item.get("categoria") or "").strip()
        if " + " in categoria:
            used_categories.update(part.strip() for part in categoria.split("+") if part.strip())
        elif categoria:
            used_categories.add(categoria)
    if not used_ids and status in {"queued", "running", "completed"}:
        for prompt_id in payload.get("prompt_ids") or []:
            text = str(prompt_id or "").strip()
            if text:
                used_ids.add(text)
        for categoria in payload.get("categories") or []:
            text = str(categoria or "").strip()
            if text:
                used_categories.add(text)
    return used_ids, used_categories


def _same_day_usage(country: str, engine: str) -> Tuple[set, set]:
    """Prompts y rubros ya corridos hoy en este país. Mañana se pueden repetir."""
    from app.database import SessionLocal

    selected = _normalize_engine(engine)
    today = _utcnow().date()
    used_ids: set = set()
    used_categories: set = set()
    db = SessionLocal()
    try:
        rows = (
            db.query(ChatgptAdLibraryRun)
            .filter(ChatgptAdLibraryRun.country_iso == country)
            .all()
        )
        for row in rows:
            created = row.created_at
            if created is None:
                continue
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            if created.astimezone(timezone.utc).date() != today:
                continue
            payload = row.data if isinstance(row.data, dict) else {}
            if _job_engine(payload) != selected:
                continue
            if str(row.job_id or "").startswith("chrome"):
                continue
            ids, categories = _usage_from_payload(payload, status=str(row.status or payload.get("status") or ""))
            used_ids.update(ids)
            used_categories.update(categories)
    except Exception:
        logger.exception("No se pudo leer las capturas de hoy para %s", country)
        return set(), set()
    finally:
        db.close()
    return used_ids, used_categories


def _capture_rotation_offset(country: str, engine: str = ENGINE_CLORO) -> int:
    from app.database import SessionLocal

    selected = _normalize_engine(engine)
    db = SessionLocal()
    try:
        rows = (
            db.query(ChatgptAdLibraryRun.prompt_count, ChatgptAdLibraryRun.data)
            .filter(ChatgptAdLibraryRun.country_iso == country)
            .all()
        )
        total = 0
        for prompt_count, data in rows:
            payload = data if isinstance(data, dict) else {}
            if _job_engine(payload) != selected:
                continue
            total += int(prompt_count or 0)
        return total
    except Exception:
        logger.exception("No se pudo calcular el offset de rotación de prompts")
        return 0
    finally:
        db.close()


def validate_capture_request(
    *,
    country_iso: str,
    repetitions: int,
    set_mode: str,
    categories: Optional[Sequence[str]] = None,
    block: Optional[str] = None,
    prompt_ids: Optional[Sequence[str]] = None,
    sample_size: Any = None,
    engine: Any = ENGINE_CLORO,
) -> Tuple[str, int, List[ChatgptAdSeedPrompt], Optional[int], int, str]:
    country = str(country_iso or "").strip().upper()
    selected_engine = _normalize_engine(engine)
    try:
        repeat_count = int(repetitions)
    except (TypeError, ValueError):
        repeat_count = 0
    if repeat_count < 1 or repeat_count > CAPTURE_MAX_REPETITIONS:
        raise ValueError(f"repetitions debe estar entre 1 y {CAPTURE_MAX_REPETITIONS}")
    limit = _parse_sample_size(sample_size)
    mode = str(set_mode or "").strip().lower()
    # 50/200/500 son una cantidad, no un recorte de los 50 activos del cron.
    prompts = _select_prompts(
        country_iso=country,
        set_mode=set_mode,
        categories=categories,
        block=block,
        prompt_ids=prompt_ids,
        active_only=mode == "manual" or not limit,
    )
    if any(prompt.country != country for prompt in prompts):
        raise ValueError("La selección contiene prompts de otro país")
    if mode != "manual":
        # El rubro puede repetirse el mismo día. El prompt, no: una segunda
        # captura solo entra con búsquedas que hoy todavía no se corrieron.
        used_ids, _used_categories = _same_day_usage(country, selected_engine)
        if used_ids:
            prompts = [prompt for prompt in prompts if prompt.prompt_id not in used_ids]
        if not prompts:
            raise ValueError(
                "Hoy ya corriste todos los prompts de este país. "
                "Una captura nueva repetiría las mismas búsquedas."
            )
    offset = _capture_rotation_offset(country, selected_engine) if limit else 0
    if limit:
        prompts = _sample_prompts_round_robin(prompts, limit, offset)
    return country, repeat_count, prompts, limit, offset, selected_engine


def _parse_prompts_per_conversation(value: Any, *, engine: str) -> int:
    if value in (None, "", 1, "1"):
        size = 1
    elif value in (3, "3"):
        size = 3
    else:
        raise ValueError("La conversación admite 1 o 3 prompts")
    if size not in CONVERSATION_PROMPT_COUNTS:
        raise ValueError("La conversación admite 1 o 3 prompts")
    if size > 1 and _normalize_engine(engine) != ENGINE_CLORO:
        raise ValueError("Las conversaciones de 3 prompts solo están en la captura Cloro")
    return size


def _group_prompts(
    prompts: Sequence[ChatgptAdSeedPrompt],
    prompts_per_conversation: int,
) -> List[List[ChatgptAdSeedPrompt]]:
    rows = list(prompts or [])
    size = 1 if int(prompts_per_conversation or 1) <= 1 else int(prompts_per_conversation)
    if size <= 1:
        return [[row] for row in rows]
    return [rows[index:index + size] for index in range(0, len(rows), size)]


def _encode_conversation(texts: Sequence[str]) -> str:
    cleaned = [str(text).strip() for text in texts if str(text).strip()]
    if len(cleaned) <= 1:
        return cleaned[0] if cleaned else ""
    return _CONVERSATION_PREFIX + json.dumps(cleaned, ensure_ascii=False)


def _decode_conversation(prompt: str) -> List[str]:
    raw = str(prompt or "")
    if not raw.startswith(_CONVERSATION_PREFIX):
        return [raw] if raw else []
    try:
        data = json.loads(raw[len(_CONVERSATION_PREFIX):])
    except json.JSONDecodeError:
        return [raw]
    if not isinstance(data, list):
        return [raw]
    return [str(item).strip() for item in data if str(item).strip()]


def _capture_shape(
    prompts: Sequence[ChatgptAdSeedPrompt],
    repetitions: int,
    prompts_per_conversation: int,
) -> Tuple[List[List[ChatgptAdSeedPrompt]], int, int]:
    groups = _group_prompts(prompts, prompts_per_conversation)
    conversation_count = len(groups)
    return groups, conversation_count, conversation_count * int(repetitions)


def preview_capture_request(**kwargs: Any) -> Dict[str, Any]:
    conversation_size = _parse_prompts_per_conversation(
        kwargs.pop("prompts_per_conversation", None),
        engine=kwargs.get("engine") or ENGINE_CLORO,
    )
    country, repetitions, prompts, sample_size, rotation_offset, engine = validate_capture_request(**kwargs)
    _groups, conversation_count, task_count = _capture_shape(prompts, repetitions, conversation_size)
    estimated_credits = task_count * CAPTURE_CREDITS_PER_RUN if engine == ENGINE_CLORO else 0
    estimated_usd = round(task_count * LIVE_USD_PER_TASK, 4) if engine == ENGINE_DATAFORSEO else 0.0
    note = None
    if sample_size and len(prompts) < int(sample_size):
        count = len(prompts)
        noun = "prompt" if count == 1 else "prompts"
        verb = "analiza" if count == 1 else "analizan"
        queda = "Queda" if count == 1 else "Quedan"
        nuevo = "nuevo" if count == 1 else "nuevos"
        used_ids, _used_categories = _same_day_usage(country, engine)
        if used_ids:
            ran = len(used_ids)
            ran_noun = "prompt" if ran == 1 else "prompts"
            note = (
                f"Hoy ya corriste {ran} {ran_noun}. "
                f"{queda} {count} {noun} {nuevo}, así que se {verb} {count}."
            )
        else:
            note = f"En este set hay {count} {noun}, así que se {verb} {count}."
    return {
        "country_iso": country,
        "engine": engine,
        "prompt_count": len(prompts),
        "prompts_per_conversation": conversation_size,
        "conversation_count": conversation_count,
        "repetitions": repetitions,
        "task_count": task_count,
        "estimated_credits": estimated_credits,
        "estimated_usd": estimated_usd,
        "sample_size": sample_size,
        "rotation_offset": rotation_offset,
        "categories": sorted({prompt.categoria for prompt in prompts}),
        "blocks": sorted({prompt.bloque for prompt in prompts}),
        "note": note,
    }


def _progress_payload(total: int) -> Dict[str, Any]:
    count = max(0, int(total or 0))
    return {
        "done": 0,
        "total": count,
        "ok": 0,
        "failed": 0,
        "with_ads": 0,
        "pct": 0.0,
    }


def _result_has_ads(result: Dict[str, Any]) -> bool:
    extracts = result.get("cloro_extracts") if isinstance(result.get("cloro_extracts"), dict) else {}
    ads = extracts.get("ads") if isinstance(extracts.get("ads"), list) else []
    return bool(ads)


def _record_task_progress(job_id: str, result: Dict[str, Any], *, replace_key: Tuple[str, int]) -> None:
    success = bool(result.get("success"))
    snapshot = None
    with _jobs_lock:
        current = _jobs.get(job_id)
        if current is None:
            return
        seen = current.setdefault("_progress_keys", {})
        seen[replace_key] = {
            "success": success,
            "with_ads": success and _result_has_ads(result),
        }
        total = int(current.get("task_count") or len(seen) or 0)
        done = len(seen)
        ok = sum(1 for item in seen.values() if item.get("success"))
        failed = done - ok
        with_ads = sum(1 for item in seen.values() if item.get("with_ads"))
        progress = {
            "done": done,
            "total": total,
            "ok": ok,
            "failed": failed,
            "with_ads": with_ads,
            "pct": _rate(done, total),
        }
        current["progress"] = progress
        current["heartbeat_at"] = _utcnow().isoformat()
        current["_ts"] = time.time()
        if done == 1 or done % 5 == 0 or done >= total:
            snapshot = {key: value for key, value in current.items() if not key.startswith("_")}
            snapshot["_ts"] = current["_ts"]
    if snapshot is not None:
        _persist(snapshot)


def _ad_followup_prompt(country: str) -> str:
    """Segundo turno: los anuncios salen en el follow-up, no en la primera respuesta."""
    return chatgpt_ad_followup_prompt(country)


def _capture_payload(provider: str, prompt: str, country: str) -> Dict[str, Any]:
    """
    `legacy` va en la raíz. Sin eso el follow-up corre en la web móvil de ChatGPT,
    que no lleva anuncios. No ponerlo dentro de `include`.
    """
    normalized_country = str(country or "").strip().upper()
    if len(normalized_country) != 2 or not normalized_country.isalpha():
        raise ValueError("country es obligatorio para capturas de ads")
    if str(provider or "").strip().lower() != "chatgpt":
        raise ValueError("El runner de ad library solo admite chatgpt")
    turns = _decode_conversation(prompt)
    if len(turns) <= 1:
        text = turns[0] if turns else str(prompt or "")
        turns = [text, _ad_followup_prompt(normalized_country)]
    return {
        "prompt": turns,
        "country": normalized_country,
        "legacy": True,
        "include": {"ads": True, "markdown": True},
    }


def _run_cloro_tasks(
    *,
    job_id: str,
    country: str,
    tasks: List[Tuple[str, str, str, int]],
) -> List[Tuple[str, str, str, int, Dict[str, Any]]]:
    try:
        deadline_seconds = float(os.getenv("ADMIN_AD_LIBRARY_DEADLINE_SEC", "7200"))
    except (TypeError, ValueError):
        deadline_seconds = 7200.0
    deadline = time.monotonic() + max(300.0, deadline_seconds)

    def on_item_complete(pid, _text, _provider, run_index, item):
        _record_task_progress(job_id, item if isinstance(item, dict) else {}, replace_key=(pid, run_index))

    results = run_queries_concurrent(
        country,
        tasks,
        scan_id=f"admin-ad-library:{job_id}",
        scan_source="admin_chatgpt_ad_library",
        deadline_monotonic=deadline,
        db=None,
        payload_builder=_capture_payload,
        track_activity=False,
        on_item_complete=on_item_complete,
    )
    by_key = {(pid, run_index): item for pid, _text, _provider, run_index, item in results}
    failed = [
        task for task in tasks if not bool((by_key.get((task[0], task[3])) or {}).get("success"))
    ]
    if failed:
        time.sleep(5.0)
        retry_results = run_queries_concurrent(
            country,
            failed,
            scan_id=f"admin-ad-library:{job_id}:retry-1",
            scan_source="admin_chatgpt_ad_library_retry",
            deadline_monotonic=deadline,
            db=None,
            payload_builder=_capture_payload,
            track_activity=False,
            on_item_complete=on_item_complete,
        )
        for pid, text, provider, run_index, item in retry_results:
            by_key[(pid, run_index)] = item
    return [
        (pid, text, provider, run_index, by_key.get((pid, run_index), {
            "success": False,
            "error": "missing_result",
            "completed_at": _utcnow().isoformat(),
        }))
        for pid, text, provider, run_index in tasks
    ]


def _run_dfs_tasks(
    *,
    job_id: str,
    country: str,
    tasks: List[Tuple[str, str, str, int]],
    idioma: Optional[str] = None,
) -> List[Tuple[str, str, str, int, Dict[str, Any]]]:
    try:
        deadline_seconds = float(os.getenv("ADMIN_AD_LIBRARY_DEADLINE_SEC", "7200"))
    except (TypeError, ValueError):
        deadline_seconds = 7200.0
    deadline = time.monotonic() + max(300.0, deadline_seconds)

    def on_item_complete(pid, _text, _provider, run_index, item):
        _record_task_progress(job_id, item if isinstance(item, dict) else {}, replace_key=(pid, run_index))

    results = run_chatgpt_scraper_tasks(
        country,
        tasks,
        idioma=idioma,
        deadline_monotonic=deadline,
        on_item_complete=on_item_complete,
    )
    by_key = {(pid, run_index): item for pid, _text, _provider, run_index, item in results}
    failed = [
        task for task in tasks if not bool((by_key.get((task[0], task[3])) or {}).get("success"))
    ]
    if failed:
        time.sleep(5.0)
        retry_results = run_chatgpt_scraper_tasks(
            country,
            failed,
            idioma=idioma,
            deadline_monotonic=deadline,
            on_item_complete=on_item_complete,
        )
        for pid, text, provider, run_index, item in retry_results:
            by_key[(pid, run_index)] = item
    return [
        (pid, text, provider, run_index, by_key.get((pid, run_index), {
            "success": False,
            "error": "missing_result",
            "completed_at": _utcnow().isoformat(),
        }))
        for pid, text, provider, run_index in tasks
    ]


def _rate(numerator: int, denominator: int) -> float:
    return round(100.0 * numerator / denominator, 2) if denominator else 0.0


def _execute_capture_job(
    *,
    job_id: str,
    country: str,
    repetitions: int,
    prompts: List[ChatgptAdSeedPrompt],
    engine: str = ENGINE_CLORO,
    prompts_per_conversation: int = 1,
) -> Dict[str, Any]:
    selected_engine = _normalize_engine(engine)
    if selected_engine == ENGINE_DATAFORSEO:
        if not dataforseo_configured():
            raise RuntimeError("DATAFORSEO_LOGIN/PASSWORD no configuradas")
    elif not (os.getenv("CLORO_API_KEY") or "").strip():
        raise RuntimeError("CLORO_API_KEY no configurada")
    groups, _conversation_count, _task_count = _capture_shape(
        prompts,
        repetitions,
        prompts_per_conversation,
    )
    members_by_task: Dict[Tuple[str, int], List[ChatgptAdSeedPrompt]] = {}
    tasks = []
    for group in groups:
        lead = group[0]
        encoded = _encode_conversation([item.prompt_text for item in group])
        for run_index in range(1, repetitions + 1):
            members_by_task[(lead.prompt_id, run_index)] = group
            tasks.append((lead.prompt_id, encoded, "chatgpt", run_index))
    started = time.monotonic()
    idioma = next((prompt.idioma for prompt in prompts if prompt.idioma), None)
    if selected_engine == ENGINE_DATAFORSEO:
        results = _run_dfs_tasks(job_id=job_id, country=country, tasks=tasks, idioma=idioma)
    else:
        results = _run_cloro_tasks(job_id=job_id, country=country, tasks=tasks)

    from app.database import SessionLocal

    db = SessionLocal()
    ingestion_totals: Dict[str, int] = defaultdict(int)
    run_rows: List[Dict[str, Any]] = []
    category_stats: Dict[str, Dict[str, int]] = defaultdict(
        lambda: {"runs_ok": 0, "runs_failed": 0, "runs_with_ads": 0, "cards": 0}
    )
    credits_reported = 0.0
    credits_complete = True
    dfs_cost_usd = 0.0
    try:
        for prompt_id, prompt_text, _provider, run_index, result in results:
            group = members_by_task.get((prompt_id, run_index)) or []
            if not group:
                decoded = _decode_conversation(prompt_text)
                group = [
                    SimpleNamespace(
                        prompt_id=prompt_id,
                        prompt_text=decoded[0] if decoded else "",
                        categoria="",
                        bloque="",
                    )
                ]
            lead = group[0]
            success = bool(result.get("success"))
            extracts = result.get("cloro_extracts") if isinstance(result.get("cloro_extracts"), dict) else {}
            ads = extracts.get("ads") if isinstance(extracts.get("ads"), list) else []
            card_count = sum(
                len(ad.get("cards") or [])
                for ad in ads
                if isinstance(ad, dict) and isinstance(ad.get("cards"), list)
            )
            for index, member in enumerate(group):
                bucket = category_stats[member.categoria or "sin_rubro"]
                bucket["runs_ok" if success else "runs_failed"] += 1
                if success and ads:
                    bucket["runs_with_ads"] += 1
                if index == 0:
                    bucket["cards"] += card_count
            visible_text = "\n".join(item.prompt_text for item in group if item.prompt_text)
            ingest_stats: Dict[str, int] = {}
            if success and ads:
                captured_at = _parse_iso_dt(result.get("completed_at")) or _utcnow()
                source_response_id = (
                    result.get("cloro_task_id")
                    or result.get("cloro_request_id")
                    or f"{job_id}:{lead.prompt_id}:{run_index}"
                )
                if selected_engine == ENGINE_DATAFORSEO and not str(source_response_id).startswith("dfs:"):
                    source_response_id = f"dfs:{source_response_id}"
                ingest_stats = ingest_cloro_ads(
                    ads,
                    AdIngestContext(
                        prompt_text=visible_text,
                        prompt_id=lead.prompt_id,
                        country=country,
                        captured_at=captured_at,
                        run_id=job_id,
                        source_response_id=str(source_response_id),
                    ),
                    db=db,
                )
                for key, value in ingest_stats.items():
                    ingestion_totals[key] += int(value)
            charged = result.get("credits_charged")
            if isinstance(charged, (int, float)):
                credits_reported += float(charged)
            else:
                credits_complete = False
            item_cost = result.get("dfs_cost_usd")
            if isinstance(item_cost, (int, float)):
                dfs_cost_usd += float(item_cost)
            run_rows.append(
                {
                    "prompt_id": lead.prompt_id,
                    "prompt_ids": [item.prompt_id for item in group],
                    "run_index": run_index,
                    "categoria": lead.categoria if len(group) == 1 else " + ".join(
                        item.categoria for item in group if item.categoria
                    ),
                    "bloque": lead.bloque,
                    "country": country,
                    "success": success,
                    "error": result.get("error"),
                    "cloro_task_id": result.get("cloro_task_id"),
                    "cloro_request_id": result.get("cloro_request_id"),
                    "captured_at": result.get("completed_at"),
                    "ad_objects": len(ads),
                    "cards": card_count,
                    "credits_charged": charged,
                    "dfs_cost_usd": item_cost,
                    "ingestion": ingest_stats,
                }
            )
    finally:
        db.close()

    runs_ok = sum(1 for row in run_rows if row["success"])
    runs_failed = len(run_rows) - runs_ok
    runs_with_ads = sum(1 for row in run_rows if row["success"] and row["ad_objects"] > 0)
    by_category = {
        category: {
            **values,
            "fill_rate_pct": _rate(values["runs_with_ads"], values["runs_ok"]),
        }
        for category, values in sorted(category_stats.items())
    }
    credits = (
        0
        if selected_engine == ENGINE_DATAFORSEO
        else (
            int(credits_reported)
            if credits_complete
            else len(run_rows) * CAPTURE_CREDITS_PER_RUN
        )
    )
    if selected_engine == ENGINE_DATAFORSEO and dfs_cost_usd <= 0:
        dfs_cost_usd = len(run_rows) * LIVE_USD_PER_TASK
    return {
        "runs": sorted(run_rows, key=lambda row: (row["prompt_id"], row["run_index"])),
        "runs_ok": runs_ok,
        "runs_failed": runs_failed,
        "runs_with_ads": runs_with_ads,
        "fill_rate_pct": _rate(runs_with_ads, runs_ok),
        "fill_rate_by_category": by_category,
        "fill_rate_by_country": {
            country: {
                "runs_ok": runs_ok,
                "runs_failed": runs_failed,
                "runs_with_ads": runs_with_ads,
                "fill_rate_pct": _rate(runs_with_ads, runs_ok),
            }
        },
        "ads_new": ingestion_totals.get("ads_new", 0),
        "ads_known": ingestion_totals.get("ads_known", 0),
        "advertisers_new": ingestion_totals.get("advertisers_new", 0),
        "impressions_new": ingestion_totals.get("impressions_new", 0),
        "asset_errors": ingestion_totals.get("asset_errors", 0),
        "credits_consumed": credits,
        "credits_consumed_is_estimate": selected_engine == ENGINE_CLORO and not credits_complete,
        "dfs_cost_usd": round(dfs_cost_usd, 4) if selected_engine == ENGINE_DATAFORSEO else None,
        "engine": selected_engine,
        "elapsed_sec": round(time.monotonic() - started, 1),
    }


def start_capture_job(
    *,
    country_iso: str,
    repetitions: int,
    set_mode: str,
    categories: Optional[Sequence[str]] = None,
    block: Optional[str] = None,
    prompt_ids: Optional[Sequence[str]] = None,
    sample_size: Any = None,
    prompts_per_conversation: Any = None,
    engine: Any = ENGINE_CLORO,
    source: str = "admin",
    source_key: Optional[str] = None,
) -> Dict[str, Any]:
    country, repeat_count, prompts, selected_sample_size, rotation_offset, selected_engine = validate_capture_request(
        country_iso=country_iso,
        repetitions=repetitions,
        set_mode=set_mode,
        categories=categories,
        block=block,
        prompt_ids=prompt_ids,
        sample_size=sample_size,
        engine=engine,
    )
    conversation_size = _parse_prompts_per_conversation(
        prompts_per_conversation,
        engine=selected_engine,
    )
    _groups, conversation_count, task_count = _capture_shape(prompts, repeat_count, conversation_size)
    job_id = str(uuid.uuid4())
    estimated_credits = task_count * CAPTURE_CREDITS_PER_RUN if selected_engine == ENGINE_CLORO else 0
    job: Dict[str, Any] = {
        "job_id": job_id,
        "status": "queued",
        "country_iso": country,
        "engine": selected_engine,
        "source": str(source or "admin").strip().lower(),
        "source_key": str(source_key or "").strip() or None,
        "set_mode": set_mode,
        "categories": sorted({prompt.categoria for prompt in prompts}),
        "block": block,
        "prompt_ids": [prompt.prompt_id for prompt in prompts],
        "prompt_count": len(prompts),
        "prompts_per_conversation": conversation_size,
        "conversation_count": conversation_count,
        "sample_size": selected_sample_size,
        "rotation_offset": rotation_offset,
        "repetitions": repeat_count,
        "task_count": task_count,
        "estimated_credits": estimated_credits,
        "estimated_usd": round(task_count * LIVE_USD_PER_TASK, 4) if selected_engine == ENGINE_DATAFORSEO else 0.0,
        "progress": _progress_payload(task_count),
        "created_at": _utcnow().isoformat(),
        "heartbeat_at": _utcnow().isoformat(),
        "started_at": None,
        "finished_at": None,
        "error": None,
        "summary": None,
        "_ts": time.time(),
    }
    with _jobs_lock:
        _purge_old_jobs()
        _jobs[job_id] = job
    _persist(job)

    def run() -> None:
        with _jobs_lock:
            current = _jobs.get(job_id)
            if current is None:
                return
            current["status"] = "running"
            current["started_at"] = _utcnow().isoformat()
            current["heartbeat_at"] = current["started_at"]
            _persist(current)
        try:
            summary = _execute_capture_job(
                job_id=job_id,
                country=country,
                repetitions=repeat_count,
                prompts=prompts,
                engine=selected_engine,
                prompts_per_conversation=conversation_size,
            )
            with _jobs_lock:
                current = _jobs.get(job_id)
                if current is not None:
                    current["summary"] = summary
                    current["status"] = _status_for_run_tally(
                        summary["runs_ok"],
                        summary["runs_failed"],
                    )
                    current["error"] = (
                        _failed_runs_message(summary["runs_failed"])
                        if summary["runs_failed"]
                        else None
                    )
                    current["finished_at"] = _utcnow().isoformat()
                    current["_ts"] = time.time()
                    _persist(current)
        except (CloroPoolTimeout, Exception) as exc:
            logger.exception("Ad-library capture job %s failed", job_id)
            with _jobs_lock:
                current = _jobs.get(job_id)
                if current is not None:
                    current["status"] = "failed"
                    current["error"] = str(exc)
                    current["finished_at"] = _utcnow().isoformat()
                    current["_ts"] = time.time()
                    _persist(current)

    stop_heartbeat = threading.Event()

    def beat() -> None:
        while not stop_heartbeat.wait(_HEARTBEAT_INTERVAL_SEC):
            _touch_capture_heartbeat(job_id)

    threading.Thread(
        target=beat,
        daemon=True,
        name=f"admin-ad-library-hb-{job_id[:8]}",
    ).start()

    def run_and_stop() -> None:
        try:
            run()
        finally:
            stop_heartbeat.set()

    threading.Thread(
        target=run_and_stop,
        daemon=True,
        name=f"admin-ad-library-{job_id[:8]}",
    ).start()
    return _public(job)


def _record_chrome_prompt(db, country: str, *, had_ads: bool, cards: int = 0) -> Dict[str, int]:
    """Cuenta cada prompt que la extensión analizó, tenga o no ads persistidos."""
    job_id = f"chrome-prompt-{country.lower()}"
    now = _utcnow()
    row = db.get(ChatgptAdLibraryRun, job_id)
    if row is None:
        payload: Dict[str, Any] = {
            "job_id": job_id,
            "status": "completed",
            "country_iso": country,
            "engine": "chrome",
            "summary": {"runs_ok": 0, "runs_with_ads": 0, "runs_failed": 0, "cards": 0},
            "created_at": now.isoformat(),
        }
        row = ChatgptAdLibraryRun(
            job_id=job_id,
            status="completed",
            country_iso=country,
            prompt_count=0,
            data=payload,
            created_at=now,
            finished_at=now,
        )
        db.add(row)
    payload = dict(row.data or {})
    summary = dict(payload.get("summary") or {})
    summary["runs_ok"] = int(summary.get("runs_ok") or 0) + 1
    if had_ads:
        summary["runs_with_ads"] = int(summary.get("runs_with_ads") or 0) + 1
    summary["cards"] = int(summary.get("cards") or 0) + int(cards or 0)
    payload["summary"] = summary
    payload["engine"] = "chrome"
    payload["finished_at"] = now.isoformat()
    row.data = payload
    try:
        from sqlalchemy.orm.attributes import flag_modified

        flag_modified(row, "data")
    except Exception:
        pass
    row.prompt_count = int(summary["runs_ok"])
    row.status = "completed"
    row.country_iso = country
    row.finished_at = now
    db.commit()
    return {
        "prompts_analyzed": int(summary["runs_ok"]),
        "prompts_with_ads": int(summary.get("runs_with_ads") or 0),
    }


def ingest_browser_capture(
    *,
    country_iso: str,
    prompt_text: str,
    ads: Any,
    prompt_id: Optional[str] = None,
    source_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Ingesta ads capturados en chatgpt.com (extensión Chrome) a la misma biblioteca."""
    country = str(country_iso or "").strip().upper()
    if len(country) != 2 or not country.isalpha():
        raise ValueError("country_iso debe ser ISO-2")
    text = str(prompt_text or "").strip()
    if not text:
        raise ValueError("prompt_text es obligatorio")
    rows = ads if isinstance(ads, list) else []
    if len(rows) > 20:
        raise ValueError("ads no puede tener más de 20 items")
    tagged = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        copy = dict(item)
        copy.setdefault("source", "chrome")
        tagged.append(copy)
    source_response_id = str(source_id or "").strip() or str(uuid.uuid4())
    if not source_response_id.startswith("chrome:"):
        source_response_id = f"chrome:{source_response_id}"
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        stats = ingest_cloro_ads(
            tagged,
            AdIngestContext(
                prompt_text=text,
                prompt_id=(str(prompt_id).strip() or None) if prompt_id else None,
                country=country,
                captured_at=_utcnow(),
                run_id=f"chrome-{country.lower()}",
                source_response_id=source_response_id,
            ),
            db=db,
        )
        prompt_stats = _record_chrome_prompt(
            db,
            country,
            had_ads=bool(tagged),
            cards=int(stats.get("cards_seen") or 0),
        )
        return {
            "ok": True,
            "country_iso": country,
            "ad_count": len(tagged),
            "source_response_id": source_response_id,
            **stats,
            **prompt_stats,
        }
    finally:
        db.close()

