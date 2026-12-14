"""Resumen y CSV del corpus para el panel de testing. No corre en el request de un cliente."""

from __future__ import annotations

import csv
import io
import logging
from typing import Iterator

from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.corpus.database import corpus_available, corpus_session
from app.corpus.models import (
    CorpusAparicion,
    CorpusCity,
    CorpusEmpresa,
    CorpusHarvest,
    CorpusPrompt,
    CorpusRanking,
    CorpusRubro,
    CorpusTask,
)

logger = logging.getLogger(__name__)

APARICION_FIELDS = [
    "periodo",
    "pais",
    "ciudad",
    "rubro",
    "prompt",
    "proveedor",
    "corrida",
    "posicion",
    "empresa",
    "dominio",
]
RESPUESTA_FIELDS = [
    "periodo",
    "pais",
    "ciudad",
    "rubro",
    "plantilla",
    "prompt",
    "proveedor",
    "corrida",
    "estado",
    "exito",
    "creditos",
    "texto",
]


def _relax(session: Session) -> None:
    bind = session.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        session.execute(text("SELECT set_config('statement_timeout', '60000', true)"))


def _filters(country: str | None, city: str | None, rubro: str | None) -> dict:
    return {
        "country": (country or "").upper() or None,
        "city": city or None,
        "rubro": rubro or None,
    }


