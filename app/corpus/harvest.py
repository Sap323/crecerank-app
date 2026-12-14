"""Una pasada mensual: encola, espera y guarda. No usa la cola de scans."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence

from sqlalchemy import and_, case, func, literal, or_
from sqlalchemy.orm import Session

from app.corpus.constants import (
    CLOSE_MIN_RESPONSES,
    CREDITS_BY_PROVIDER,
    HARVEST_PRIORITY,
    PROVIDERS,
    RUNS_PER_PROVIDER,
    TASK_TIMEOUT_MINUTES,
)
from app.corpus.extract import extract_empresas
from app.corpus.guard import client_scan_active, customer_credits_since
from app.corpus.models import (
    CorpusAparicion,
    CorpusCity,
    CorpusEmpresa,
    CorpusHarvest,
    CorpusPrompt,
    CorpusRanking,
    CorpusRubro,
    CorpusTask,
    CorpusTemplate,
)
from app.corpus.textutil import periodo_label
from app.corpus.window import (
    cycle_start,
    daily_credit_budget,
    in_flight_max,
    in_night_shift,
    periodo_for,
    spend_room,
)

logger = logging.getLogger(__name__)

TASK_NS = uuid.UUID("a1b2c3d4-e5f6-4789-a012-3456789abcde")
SubmitFn = Callable[[List[dict]], Dict[str, Any]]
PollFn = Callable[[str], Dict[str, Any]]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _cell(city_slug: str, rubro_slug: str) -> str:
    return f"{city_slug}|{rubro_slug}"


def unfinished_cells(session: Session, harvest_id: str) -> List[str]:
    rows = (
        session.query(CorpusPrompt.city_slug, CorpusPrompt.rubro_slug)
        .join(CorpusTask, CorpusTask.prompt_id == CorpusPrompt.id)
        .filter(CorpusTask.harvest_id == harvest_id, CorpusTask.status == "pending")
        .distinct()
        .all()
    )
    return [_cell(city, rubro) for city, rubro in rows]


def open_harvest(session: Session, periodo: str) -> CorpusHarvest:
    row = session.query(CorpusHarvest).filter(CorpusHarvest.periodo == periodo).one_or_none()
    if row is not None:
        return row
    prev = (
        session.query(CorpusHarvest)
        .filter(CorpusHarvest.periodo < periodo)
        .order_by(CorpusHarvest.periodo.desc())
        .first()
    )
    priority = unfinished_cells(session, prev.id) if prev is not None else []
    harvest = CorpusHarvest(
        id=str(uuid.uuid4()),
        periodo=periodo,
        status="running",
        credits_spent=0,
        priority_cells=priority,
    )
    session.add(harvest)
    session.flush()
    return harvest


def add_missing_tasks(session: Session, harvest: CorpusHarvest, prompts: Sequence[CorpusPrompt]) -> int:
    if not prompts:
        return 0
    prompt_ids = [prompt.id for prompt in prompts]
    existing = {
        (prompt_id, provider, run_index)
        for prompt_id, provider, run_index in session.query(
            CorpusTask.prompt_id, CorpusTask.provider, CorpusTask.run_index
        ).filter(
            CorpusTask.harvest_id == harvest.id,
            CorpusTask.prompt_id.in_(prompt_ids),
        )
    }
    tasks = []
    for prompt in prompts:
        for provider in PROVIDERS:
            for run_index in range(1, RUNS_PER_PROVIDER + 1):
                if (prompt.id, provider, run_index) in existing:
                    continue
                tasks.append(
                    CorpusTask(
                        id=str(
                            uuid.uuid5(
                                TASK_NS,
                                f"{harvest.id}|{prompt.id}|{provider}|{run_index}",
                            )
                        ),
                        harvest_id=harvest.id,
                        prompt_id=prompt.id,
                        provider=provider,
                        run_index=run_index,
                        status="pending",
                        attempts=0,
                    )
                )
    if tasks:
        session.add_all(tasks)
    return len(tasks)


def ensure_harvest(session: Session, periodo: str) -> CorpusHarvest:
    harvest = open_harvest(session, periodo)
    prompts = session.query(CorpusPrompt).all()
    add_missing_tasks(session, harvest, prompts)
    session.commit()
    return harvest


def ensure_cell(session: Session, periodo: str, city_slug: str, rubro_slug: str) -> CorpusHarvest:
    """Crea solo las tareas de una ciudad y un rubro. No arma la grilla del mes."""
    harvest = open_harvest(session, periodo)
    prompts = (
        session.query(CorpusPrompt)
        .filter(CorpusPrompt.city_slug == city_slug, CorpusPrompt.rubro_slug == rubro_slug)
        .all()
    )
    add_missing_tasks(session, harvest, prompts)
    session.commit()
    return harvest


def _priority_front(priority: Sequence[str]):
    clauses = []
    for cell in priority:
        if "|" not in cell:
            continue
        city, rubro = cell.split("|", 1)
        clauses.append(and_(CorpusCity.slug == city, CorpusRubro.slug == rubro))
    if not clauses:
        return literal(1)
    return case((or_(*clauses), 0), else_=1)


def _cells_filter(cells: Sequence[str]):
    clauses = []
    for cell in cells:
        if "|" not in cell:
            continue
        city, rubro = cell.split("|", 1)
        clauses.append(and_(CorpusPrompt.city_slug == city, CorpusPrompt.rubro_slug == rubro))
    if not clauses:
        return literal(False)
    return or_(*clauses)


def _is_response(task: CorpusTask) -> bool:
    return bool(task.status == "done" and task.success and (task.response_text or "").strip())


def _focus_prompt_id(
    session: Session,
    harvest: CorpusHarvest,
    *,
    backlog: bool,
    only_cells: Optional[Sequence[str]] = None,
) -> Optional[str]:
    """La pregunta ya empezada que está más cerca de cerrar. Si no hay, la primera del catálogo."""
    pending = (
        session.query(
            CorpusPrompt.id,
            CorpusPrompt.city_slug,
            CorpusPrompt.rubro_slug,
            CorpusCity.sort_order,
            CorpusRubro.sort_order,
            CorpusTemplate.sort_order,
        )
        .join(CorpusTask, CorpusTask.prompt_id == CorpusPrompt.id)
        .join(CorpusCity, CorpusPrompt.city_slug == CorpusCity.slug)
        .join(CorpusRubro, CorpusPrompt.rubro_slug == CorpusRubro.slug)
        .join(CorpusTemplate, CorpusPrompt.template_slug == CorpusTemplate.slug)
        .filter(
            CorpusTask.harvest_id == harvest.id,
            CorpusTask.status == "pending",
            CorpusRubro.backlog.is_(backlog),
        )
    )
    if only_cells:
        pending = pending.filter(_cells_filter(only_cells))
    rows = pending.distinct().all()
    if not rows:
        return None
    success_count = dict(
        session.query(CorpusTask.prompt_id, func.count(CorpusTask.id))
        .filter(
            CorpusTask.harvest_id == harvest.id,
            CorpusTask.prompt_id.in_([row[0] for row in rows]),
            CorpusTask.status == "done",
            CorpusTask.success.is_(True),
            func.length(CorpusTask.response_text) > 0,
        )
        .group_by(CorpusTask.prompt_id)
        .all()
    )
    priority = set(harvest.priority_cells or [])
    ranked = []
    for prompt_id, city, rubro, city_sort, rubro_sort, template_sort in rows:
        successes = int(success_count.get(prompt_id) or 0)
        if successes >= CLOSE_MIN_RESPONSES:
            continue
        front = 0 if f"{city}|{rubro}" in priority else 1
        ranked.append((-successes, front, city_sort, rubro_sort, template_sort, prompt_id))
    if not ranked:
        return None
    ranked.sort()
    return ranked[0][-1]


def select_pending(
    session: Session,
    harvest: CorpusHarvest,
    limit: int,
    *,
    backlog: bool,
    only_cells: Optional[Sequence[str]] = None,
) -> List[CorpusTask]:
    """Solo las tareas pendientes de una pregunta: la más cerca de cerrar."""
    if limit <= 0:
        return []
    prompt_id = _focus_prompt_id(session, harvest, backlog=backlog, only_cells=only_cells)
    if prompt_id is None:
        return []
    return (
        session.query(CorpusTask)
        .filter(
            CorpusTask.harvest_id == harvest.id,
            CorpusTask.prompt_id == prompt_id,
            CorpusTask.status == "pending",
        )
        .order_by(CorpusTask.provider, CorpusTask.run_index)
        .limit(limit)
        .all()
    )


def primary_still_open(session: Session, harvest_id: str) -> bool:
    row = (
        session.query(CorpusTask.id)
        .join(CorpusPrompt, CorpusTask.prompt_id == CorpusPrompt.id)
        .join(CorpusRubro, CorpusPrompt.rubro_slug == CorpusRubro.slug)
        .filter(
            CorpusTask.harvest_id == harvest_id,
            CorpusTask.status.in_(("pending", "submitted")),
            CorpusRubro.backlog.is_(False),
        )
        .first()
    )
    return row is not None


def credits_spent_since(session: Session, start: datetime) -> int:
    """Créditos de la cosecha desde el inicio del ciclo, aunque cambie el mes."""
    value = (
        session.query(func.coalesce(func.sum(CorpusTask.credits_charged), 0))
        .filter(CorpusTask.finished_at.isnot(None), CorpusTask.finished_at >= start)
        .scalar()
    )
    return int(value or 0)


def credits_spent_on_day(session: Session, harvest_id: str, moment: datetime) -> int:
    start = datetime(moment.year, moment.month, moment.day, tzinfo=timezone.utc)
    end = start + timedelta(days=1)
    value = (
        session.query(func.coalesce(func.sum(CorpusTask.credits_charged), 0))
        .filter(
            CorpusTask.harvest_id == harvest_id,
            CorpusTask.finished_at.isnot(None),
            CorpusTask.finished_at >= start,
            CorpusTask.finished_at < end,
        )
        .scalar()
    )
    return int(value or 0)


def inflight_estimate(session: Session, harvest_id: str) -> int:
    rows = (
        session.query(CorpusTask.provider)
        .filter(CorpusTask.harvest_id == harvest_id, CorpusTask.status == "submitted")
        .all()
    )
    return sum(CREDITS_BY_PROVIDER.get(provider, 16) for (provider,) in rows)


def _charge(provider: str, reported: Any, success: bool) -> int:
    if isinstance(reported, (int, float)) and not isinstance(reported, bool):
        return max(0, int(round(float(reported))))
    if success:
        return CREDITS_BY_PROVIDER.get(provider, 0)
    return 0


def _upsert_empresa(
    session: Session,
    *,
    country_iso: str,
    city_slug: str,
    nombre: str,
    nombre_norm: str,
    dominio: str,
) -> CorpusEmpresa:
    row = (
        session.query(CorpusEmpresa)
        .filter(
            CorpusEmpresa.country_iso == country_iso,
            CorpusEmpresa.city_slug == city_slug,
            CorpusEmpresa.nombre_norm == nombre_norm,
            CorpusEmpresa.dominio == (dominio or ""),
        )
        .one_or_none()
    )
    if row is not None:
        if nombre and row.nombre != nombre:
            row.nombre = nombre
        return row
    row = CorpusEmpresa(
        country_iso=country_iso,
        city_slug=city_slug,
        nombre=nombre,
        nombre_norm=nombre_norm,
        dominio=dominio or "",
    )
    session.add(row)
    session.flush()
    return row


def store_empresas(session: Session, harvest: CorpusHarvest, task: CorpusTask, prompt: CorpusPrompt) -> int:
    session.query(CorpusAparicion).filter(CorpusAparicion.task_id == task.id).delete(
        synchronize_session=False
    )
    found = extract_empresas(
        text=task.response_text or "",
        sources=task.sources if isinstance(task.sources, list) else [],
        extracts=task.cloro_extracts if isinstance(task.cloro_extracts, dict) else None,
    )
    for item in found:
        empresa = _upsert_empresa(
            session,
            country_iso=prompt.country_iso,
            city_slug=prompt.city_slug,
            nombre=item["nombre"],
            nombre_norm=item["nombre_norm"],
            dominio=item["dominio"],
        )
        session.add(
            CorpusAparicion(
                harvest_id=harvest.id,
                task_id=task.id,
                empresa_id=empresa.id,
                rubro_slug=prompt.rubro_slug,
                city_slug=prompt.city_slug,
                provider=task.provider,
                run_index=task.run_index,
                posicion=item["posicion"],
                periodo=harvest.periodo,
            )
        )
    return len(found)


def _cancel_pending(tasks: Sequence[CorpusTask]) -> None:
    now = _now()
    for task in tasks:
        if task.status != "pending":
            continue
        task.status = "done"
        task.success = False
        task.error = "omitida: la pregunta ya tiene respuestas suficientes"
        task.credits_charged = 0
        task.response_text = ""
        task.finished_at = now


def write_ranking_if_complete(session: Session, harvest: CorpusHarvest, prompt: CorpusPrompt) -> bool:
    session.flush()
    tasks = (
        session.query(CorpusTask)
        .filter(CorpusTask.harvest_id == harvest.id, CorpusTask.prompt_id == prompt.id)
        .all()
    )
    if sum(1 for task in tasks if _is_response(task)) < CLOSE_MIN_RESPONSES:
        return False
    tasks = [task for task in tasks if task.status == "done"]
    city = session.get(CorpusCity, prompt.city_slug)
    rubro = session.get(CorpusRubro, prompt.rubro_slug)
    runs = [
        {
            "provider": task.provider,
            "run_index": task.run_index,
            "success": bool(task.success),
            "text": task.response_text or "",
            "sources": task.sources or [],
            "cloro_extracts": task.cloro_extracts,
            "credits": task.credits_charged or 0,
        }
        for task in sorted(tasks, key=lambda item: (item.provider, item.run_index))
    ]
    payload = {
        "periodo": harvest.periodo,
        "periodo_label": periodo_label(harvest.periodo),
        "prompt": prompt.text,
        "country_iso": prompt.country_iso,
        "city": city.name if city else prompt.city_slug,
        "city_slug": prompt.city_slug,
        "rubro": rubro.label if rubro else prompt.rubro_slug,
        "rubro_slug": prompt.rubro_slug,
        "template_slug": prompt.template_slug,
        "runs": runs,
    }
    (
        session.query(CorpusRanking)
        .filter(
            CorpusRanking.country_iso == prompt.country_iso,
            CorpusRanking.rubro_slug == prompt.rubro_slug,
            CorpusRanking.city_slug == prompt.city_slug,
            CorpusRanking.template_slug == prompt.template_slug,
            CorpusRanking.is_latest.is_(True),
        )
        .update({CorpusRanking.is_latest: False}, synchronize_session=False)
    )
    existing = (
        session.query(CorpusRanking)
        .filter(
            CorpusRanking.country_iso == prompt.country_iso,
            CorpusRanking.rubro_slug == prompt.rubro_slug,
            CorpusRanking.city_slug == prompt.city_slug,
            CorpusRanking.template_slug == prompt.template_slug,
            CorpusRanking.periodo == harvest.periodo,
        )
        .one_or_none()
    )
    if existing is None:
        session.add(
            CorpusRanking(
                country_iso=prompt.country_iso,
                rubro_slug=prompt.rubro_slug,
                city_slug=prompt.city_slug,
                template_slug=prompt.template_slug,
                periodo=harvest.periodo,
                prompt_text=prompt.text,
                text_norm=prompt.text_norm,
                is_latest=True,
                payload=payload,
            )
        )
    else:
        existing.prompt_text = prompt.text
        existing.text_norm = prompt.text_norm
        existing.payload = payload
        existing.is_latest = True
    return True


def finish_task(
    session: Session,
    harvest: CorpusHarvest,
    task: CorpusTask,
    normalized: Dict[str, Any],
    *,
    reported_credits: Any = None,
) -> None:
    success = bool(normalized.get("success"))
    credits = _charge(task.provider, reported_credits if reported_credits is not None else normalized.get("credits_charged"), success)
    task.status = "done"
    task.success = success
    task.error = None if success else str(normalized.get("error") or "")[:2000]
    task.response_text = normalized.get("text") or ""
    task.sources = normalized.get("sources") if isinstance(normalized.get("sources"), list) else []
    task.cloro_extracts = normalized.get("cloro_extracts") if isinstance(normalized.get("cloro_extracts"), dict) else None
    task.credits_charged = credits
    task.finished_at = _now()
    harvest.credits_spent = int(harvest.credits_spent or 0) + credits
    prompt = session.get(CorpusPrompt, task.prompt_id)
    if prompt is None:
        return
    store_empresas(session, harvest, task, prompt)
    _maybe_close_prompt(session, harvest, prompt)


def _maybe_close_prompt(session: Session, harvest: CorpusHarvest, prompt: CorpusPrompt) -> bool:
    session.flush()
    tasks = (
        session.query(CorpusTask)
        .filter(CorpusTask.harvest_id == harvest.id, CorpusTask.prompt_id == prompt.id)
        .all()
    )
    if sum(1 for task in tasks if _is_response(task)) < CLOSE_MIN_RESPONSES:
        return False
    _cancel_pending(tasks)
    return write_ranking_if_complete(session, harvest, prompt)


def close_ready_prompts(session: Session, harvest: CorpusHarvest) -> int:
    """Cierra las preguntas que ya tienen respuestas suficientes, aunque el cierre anterior no se haya guardado."""
    session.flush()
    ready = (
        session.query(CorpusTask.prompt_id)
        .filter(
            CorpusTask.harvest_id == harvest.id,
            CorpusTask.status == "done",
            CorpusTask.success.is_(True),
            func.length(CorpusTask.response_text) > 0,
        )
        .group_by(CorpusTask.prompt_id)
        .having(func.count(CorpusTask.id) >= CLOSE_MIN_RESPONSES)
        .all()
    )
    already = {
        (city, rubro, template)
        for city, rubro, template in session.query(
            CorpusRanking.city_slug,
            CorpusRanking.rubro_slug,
            CorpusRanking.template_slug,
        ).filter(CorpusRanking.periodo == harvest.periodo)
    }
    still_open = {
        prompt_id
        for (prompt_id,) in session.query(CorpusTask.prompt_id)
        .filter(CorpusTask.harvest_id == harvest.id, CorpusTask.status == "pending")
        .distinct()
    }
    closed = 0
    for (prompt_id,) in ready:
        prompt = session.get(CorpusPrompt, prompt_id)
        if prompt is None:
            continue
        key = (prompt.city_slug, prompt.rubro_slug, prompt.template_slug)
        if key in already and prompt_id not in still_open:
            continue
        if _maybe_close_prompt(session, harvest, prompt):
            closed += 1
    return closed


def _default_submit(items: List[dict]) -> Dict[str, Any]:
    from app.dashboard.cloro_async import submit_async_batch_with_retry

    return submit_async_batch_with_retry(items)


def _default_poll(task_id: str) -> Dict[str, Any]:
    from app.dashboard.cloro_async import get_async_task, normalize_async_task_response

    body, _request_id = get_async_task(task_id)
    task = body.get("task") if isinstance(body.get("task"), dict) else {}
    status = (task.get("status") or "").upper()
    credits = body.get("credits") if isinstance(body.get("credits"), dict) else {}
    return {
        "terminal": status in ("COMPLETED", "FAILED"),
        "status": status,
        "body": body,
        "credits_charged": credits.get("creditsCharged"),
        "normalize": normalize_async_task_response,
    }


def _batch_item(task: CorpusTask, prompt: CorpusPrompt) -> dict:
    from app.dashboard.cloro_async import build_async_payload, provider_to_task_type

    return {
        "taskType": provider_to_task_type(task.provider),
        "priority": HARVEST_PRIORITY,
        "idempotencyKey": f"corpus:{task.id}",
        # El follow-up de anuncios es del análisis de marca. Acá el prompt es el ranking.
        "payload": build_async_payload(
            task.provider,
            prompt.text,
            prompt.country_iso,
            include_ad_followup=False,
        ),
    }


def apply_submit_response(session: Session, tasks: Sequence[CorpusTask], batch: Dict[str, Any]) -> None:
    if not batch.get("ok"):
        for task in tasks:
            task.attempts = int(task.attempts or 0) + 1
            if task.attempts >= 3:
                finish_task(
                    session,
                    session.get(CorpusHarvest, task.harvest_id),
                    task,
                    {"success": False, "error": batch.get("error") or "submit_failed", "text": "", "sources": []},
                    reported_credits=0,
                )
        return
    results = batch.get("results") if isinstance(batch.get("results"), list) else []
    for index, task in enumerate(tasks):
        entry = results[index] if index < len(results) else {}
        remote = entry.get("task") if isinstance(entry.get("task"), dict) else None
        if entry.get("success") and remote and remote.get("id"):
            task.cloro_task_id = str(remote.get("id"))
            task.status = "submitted"
            task.submitted_at = _now()
            task.error = None
            continue
        task.attempts = int(task.attempts or 0) + 1
        if task.attempts >= 3:
            finish_task(
                session,
                session.get(CorpusHarvest, task.harvest_id),
                task,
                {"success": False, "error": "submit_failed", "text": "", "sources": []},
                reported_credits=0,
            )


def poll_submitted(session: Session, harvest: CorpusHarvest, poll: PollFn) -> None:
    tasks = (
        session.query(CorpusTask)
        .filter(CorpusTask.harvest_id == harvest.id, CorpusTask.status == "submitted")
        .all()
    )
    timeout = timedelta(minutes=TASK_TIMEOUT_MINUTES)
    moment = _now()
    for task in tasks:
        submitted = task.submitted_at
        if submitted is not None and submitted.tzinfo is None:
            submitted = submitted.replace(tzinfo=timezone.utc)
        if submitted is not None and moment - submitted > timeout:
            finish_task(
                session,
                harvest,
                task,
                {"success": False, "error": "processing_timeout", "text": "", "sources": []},
                reported_credits=0,
            )
            continue
        if not task.cloro_task_id:
            continue
        try:
            polled = poll(task.cloro_task_id)
        except Exception as exc:
            logger.warning("corpus poll task=%s: %s", task.cloro_task_id, exc)
            continue
        if not polled.get("terminal"):
            continue
        prompt = session.get(CorpusPrompt, task.prompt_id)
        normalizer = polled.get("normalize")
        if normalizer is None:
            from app.dashboard.cloro_async import normalize_async_task_response

            normalizer = normalize_async_task_response
        normalized = normalizer(
            task.provider,
            prompt.text if prompt else "",
            polled.get("body") or {},
            cloro_task_id=task.cloro_task_id,
        )
        finish_task(
            session,
            harvest,
            task,
            normalized,
            reported_credits=polled.get("credits_charged"),
        )


def _scope_open(session: Session, harvest_id: str, only_cells: Optional[Sequence[str]]) -> bool:
    query = (
        session.query(CorpusTask.id)
        .join(CorpusPrompt, CorpusTask.prompt_id == CorpusPrompt.id)
        .filter(
            CorpusTask.harvest_id == harvest_id,
            CorpusTask.status.in_(("pending", "submitted")),
        )
    )
    if only_cells:
        query = query.filter(_cells_filter(only_cells))
    return query.first() is not None


def submit_pending(
    session: Session,
    harvest: CorpusHarvest,
    room: int,
    submit: SubmitFn,
    only_cells: Optional[Sequence[str]] = None,
) -> int:
    submitted = (
        session.query(CorpusTask)
        .filter(CorpusTask.harvest_id == harvest.id, CorpusTask.status == "submitted")
        .count()
    )
    slots = in_flight_max() - int(submitted)
    if slots <= 0 or room <= 0:
        return 0
    backlog = not primary_still_open(session, harvest.id)
    chosen: List[CorpusTask] = []
    left = room
    for task in select_pending(session, harvest, slots, backlog=backlog, only_cells=only_cells):
        cost = CREDITS_BY_PROVIDER.get(task.provider, 16)
        if cost > left:
            break
        chosen.append(task)
        left -= cost
    if not chosen:
        return 0
    prompts = {
        prompt.id: prompt
        for prompt in session.query(CorpusPrompt)
        .filter(CorpusPrompt.id.in_([task.prompt_id for task in chosen]))
        .all()
    }
    items = [_batch_item(task, prompts[task.prompt_id]) for task in chosen if task.prompt_id in prompts]
    if len(items) != len(chosen):
        return 0
    apply_submit_response(session, chosen, submit(items))
    return len(chosen)


def _close_if_idle(session: Session, harvest: CorpusHarvest, room: int) -> str:
    pending = (
        session.query(CorpusTask.id)
        .filter(
            CorpusTask.harvest_id == harvest.id,
            CorpusTask.status.in_(("pending", "submitted")),
        )
        .first()
    )
    if pending is None:
        harvest.status = "done"
        harvest.finished_at = _now()
        return "done"
    submitted = (
        session.query(CorpusTask.id)
        .filter(CorpusTask.harvest_id == harvest.id, CorpusTask.status == "submitted")
        .first()
    )
    if room <= 0 and submitted is None:
        harvest.status = "stopped"
        harvest.note = "piso de créditos"
        harvest.finished_at = _now()
        return "stopped"
    if room <= 0:
        return "floor_wait"
    return "working"


def harvest_tick(
    *,
    now: Optional[datetime] = None,
    submit: Optional[SubmitFn] = None,
    poll: Optional[PollFn] = None,
    scan_active: Optional[Callable[[], Optional[bool]]] = None,
    customer_credits: Optional[Callable[[datetime], Optional[float]]] = None,
    force: bool = False,
    only_cells: Optional[Sequence[str]] = None,
) -> str:
    moment = now or _now()
    if not only_cells and not in_night_shift(moment):
        return "outside"
    from app.corpus.database import corpus_session

    session = corpus_session()
    try:
        if only_cells:
            harvest = open_harvest(session, periodo_for(moment))
            session.commit()
        else:
            harvest = ensure_harvest(session, periodo_for(moment))
        if harvest.status in ("done", "stopped"):
            return harvest.status
        poll_submitted(session, harvest, poll or _default_poll)
        close_ready_prompts(session, harvest)
        if only_cells and not _scope_open(session, harvest.id, only_cells):
            session.commit()
            return "done"
        active = (scan_active or client_scan_active)()
        customer = (customer_credits or customer_credits_since)(cycle_start(moment))
        spent_today = credits_spent_on_day(session, harvest.id, moment)
        inflight = inflight_estimate(session, harvest.id)
        cycle_spent = credits_spent_since(session, cycle_start(moment))
        day_budget = daily_credit_budget(moment, cycle_spent, customer)
        if not only_cells and spent_today + inflight >= day_budget:
            session.commit()
            return "day_done" if inflight == 0 else "working"
        room = spend_room(
            credits_spent=cycle_spent + inflight,
            customer_credits=customer,
            now=moment,
        )
        if not only_cells:
            room = min(room, max(0, day_budget - spent_today - inflight))
        if active is not False:
            if only_cells:
                session.commit()
                return "paused"
            outcome = _close_if_idle(session, harvest, room)
            session.commit()
            return "paused" if outcome == "working" else outcome
        if room > 0:
            submit_pending(session, harvest, room, submit or _default_submit, only_cells=only_cells)
        if only_cells:
            session.commit()
            return "done" if not _scope_open(session, harvest.id, only_cells) else "working"
        outcome = _close_if_idle(session, harvest, room)
        session.commit()
        return outcome
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
