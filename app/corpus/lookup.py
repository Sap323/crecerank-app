"""Lectura del último mes medido. Un fallo deja la prueba en el análisis en vivo."""

from __future__ import annotations

import logging
from typing import Optional, Sequence

from sqlalchemy.orm import Session

from app.corpus.catalog import match_rubro
from app.corpus.database import corpus_available, corpus_session
from app.corpus.models import CorpusCity, CorpusRanking, CorpusRubro, CorpusTemplate
from app.corpus.textutil import normalize_prompt, periodo_label

logger = logging.getLogger(__name__)

_COUNTRIES = {"ES", "MX", "UY"}


def lookup_latest_prompt(country: str, text: str) -> Optional[dict]:
    if not corpus_available():
        return None
    code = (country or "").strip().upper()[:2]
    norm = normalize_prompt(text)
    if not code or not norm:
        return None
    session = None
    try:
        session = corpus_session()
        row = (
            session.query(CorpusRanking)
            .filter(
                CorpusRanking.country_iso == code,
                CorpusRanking.text_norm == norm,
                CorpusRanking.is_latest.is_(True),
            )
            .first()
        )
        if row is None or not isinstance(row.payload, dict):
            return None
        payload = dict(row.payload)
        payload["periodo"] = row.periodo
        payload.setdefault("periodo_label", periodo_label(row.periodo))
        return payload
    except Exception:
        logger.warning("corpus: la lectura del ranking falló", exc_info=True)
        return None
    finally:
        if session is not None:
            session.close()


def _ordered_prompts(session: Session, country: str, rubro_slug: str) -> list:
    cities = {row.slug: row for row in session.query(CorpusCity).all()}
    templates = {row.slug: row for row in session.query(CorpusTemplate).all()}
    rows = (
        session.query(CorpusRanking)
        .filter(
            CorpusRanking.country_iso == country,
            CorpusRanking.rubro_slug == rubro_slug,
            CorpusRanking.is_latest.is_(True),
        )
        .all()
    )

    def sort_key(row: CorpusRanking):
        city = cities.get(row.city_slug)
        template = templates.get(row.template_slug)
        return (
            city.sort_order if city is not None else 99,
            template.sort_order if template is not None else 99,
        )

    out = []
    for row in sorted(rows, key=sort_key):
        city = cities.get(row.city_slug)
        out.append(
            {
                "text": row.prompt_text,
                "city": city.name if city is not None else row.city_slug,
                "city_slug": row.city_slug,
                "template": row.template_slug,
                "periodo": row.periodo,
                "periodo_label": periodo_label(row.periodo),
                "rubro": (row.payload or {}).get("rubro") if isinstance(row.payload, dict) else row.rubro_slug,
            }
        )
    return out


def suggestions_for_keywords(country: str, keywords: Sequence[str]) -> dict:
    code = (country or "").strip().upper()[:2]
    empty = {"ready": False, "rubro": None, "prompts": []}
    if code not in _COUNTRIES or not corpus_available():
        return empty
    session = None
    try:
        session = corpus_session()
        rubros = session.query(CorpusRubro).filter(CorpusRubro.backlog.is_(False)).all()
        rubro = match_rubro(keywords, rubros)
        if rubro is None:
            return empty
        prompts = _ordered_prompts(session, code, rubro.slug)
        return {"ready": bool(prompts), "rubro": rubro.label, "prompts": prompts}
    except Exception:
        logger.warning("corpus: no se pudieron ofrecer prompts", exc_info=True)
        return empty
    finally:
        if session is not None:
            session.close()