def summary_for(
    session: Session,
    periodo: str | None = None,
    country: str | None = None,
    city: str | None = None,
    rubro: str | None = None,
) -> dict:
    _relax(session)
    harvests = (
        session.query(CorpusHarvest).order_by(CorpusHarvest.periodo.desc()).all()
    )
    periodos = [row.periodo for row in harvests]
    chosen = periodo if periodo in periodos else (periodos[0] if periodos else None)
    from app.corpus.catalog import active_city_slugs

    active = active_city_slugs()
    cities = [
        row
        for row in session.query(CorpusCity).order_by(CorpusCity.sort_order.asc()).all()
        if row.slug in active
    ]
    rubros = session.query(CorpusRubro).order_by(CorpusRubro.sort_order.asc()).all()
    base = {
        "available": True,
        "periodos": periodos,
        "periodo": chosen,
        "filters": _filters(country, city, rubro),
        "cities": [
            {"slug": row.slug, "name": row.name, "country": row.country_iso}
            for row in cities
        ],
        "rubros": [
            {"slug": row.slug, "label": row.label, "backlog": bool(row.backlog)}
            for row in rubros
        ],
    }
    if chosen is None:
        return {**base, "harvest": None, "by_city": [], "by_provider": [], "top_empresas": [], "closed_prompts": []}

    harvest = next(row for row in harvests if row.periodo == chosen)
    status_rows = (
        session.query(CorpusTask.status, func.count(CorpusTask.id))
        .filter(CorpusTask.harvest_id == harvest.id)
        .group_by(CorpusTask.status)
        .all()
    )
    by_status = {status: count for status, count in status_rows}
    failed = (
        session.query(func.count(CorpusTask.id))
        .filter(
            CorpusTask.harvest_id == harvest.id,
            CorpusTask.status == "done",
            CorpusTask.success.is_(False),
        )
        .scalar()
        or 0
    )
    country_iso = (country or "").upper() or None
    city_slug = city or None
    rubro_slug = rubro or None
    closed_q = session.query(CorpusRanking.city_slug, func.count(CorpusRanking.id)).filter(
        CorpusRanking.periodo == chosen
    )
    if country_iso:
        closed_q = closed_q.filter(CorpusRanking.country_iso == country_iso)
    if rubro_slug:
        closed_q = closed_q.filter(CorpusRanking.rubro_slug == rubro_slug)
    closed_by_city = {slug: int(count or 0) for slug, count in closed_q.group_by(CorpusRanking.city_slug).all()}
    prompts_closed = closed_by_city.get(city_slug, 0) if city_slug else sum(closed_by_city.values())

    city_q = (
        session.query(
            CorpusCity.slug,
            CorpusCity.name,
            CorpusCity.country_iso,
            func.count(func.distinct(CorpusAparicion.empresa_id)),
            func.count(CorpusAparicion.id),
        )
        .join(CorpusAparicion, CorpusAparicion.city_slug == CorpusCity.slug)
        .filter(CorpusAparicion.harvest_id == harvest.id)
    )
    if country_iso:
        city_q = city_q.filter(CorpusCity.country_iso == country_iso)
    if rubro_slug:
        city_q = city_q.filter(CorpusAparicion.rubro_slug == rubro_slug)
    by_city = [
        {
            "slug": slug,
            "name": name,
            "country": country_code,
            "empresas": int(empresas or 0),
            "apariciones": int(apariciones or 0),
            "prompts_closed": closed_by_city.get(slug, 0),
        }
        for slug, name, country_code, empresas, apariciones in city_q.group_by(
            CorpusCity.slug, CorpusCity.name, CorpusCity.country_iso, CorpusCity.sort_order
        ).order_by(CorpusCity.sort_order.asc())
    ]
    present = {row["slug"] for row in by_city}
    for row in cities:
        if row.slug in present or not closed_by_city.get(row.slug):
            continue
        if country_iso and row.country_iso != country_iso:
            continue
        by_city.append(
            {
                "slug": row.slug,
                "name": row.name,
                "country": row.country_iso,
                "empresas": 0,
                "apariciones": 0,
                "prompts_closed": closed_by_city[row.slug],
            }
        )
    order = {row.slug: row.sort_order for row in cities}
    by_city.sort(key=lambda item: order.get(item["slug"], 0))
    closed_prompts = []
    if city_slug:
        prompt_q = (
            session.query(CorpusRanking.prompt_text, CorpusRubro.label, CorpusRanking.template_slug)
            .join(CorpusRubro, CorpusRubro.slug == CorpusRanking.rubro_slug)
            .filter(CorpusRanking.periodo == chosen, CorpusRanking.city_slug == city_slug)
            .order_by(CorpusRubro.sort_order.asc(), CorpusRanking.template_slug.asc(), CorpusRanking.prompt_text.asc())
        )
        if country_iso:
            prompt_q = prompt_q.filter(CorpusRanking.country_iso == country_iso)
        if rubro_slug:
            prompt_q = prompt_q.filter(CorpusRanking.rubro_slug == rubro_slug)
        closed_prompts = [
            {"text": text, "rubro": label, "template": template}
            for text, label, template in prompt_q.all()
        ]

    provider_q = (
        session.query(
            CorpusTask.provider,
            func.count(CorpusTask.id),
            func.coalesce(func.sum(CorpusTask.credits_charged), 0),
        )
        .join(CorpusPrompt, CorpusPrompt.id == CorpusTask.prompt_id)
        .filter(CorpusTask.harvest_id == harvest.id, CorpusTask.status == "done")
    )
    if country_iso:
        provider_q = provider_q.filter(CorpusPrompt.country_iso == country_iso)
    if city_slug:
        provider_q = provider_q.filter(CorpusPrompt.city_slug == city_slug)
    if rubro_slug:
        provider_q = provider_q.filter(CorpusPrompt.rubro_slug == rubro_slug)
    by_provider = [
        {"provider": provider, "tasks": int(tasks or 0), "credits": int(credits or 0)}
        for provider, tasks, credits in provider_q.group_by(CorpusTask.provider).order_by(
            CorpusTask.provider.asc()
        )
    ]

    top_q = (
        session.query(
            CorpusEmpresa.nombre,
            CorpusEmpresa.dominio,
            CorpusCity.name,
            CorpusRubro.label,
            func.count(CorpusAparicion.id),
            func.min(CorpusAparicion.posicion),
        )
        .join(CorpusAparicion, CorpusAparicion.empresa_id == CorpusEmpresa.id)
        .join(CorpusCity, CorpusCity.slug == CorpusAparicion.city_slug)
        .join(CorpusRubro, CorpusRubro.slug == CorpusAparicion.rubro_slug)
        .filter(CorpusAparicion.harvest_id == harvest.id)
    )
    if country_iso:
        top_q = top_q.filter(CorpusCity.country_iso == country_iso)
    if city_slug:
        top_q = top_q.filter(CorpusAparicion.city_slug == city_slug)
    if rubro_slug:
        top_q = top_q.filter(CorpusAparicion.rubro_slug == rubro_slug)
    top_empresas = [
        {
            "nombre": nombre,
            "dominio": dominio,
            "ciudad": city_name,
            "rubro": rubro_label,
            "apariciones": int(apariciones or 0),
            "mejor_posicion": int(posicion or 0),
        }
        for nombre, dominio, city_name, rubro_label, apariciones, posicion in top_q.group_by(
            CorpusEmpresa.id,
            CorpusEmpresa.nombre,
            CorpusEmpresa.dominio,
            CorpusCity.name,
            CorpusRubro.label,
        )
        .order_by(func.count(CorpusAparicion.id).desc(), func.min(CorpusAparicion.posicion).asc())
        .limit(40)
    ]
    total = sum(by_status.values())
    return {
        **base,
        "harvest": {
            "periodo": harvest.periodo,
            "status": harvest.status,
            "live": _harvest_live(session),
            "credits_spent": int(harvest.credits_spent or 0),
            "tasks_total": total,
            "tasks_done": int(by_status.get("done", 0)),
            "tasks_pending": int(by_status.get("pending", 0)),
            "tasks_submitted": int(by_status.get("submitted", 0)),
            "tasks_failed": int(failed),
            "prompts_closed": int(prompts_closed),
            "note": harvest.note,
        },
        "by_city": by_city,
        "by_provider": by_provider,
        "top_empresas": top_empresas,
        "closed_prompts": closed_prompts,
    }


