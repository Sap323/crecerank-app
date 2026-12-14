"""Semilla del catálogo y emparejamiento de palabras clave con un rubro."""

from __future__ import annotations

import uuid
from typing import Iterable, Optional, Sequence

from sqlalchemy.orm import Session

from app.corpus.catalog_data import FRAME_TEMPLATES, frame_for, rubro_rows
from app.corpus.constants import CITIES, TEMPLATES
from app.corpus.models import CorpusCity, CorpusPrompt, CorpusRubro, CorpusTemplate
from app.corpus.textutil import normalize_match, normalize_prompt, render_prompt, slugify

PROMPT_NS = uuid.UUID("6f1c0a4e-7b2d-4c1a-9e55-0a1b2c3d4e5f")


def active_city_slugs() -> set[str]:
    return {slug for slug, _name, _country, _sort in CITIES}


def prompt_text(label: str, template_slug: str, city: str) -> str:
    template = FRAME_TEMPLATES[frame_for(label)][template_slug]
    return render_prompt(template, label, city)


def seed_catalog(session: Session) -> int:
    for slug, name, country, sort_order in CITIES:
        row = session.get(CorpusCity, slug)
        if row is None:
            session.add(
                CorpusCity(slug=slug, name=name, country_iso=country, sort_order=sort_order)
            )
        else:
            row.name = name
            row.country_iso = country
            row.sort_order = sort_order
    for i, (slug, template) in enumerate(TEMPLATES):
        row = session.get(CorpusTemplate, slug)
        if row is None:
            session.add(CorpusTemplate(slug=slug, text_template=template, sort_order=i))
        else:
            row.text_template = template
            row.sort_order = i
    for spec in rubro_rows():
        slug = slugify(spec["label"])
        row = session.get(CorpusRubro, slug)
        aliases = list(spec["aliases"])
        if row is None:
            session.add(
                CorpusRubro(
                    slug=slug,
                    label=spec["label"],
                    group_name=spec["group"],
                    sort_order=spec["sort_order"],
                    backlog=spec["backlog"],
                    aliases=aliases,
                )
            )
        else:
            row.label = spec["label"]
            row.group_name = spec["group"]
            row.sort_order = spec["sort_order"]
            row.backlog = spec["backlog"]
            row.aliases = aliases
    session.flush()
    _drop_retired_cities(session)
    cities = (
        session.query(CorpusCity)
        .filter(CorpusCity.slug.in_(active_city_slugs()))
        .all()
    )
    rubros = session.query(CorpusRubro).all()
    templates = session.query(CorpusTemplate).all()
    n = 0
    for city in cities:
        for rubro in rubros:
            for template in templates:
                text = prompt_text(rubro.label, template.slug, city.name)
                pid = str(
                    uuid.uuid5(PROMPT_NS, f"{city.slug}|{rubro.slug}|{template.slug}")
                )
                row = session.get(CorpusPrompt, pid)
                if row is None:
                    session.add(
                        CorpusPrompt(
                            id=pid,
                            city_slug=city.slug,
                            rubro_slug=rubro.slug,
                            template_slug=template.slug,
                            country_iso=city.country_iso,
                            text=text,
                            text_norm=normalize_prompt(text),
                        )
                    )
                    n += 1
                else:
                    if row.text != text:
                        _discard_stale_answers(session, row)
                    row.text = text
                    row.text_norm = normalize_prompt(text)
                    row.country_iso = city.country_iso
    session.commit()
    return n


def _discard_stale_answers(session: Session, prompt: CorpusPrompt) -> None:
    """La pregunta cambió: las respuestas viejas no sirven para la nueva."""
    from app.corpus.models import CorpusAparicion, CorpusRanking, CorpusTask

    task_ids = [
        row[0]
        for row in session.query(CorpusTask.id).filter(CorpusTask.prompt_id == prompt.id)
    ]
    if task_ids:
        session.query(CorpusAparicion).filter(CorpusAparicion.task_id.in_(task_ids)).delete(
            synchronize_session=False
        )
        session.query(CorpusTask).filter(CorpusTask.id.in_(task_ids)).update(
            {
                CorpusTask.status: "pending",
                CorpusTask.success: None,
                CorpusTask.error: None,
                CorpusTask.response_text: None,
                CorpusTask.sources: None,
                CorpusTask.cloro_extracts: None,
                CorpusTask.credits_charged: 0,
                CorpusTask.finished_at: None,
                CorpusTask.submitted_at: None,
                CorpusTask.cloro_task_id: None,
                CorpusTask.attempts: 0,
            },
            synchronize_session=False,
        )
    session.query(CorpusRanking).filter(
        CorpusRanking.country_iso == prompt.country_iso,
        CorpusRanking.rubro_slug == prompt.rubro_slug,
        CorpusRanking.city_slug == prompt.city_slug,
        CorpusRanking.template_slug == prompt.template_slug,
    ).delete(synchronize_session=False)
    session.flush()


def _drop_retired_cities(session: Session) -> None:
    """Saca ciudades que ya no están en el catálogo si ninguna tarea las usó.

    Los prompts se borran y se confirman antes que la ciudad: si no, Postgres
    rechaza el delete de la ciudad porque la clave foránea sigue apuntando.
    """
    from app.corpus.models import CorpusTask

    active = active_city_slugs()
    retired = (
        session.query(CorpusCity).filter(CorpusCity.slug.notin_(active)).all()
    )
    for city in retired:
        prompt_ids = [
            row[0]
            for row in session.query(CorpusPrompt.id).filter(CorpusPrompt.city_slug == city.slug)
        ]
        used = set()
        if prompt_ids:
            used = {
                row[0]
                for row in session.query(CorpusTask.prompt_id)
                .filter(CorpusTask.prompt_id.in_(prompt_ids))
                .distinct()
            }
            unused = [pid for pid in prompt_ids if pid not in used]
            if unused:
                session.query(CorpusPrompt).filter(CorpusPrompt.id.in_(unused)).delete(
                    synchronize_session=False
                )
                session.flush()
        if not used:
            session.delete(city)
            session.flush()
    session.expire_all()


def match_rubro(keywords: Sequence[str], rubros: Iterable[CorpusRubro]) -> Optional[CorpusRubro]:
    """El rubro cuyo alias encaja mejor con las palabras clave de la marca."""
    needles = [normalize_match(k) for k in keywords if normalize_match(k)]
    if not needles:
        return None
    best: Optional[CorpusRubro] = None
    best_score = 0
    for rubro in rubros:
        aliases = rubro.aliases if isinstance(rubro.aliases, list) else []
        score = 0
        for alias in aliases:
            norm = normalize_match(str(alias))
            if len(norm) < 4:
                continue
            for needle in needles:
                if needle == norm:
                    score = max(score, 100 + len(norm))
                elif len(needle) >= 5 and (needle in norm or norm in needle):
                    score = max(score, 50 + min(len(needle), len(norm)))
        if score > best_score or (
            score == best_score and score > 0 and best is not None and rubro.sort_order < best.sort_order
        ):
            best = rubro
            best_score = score
    return best if best_score > 0 else None


def primary_rubro_count() -> int:
    return sum(1 for row in rubro_rows() if not row["backlog"])


def credits_per_rubro(cities: int = 9, templates: int = 3, credits_per_prompt: int = 32) -> int:
    return cities * templates * credits_per_prompt