def _harvest_live(session) -> bool:
    from app.corpus.manual import worker_lock_held

    try:
        return bool(worker_lock_held(session))
    except Exception:
        logger.exception("corpus no pudo leer si la cosecha está en vivo")
        return False


def _empty_summary() -> dict:
    return {
        "available": False,
        "periodos": [],
        "periodo": None,
        "harvest": None,
        "cities": [],
        "rubros": [],
        "by_city": [],
        "by_provider": [],
        "top_empresas": [],
        "closed_prompts": [],
    }


def _with_manual(data: dict) -> dict:
    from app.corpus.manual import manual_view

    merged = dict(data)
    merged["manual"] = manual_view()
    return merged


def corpus_summary(
    periodo: str | None = None,
    country: str | None = None,
    city: str | None = None,
    rubro: str | None = None,
) -> dict:
    if not corpus_available():
        return _with_manual(_empty_summary())
    session = corpus_session()
    try:
        data = summary_for(session, periodo, country, city, rubro)
    except Exception:
        logger.exception("corpus summary falló")
        return _with_manual(_empty_summary())
    finally:
        session.close()
    return _with_manual(data)


def _apply_export_filters(query, country: str | None, city: str | None, rubro: str | None):
    if country:
        query = query.filter(CorpusCity.country_iso == country.upper())
    if city:
        query = query.filter(CorpusAparicion.city_slug == city)
    if rubro:
        query = query.filter(CorpusAparicion.rubro_slug == rubro)
    return query


def iter_apariciones(
    session: Session,
    periodo: str,
    country: str | None = None,
    city: str | None = None,
    rubro: str | None = None,
) -> Iterator[dict]:
    harvest = session.query(CorpusHarvest).filter(CorpusHarvest.periodo == periodo).one_or_none()
    if harvest is None:
        return
    query = (
        session.query(
            CorpusAparicion.periodo,
            CorpusCity.country_iso,
            CorpusCity.name,
            CorpusRubro.label,
            CorpusPrompt.text,
            CorpusAparicion.provider,
            CorpusAparicion.run_index,
            CorpusAparicion.posicion,
            CorpusEmpresa.nombre,
            CorpusEmpresa.dominio,
        )
        .join(CorpusEmpresa, CorpusEmpresa.id == CorpusAparicion.empresa_id)
        .join(CorpusCity, CorpusCity.slug == CorpusAparicion.city_slug)
        .join(CorpusRubro, CorpusRubro.slug == CorpusAparicion.rubro_slug)
        .join(CorpusTask, CorpusTask.id == CorpusAparicion.task_id)
        .join(CorpusPrompt, CorpusPrompt.id == CorpusTask.prompt_id)
        .filter(CorpusAparicion.harvest_id == harvest.id)
        .order_by(CorpusCity.sort_order.asc(), CorpusRubro.sort_order.asc(), CorpusAparicion.posicion.asc())
    )
    query = _apply_export_filters(query, country, city, rubro)
    for row in query.yield_per(300):
        yield {
            "periodo": row[0],
            "pais": row[1],
            "ciudad": row[2],
            "rubro": row[3],
            "prompt": row[4],
            "proveedor": row[5],
            "corrida": row[6],
            "posicion": row[7],
            "empresa": row[8],
            "dominio": row[9],
        }


def iter_respuestas(
    session: Session,
    periodo: str,
    country: str | None = None,
    city: str | None = None,
    rubro: str | None = None,
) -> Iterator[dict]:
    harvest = session.query(CorpusHarvest).filter(CorpusHarvest.periodo == periodo).one_or_none()
    if harvest is None:
        return
    query = (
        session.query(
            CorpusPrompt.country_iso,
            CorpusCity.name,
            CorpusRubro.label,
            CorpusPrompt.template_slug,
            CorpusPrompt.text,
            CorpusTask.provider,
            CorpusTask.run_index,
            CorpusTask.status,
            CorpusTask.success,
            CorpusTask.credits_charged,
            CorpusTask.response_text,
        )
        .join(CorpusPrompt, CorpusPrompt.id == CorpusTask.prompt_id)
        .join(CorpusCity, CorpusCity.slug == CorpusPrompt.city_slug)
        .join(CorpusRubro, CorpusRubro.slug == CorpusPrompt.rubro_slug)
        .filter(CorpusTask.harvest_id == harvest.id, CorpusTask.status == "done")
        .order_by(CorpusCity.sort_order.asc(), CorpusRubro.sort_order.asc(), CorpusTask.provider.asc())
    )
    if country:
        query = query.filter(CorpusPrompt.country_iso == country.upper())
    if city:
        query = query.filter(CorpusPrompt.city_slug == city)
    if rubro:
        query = query.filter(CorpusPrompt.rubro_slug == rubro)
    for row in query.yield_per(200):
        yield {
            "periodo": periodo,
            "pais": row[0],
            "ciudad": row[1],
            "rubro": row[2],
            "plantilla": row[3],
            "prompt": row[4],
            "proveedor": row[5],
            "corrida": row[6],
            "estado": row[7],
            "exito": "" if row[8] is None else ("si" if row[8] else "no"),
            "creditos": row[9] or 0,
            "texto": row[10] or "",
        }


def csv_chunks(fieldnames: list[str], rows: Iterator[dict]) -> Iterator[bytes]:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    yield ("\ufeff" + buffer.getvalue()).encode("utf-8")
    buffer.seek(0)
    buffer.truncate(0)
    pending = False
    for index, row in enumerate(rows, start=1):
        writer.writerow({key: row.get(key, "") for key in fieldnames})
        pending = True
        if index % 200 == 0:
            yield buffer.getvalue().encode("utf-8")
            buffer.seek(0)
            buffer.truncate(0)
            pending = False
    if pending:
        yield buffer.getvalue().encode("utf-8")


def open_export(kind: str, periodo: str, country: str | None, city: str | None, rubro: str | None):
    """Devuelve (fieldnames, rows, close) o None si el corpus no está."""
    if not corpus_available():
        return None
    session = corpus_session()
    try:
        _relax(session)
    except Exception:
        session.close()
        raise
    if kind == "apariciones":
        rows = iter_apariciones(session, periodo, country, city, rubro)
        fields = APARICION_FIELDS
    else:
        rows = iter_respuestas(session, periodo, country, city, rubro)
        fields = RESPUESTA_FIELDS

    def close() -> None:
        session.close()

    return fields, rows, close
