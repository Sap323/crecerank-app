"""Consultas admin deterministas para explorar y exportar la ad library."""
from __future__ import annotations

import csv
import io
import json
import logging
import re
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.auth import models as auth_models  # noqa: F401
from app.setup import models as setup_models  # noqa: F401
from app.billing import models as billing_models  # noqa: F401
from app.dashboard.chatgpt_ad_library import (
    JUNK_AD_TITLES,
    JUNK_DESTINATION_HOSTS,
    brand_name_from_host,
)
from app.dashboard.models import (
    ChatgptAd,
    ChatgptAdAdvertiser,
    ChatgptAdAsset,
    ChatgptAdImpression,
    ChatgptAdLibraryRun,
    ChatgptAdSeedPrompt,
)

logger = logging.getLogger(__name__)

# Último visto primero; si empatan (reingesta manual), el que entró después.
LIBRARY_ADS_RECENCY_ORDER = (
    ChatgptAd.last_seen_at.desc(),
    ChatgptAd.first_seen_at.desc(),
    ChatgptAd.id.desc(),
)


def _iso(value: Any) -> Optional[str]:
    return value.isoformat() if isinstance(value, datetime) else None


def _text_key(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip()).casefold()


def _junk_destination_hosts() -> List[str]:
    return sorted({host.removeprefix("www.") for host in JUNK_DESTINATION_HOSTS})


def _junk_creative_clause():
    junk_hosts = _junk_destination_hosts()
    return or_(
        func.lower(ChatgptAd.title).in_(sorted(JUNK_AD_TITLES)),
        ChatgptAdAdvertiser.domain.in_(junk_hosts),
        ChatgptAd.dest_url_normalized.ilike("%w3.org%"),
        ChatgptAd.dest_url_normalized.ilike("%schema.org%"),
        ChatgptAd.dest_url_raw_sample.ilike("%w3.org%"),
        ChatgptAd.dest_url_raw_sample.ilike("%schema.org%"),
    )


def purge_junk_library_ads(db: Session) -> int:
    """Borra creativos cuyo destino es un xmlns SVG u otro host basura, y recuenta marcas."""
    rows = (
        db.query(ChatgptAd)
        .join(ChatgptAdAdvertiser, ChatgptAd.advertiser_id == ChatgptAdAdvertiser.id)
        .filter(_junk_creative_clause())
        .all()
    )
    if not rows:
        return 0
    ids = [ad.id for ad in rows]
    db.query(ChatgptAdImpression).filter(ChatgptAdImpression.ad_id.in_(ids)).delete(
        synchronize_session=False
    )
    db.query(ChatgptAd).filter(ChatgptAd.id.in_(ids)).delete(synchronize_session=False)
    leftover = (
        db.query(ChatgptAdAdvertiser)
        .outerjoin(ChatgptAd, ChatgptAd.advertiser_id == ChatgptAdAdvertiser.id)
        .filter(ChatgptAd.id.is_(None))
        .all()
    )
    for advertiser in leftover:
        db.delete(advertiser)
    remaining = db.query(ChatgptAdAdvertiser).all()
    for advertiser in remaining:
        advertiser.ads_count = (
            db.query(func.count(ChatgptAd.id))
            .filter(ChatgptAd.advertiser_id == advertiser.id)
            .scalar()
            or 0
        )
    db.commit()
    return len(ids)


def _matching_impression_exists(
    *,
    country: Optional[str],
    block: Optional[str],
    rendered: Optional[bool],
    date_from: Optional[datetime],
    date_to: Optional[datetime],
):
    impression = aliased(ChatgptAdImpression)
    conditions = [impression.ad_id == ChatgptAd.id]
    if country:
        conditions.append(impression.country == country)
    if rendered is not None:
        conditions.append(impression.rendered.is_(rendered))
    if date_from:
        conditions.append(impression.captured_at >= date_from)
    if date_to:
        conditions.append(impression.captured_at <= date_to)
    if block:
        prompt = aliased(ChatgptAdSeedPrompt)
        prompt_conditions = [prompt.prompt_id == impression.prompt_id]
        if block:
            prompt_conditions.append(prompt.bloque == block)
        conditions.append(select(1).select_from(prompt).where(and_(*prompt_conditions)).exists())
    return select(1).select_from(impression).where(and_(*conditions)).exists()


def _apply_ad_filters(
    query,
    *,
    search: str = "",
    advertiser_id: str = "",
    country: str = "",
    category: str = "",
    block: str = "",
    rendered: Optional[bool] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
):
    search = str(search or "").strip()
    advertiser_id = str(advertiser_id or "").strip()
    country = str(country or "").strip().upper()
    category = str(category or "").strip()
    block = str(block or "").strip().lower()
    if advertiser_id:
        query = query.filter(ChatgptAd.advertiser_id == advertiser_id)
    query = query.filter(~_junk_creative_clause())
    query = query.filter(ChatgptAd.image_asset_id.isnot(None))
    if category:
        query = query.filter(func.lower(ChatgptAd.category) == category.casefold())
    if search:
        like = f"%{search}%"
        query = query.filter(
            or_(
                ChatgptAd.title.ilike(like),
                ChatgptAd.body.ilike(like),
                ChatgptAd.dest_url_normalized.ilike(like),
                ChatgptAdAdvertiser.name.ilike(like),
                ChatgptAdAdvertiser.domain.ilike(like),
            )
        )
    if country or block or rendered is not None or date_from or date_to:
        query = query.filter(
            _matching_impression_exists(
                country=country or None,
                block=block or None,
                rendered=rendered,
                date_from=date_from,
                date_to=date_to,
            )
        )
    return query


def _ad_row(
    ad: ChatgptAd,
    advertiser: ChatgptAdAdvertiser,
    preview_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    context = preview_context or {}
    return {
        "id": ad.id,
        "fingerprint": ad.fingerprint,
        "title": ad.title,
        "body": ad.body,
        "category": ad.category,
        "dest_url_normalized": ad.dest_url_normalized,
        "dest_url_raw_sample": ad.dest_url_raw_sample,
        "image_asset_id": ad.image_asset_id,
        "image_sha256": ad.image_sha256,
        "countries": sorted(ad.countries or []),
        "first_seen_at": _iso(ad.first_seen_at),
        "last_seen_at": _iso(ad.last_seen_at),
        "impressions_total": ad.impressions_total,
        "impressions_rendered": ad.impressions_rendered,
        "prompts_seen_count": ad.prompts_seen_count,
        "status": ad.status,
        "preview_category": ad.category,
        "preview_prompt_id": context.get("prompt_id"),
        "preview_prompt_text": context.get("prompt_text"),
        "advertiser": {
            "id": advertiser.id,
            "name": advertiser.name,
            "domain": advertiser.domain,
            "favicon_asset_id": advertiser.favicon_asset_id,
            "countries": sorted(advertiser.countries or []),
        },
    }


def _preview_context_by_ad(db: Session, ad_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    if not ad_ids:
        return {}
    rows = (
        db.query(ChatgptAdImpression, ChatgptAdSeedPrompt)
        .outerjoin(
            ChatgptAdSeedPrompt,
            ChatgptAdSeedPrompt.prompt_id == ChatgptAdImpression.prompt_id,
        )
        .filter(ChatgptAdImpression.ad_id.in_(ad_ids))
        .order_by(
            ChatgptAdImpression.ad_id,
            ChatgptAdImpression.captured_at.desc(),
            ChatgptAdImpression.id,
        )
        .all()
    )
    contexts: Dict[str, Dict[str, Any]] = {}
    for impression, prompt in rows:
        contexts.setdefault(
            impression.ad_id,
            {
                "category": prompt.categoria if prompt else None,
                "prompt_id": impression.prompt_id,
                "prompt_text": impression.prompt_text,
            },
        )
    return contexts


def _prompt_summary(impressions: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    prompts: Dict[tuple, Dict[str, Any]] = {}
    for impression in impressions:
        key = (
            impression.get("prompt_id") or "",
            impression.get("prompt_text") or "",
        )
        item = prompts.setdefault(
            key,
            {
                "prompt_id": impression.get("prompt_id"),
                "prompt_text": impression.get("prompt_text"),
                "countries": set(),
                "impressions": 0,
            },
        )
        item["countries"].add(impression["country"])
        item["impressions"] += 1
    return [
        {
            **item,
            "countries": sorted(item["countries"]),
        }
        for _key, item in sorted(
            prompts.items(),
            key=lambda row: (
                str(row[1].get("prompt_id") or ""),
                str(row[1].get("prompt_text") or ""),
            ),
        )
    ]


def refresh_advertiser_names_from_urls(db: Session) -> int:
    updated = 0
    advertisers = db.query(ChatgptAdAdvertiser).all()
    for row in advertisers:
        name = brand_name_from_host(row.domain)
        if name and row.name != name:
            row.name = name
            updated += 1
    return updated


def prepare_library(db: Session) -> None:
    purge_junk_library_ads(db)
    try:
        from app.dashboard.chatgpt_ad_manual import ingest_bundled_manual_ads

        ingest_bundled_manual_ads(db)
    except Exception:
        logger.exception("No se pudieron ingerir ads manuales de ChatGPT")
    try:
        refresh_advertiser_names_from_urls(db)
    except Exception:
        logger.exception("No se pudieron refrescar marcas desde la URL")


def list_ads(
    db: Session,
    *,
    limit: int = 48,
    offset: int = 0,
    **filters: Any,
) -> Dict[str, Any]:
    prepare_library(db)
    query = db.query(ChatgptAd, ChatgptAdAdvertiser).join(
        ChatgptAdAdvertiser, ChatgptAdAdvertiser.id == ChatgptAd.advertiser_id
    )
    query = _apply_ad_filters(query, **filters)
    total = query.count()
    rows = (
        query.order_by(*LIBRARY_ADS_RECENCY_ORDER)
        .offset(max(0, int(offset)))
        .limit(max(1, min(int(limit), 200)))
        .all()
    )
    contexts = _preview_context_by_ad(db, [ad.id for ad, _advertiser in rows])
    return {
        "ads": [
            _ad_row(ad, advertiser, contexts.get(ad.id))
            for ad, advertiser in rows
        ],
        "total": total,
    }


def _capture_fill_stats(runs: Iterable[Any], country: str = "") -> Dict[str, Any]:
    selected_country = str(country or "").strip().upper()
    chrome_ok = 0
    chrome_with_ads = 0
    other_ok = 0
    other_with_ads = 0
    for run in runs:
        if selected_country and str(run.country_iso or "").upper() != selected_country:
            continue
        payload = run.data if isinstance(run.data, dict) else {}
        summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
        runs_ok = int(summary.get("runs_ok") or 0)
        runs_with_ads = int(summary.get("runs_with_ads") or 0)
        engine = str(payload.get("engine") or "").strip().lower()
        job_id = str(getattr(run, "job_id", "") or payload.get("job_id") or "")
        if engine == "chrome" or job_id.startswith("chrome-prompt-"):
            chrome_ok += runs_ok
            chrome_with_ads += runs_with_ads
        else:
            other_ok += runs_ok
            other_with_ads += runs_with_ads
    searches = chrome_ok + other_ok
    searches_with_ads = chrome_with_ads + other_with_ads
    return {
        "searches": searches,
        "searches_with_ads": searches_with_ads,
        "fill_rate_pct": round(100 * searches_with_ads / searches, 2) if searches else 0,
        "prompts_analyzed": chrome_ok,
        "prompts_with_ads": chrome_with_ads,
        "chrome_fill_rate_pct": round(100 * chrome_with_ads / chrome_ok, 2) if chrome_ok else 0,
        "cloro_searches": other_ok,
        "cloro_searches_with_ads": other_with_ads,
        "cloro_fill_rate_pct": round(100 * other_with_ads / other_ok, 2) if other_ok else 0,
    }


def merge_fill_with_impressions(capture: Dict[str, Any], impression_prompts: int) -> Dict[str, Any]:
    """
    El % es búsquedas con anuncios sobre búsquedas que terminaron bien.

    Si solo hay extensión y su contador quedó en 0, se sube el numerador hasta
    los prompts que sí dejaron un anuncio, sin pasar del total analizado.
    Si también hubo capturas Cloro, se usan los dos conteos. No se arma un
    100% tomando el denominador de la extensión y el numerador de los avisos.
    """
    out = dict(capture or {})
    analyzed = int(out.get("prompts_analyzed") or 0)
    chrome_with = int(out.get("prompts_with_ads") or 0)
    cloro_searches = int(out.get("cloro_searches") or 0)
    impressions = max(0, int(impression_prompts or 0))
    if analyzed and not cloro_searches:
        shown = min(analyzed, max(chrome_with, impressions))
        out["prompts_with_ads"] = shown
        out["chrome_fill_rate_pct"] = round(100 * shown / analyzed, 2)
        out["searches"] = analyzed
        out["searches_with_ads"] = shown
        out["fill_rate_pct"] = out["chrome_fill_rate_pct"]
        return out
    searches = int(out.get("searches") or 0)
    recorded = int(out.get("searches_with_ads") or 0)
    if searches:
        out["searches_with_ads"] = recorded
        out["fill_rate_pct"] = round(100 * recorded / searches, 2)
        return out
    if impressions:
        out["searches_with_ads"] = impressions
        out["searches"] = impressions
        out["fill_rate_pct"] = 100.0
    return out


def _impression_prompts_with_ads(db: Session, country: str = "") -> int:
    selected = str(country or "").strip().upper()
    query = (
        db.query(func.count(func.distinct(ChatgptAdImpression.prompt_key)))
        .join(ChatgptAd, ChatgptAd.id == ChatgptAdImpression.ad_id)
        .join(ChatgptAdAdvertiser, ChatgptAdAdvertiser.id == ChatgptAd.advertiser_id)
        .filter(~_junk_creative_clause())
    )
    if selected:
        query = query.filter(ChatgptAdImpression.country == selected)
    return int(query.scalar() or 0)


def library_facets(db: Session, *, country: str = "") -> Dict[str, Any]:
    prepare_library(db)
    selected_country = str(country or "").strip().upper()
    advertiser_query = (
        db.query(ChatgptAdAdvertiser)
        .join(ChatgptAd, ChatgptAd.advertiser_id == ChatgptAdAdvertiser.id)
        .filter(~_junk_creative_clause())
        .filter(ChatgptAd.image_asset_id.isnot(None))
    )
    if selected_country:
        advertiser_query = advertiser_query.join(
            ChatgptAdImpression,
            ChatgptAdImpression.ad_id == ChatgptAd.id,
        ).filter(ChatgptAdImpression.country == selected_country)
    advertiser_ids = [row[0] for row in advertiser_query.with_entities(ChatgptAdAdvertiser.id).distinct().all()]
    advertisers = (
        db.query(ChatgptAdAdvertiser)
        .filter(ChatgptAdAdvertiser.id.in_(advertiser_ids or [""]))
        .order_by(func.lower(ChatgptAdAdvertiser.name), ChatgptAdAdvertiser.id)
        .all()
        if advertiser_ids
        else []
    )
    category_query = (
        db.query(ChatgptAd.category)
        .join(ChatgptAdAdvertiser, ChatgptAdAdvertiser.id == ChatgptAd.advertiser_id)
        .filter(ChatgptAd.category.isnot(None))
        .filter(~_junk_creative_clause())
        .filter(ChatgptAd.image_asset_id.isnot(None))
    )
    if selected_country:
        category_query = category_query.join(
            ChatgptAdImpression,
            ChatgptAdImpression.ad_id == ChatgptAd.id,
        ).filter(ChatgptAdImpression.country == selected_country)
    categories = [
        value
        for (value,) in category_query.distinct().order_by(ChatgptAd.category).all()
    ]
    blocks = [
        value
        for (value,) in db.query(ChatgptAdSeedPrompt.bloque)
        .distinct()
        .order_by(ChatgptAdSeedPrompt.bloque)
        .all()
    ]
    countries = [
        value
        for (value,) in db.query(ChatgptAdImpression.country)
        .distinct()
        .order_by(ChatgptAdImpression.country)
        .all()
    ]
    represented = (
        db.query(
            func.count(func.distinct(ChatgptAdImpression.ad_id)),
            func.count(func.distinct(ChatgptAd.advertiser_id)),
            func.count(func.distinct(ChatgptAd.category)),
        )
        .join(ChatgptAd, ChatgptAd.id == ChatgptAdImpression.ad_id)
        .join(ChatgptAdAdvertiser, ChatgptAdAdvertiser.id == ChatgptAd.advertiser_id)
        .filter(~_junk_creative_clause())
        .filter(ChatgptAd.image_asset_id.isnot(None))
        .outerjoin(
            ChatgptAdSeedPrompt,
            ChatgptAdSeedPrompt.prompt_id == ChatgptAdImpression.prompt_id,
        )
    )
    if selected_country:
        represented = represented.filter(ChatgptAdImpression.country == selected_country)
    ads_count, advertiser_count, category_count = represented.one()
    capture_stats = merge_fill_with_impressions(
        _capture_fill_stats(
            db.query(ChatgptAdLibraryRun).all(),
            selected_country,
        ),
        _impression_prompts_with_ads(db, selected_country),
    )
    return {
        "advertisers": [
            {"id": row.id, "name": row.name, "domain": row.domain} for row in advertisers
        ],
        "categories": categories,
        "blocks": blocks,
        "countries": countries,
        "stats": {
            "ads": int(ads_count or 0),
            "advertisers": int(advertiser_count or 0),
            "categories": int(category_count or 0),
            **capture_stats,
        },
    }


def get_ad_detail(db: Session, ad_id: str) -> Optional[Dict[str, Any]]:
    prepare_library(db)
    row = (
        db.query(ChatgptAd, ChatgptAdAdvertiser)
        .join(ChatgptAdAdvertiser, ChatgptAdAdvertiser.id == ChatgptAd.advertiser_id)
        .filter(ChatgptAd.id == ad_id)
        .filter(~_junk_creative_clause())
        .one_or_none()
    )
    if row is None:
        return None
    ad, advertiser = row
    impressions = (
        db.query(ChatgptAdImpression, ChatgptAdSeedPrompt)
        .outerjoin(
            ChatgptAdSeedPrompt,
            ChatgptAdSeedPrompt.prompt_id == ChatgptAdImpression.prompt_id,
        )
        .filter(ChatgptAdImpression.ad_id == ad.id)
        .order_by(ChatgptAdImpression.captured_at.desc(), ChatgptAdImpression.id)
        .all()
    )
    result = _ad_row(ad, advertiser)
    impression_rows = [
        {
            "id": impression.id,
            "run_id": impression.run_id,
            "prompt_id": impression.prompt_id,
            "prompt_text": impression.prompt_text,
            "prompt_category": prompt.categoria if prompt else None,
            "block": prompt.bloque if prompt else None,
            "country": impression.country,
            "captured_at": _iso(impression.captured_at),
            "ads_response_index": impression.ads_response_index,
            "rendered": impression.rendered,
            "visibility": impression.visibility,
            "dest_url_raw": impression.dest_url_raw,
            "raw_json": impression.raw_json,
        }
        for impression, prompt in impressions
    ]
    result["impressions"] = impression_rows
    result["prompts"] = _prompt_summary(impression_rows)
    return result


def get_advertiser_detail(db: Session, advertiser_id: str) -> Optional[Dict[str, Any]]:
    advertiser = db.get(ChatgptAdAdvertiser, advertiser_id)
    if advertiser is None:
        return None
    ads = (
        db.query(ChatgptAd)
        .filter(ChatgptAd.advertiser_id == advertiser.id)
        .filter(ChatgptAd.image_asset_id.isnot(None))
        .order_by(*LIBRARY_ADS_RECENCY_ORDER)
        .all()
    )
    metadata = (
        db.query(
            ChatgptAd.category,
            ChatgptAdImpression.country,
            func.count(ChatgptAdImpression.id),
        )
        .select_from(ChatgptAdImpression)
        .join(ChatgptAd, ChatgptAd.id == ChatgptAdImpression.ad_id)
        .filter(ChatgptAd.advertiser_id == advertiser.id)
        .group_by(ChatgptAd.category, ChatgptAdImpression.country)
        .order_by(ChatgptAd.category, ChatgptAdImpression.country)
        .all()
    )
    return {
        "id": advertiser.id,
        "name": advertiser.name,
        "domain": advertiser.domain,
        "favicon_asset_id": advertiser.favicon_asset_id,
        "countries": sorted(advertiser.countries or []),
        "first_seen_at": _iso(advertiser.first_seen_at),
        "last_seen_at": _iso(advertiser.last_seen_at),
        "ads_count": advertiser.ads_count,
        "timeline": [
            {
                "category": category,
                "country": country,
                "impressions": count,
            }
            for category, country, count in metadata
        ],
        "ads": [_ad_row(ad, advertiser) for ad in ads],
    }


def country_coverage(db: Session) -> List[Dict[str, Any]]:
    prepare_library(db)
    rows = (
        db.query(
            ChatgptAdImpression.country,
            func.count(func.distinct(ChatgptAdImpression.ad_id)),
            func.count(func.distinct(ChatgptAd.advertiser_id)),
            func.count(ChatgptAdImpression.id),
            func.min(ChatgptAdImpression.captured_at),
            func.max(ChatgptAdImpression.captured_at),
        )
        .join(ChatgptAd, ChatgptAd.id == ChatgptAdImpression.ad_id)
        .join(ChatgptAdAdvertiser, ChatgptAdAdvertiser.id == ChatgptAd.advertiser_id)
        .filter(~_junk_creative_clause())
        .filter(ChatgptAd.image_asset_id.isnot(None))
        .group_by(ChatgptAdImpression.country)
        .order_by(ChatgptAdImpression.country)
        .all()
    )
    return [
        {
            "country": country,
            "ads": ads,
            "advertisers": advertisers,
            "impressions": impressions,
            "first_seen_at": _iso(first_seen),
            "last_seen_at": _iso(last_seen),
        }
        for country, ads, advertisers, impressions, first_seen, last_seen in rows
    ]


def duplicate_candidates(db: Session) -> List[Dict[str, Any]]:
    rows = (
        db.query(ChatgptAd, ChatgptAdAdvertiser)
        .join(ChatgptAdAdvertiser, ChatgptAdAdvertiser.id == ChatgptAd.advertiser_id)
        .filter(~_junk_creative_clause())
        .filter(ChatgptAd.image_asset_id.isnot(None))
        .order_by(ChatgptAdAdvertiser.domain, ChatgptAd.title, ChatgptAd.dest_url_normalized, ChatgptAd.id)
        .all()
    )
    grouped: Dict[tuple, List[Dict[str, Any]]] = {}
    for ad, advertiser in rows:
        grouped.setdefault((advertiser.id, _text_key(ad.title)), []).append(_ad_row(ad, advertiser))
    return [
        {
            "advertiser": values[0]["advertiser"],
            "title": values[0]["title"],
            "normalized_urls": sorted({item["dest_url_normalized"] for item in values}),
            "ads": values,
        }
        for _key, values in sorted(grouped.items())
        if len({item["dest_url_normalized"] for item in values}) > 1
    ]


def get_asset(db: Session, asset_id: str) -> Optional[ChatgptAdAsset]:
    return db.get(ChatgptAdAsset, asset_id)


def _csv_bytes(columns: Iterable[str], rows: Iterable[Iterable[Any]]) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(list(columns))
    writer.writerows(rows)
    return ("\ufeff" + output.getvalue()).encode("utf-8")


def export_ads_csv(db: Session, **filters: Any) -> bytes:
    query = db.query(ChatgptAd, ChatgptAdAdvertiser).join(
        ChatgptAdAdvertiser, ChatgptAdAdvertiser.id == ChatgptAd.advertiser_id
    )
    rows = _apply_ad_filters(query, **filters).order_by(ChatgptAd.id).all()
    return _csv_bytes(
        (
            "ad_id", "fingerprint", "advertiser_id", "advertiser_name", "advertiser_domain",
            "title", "body", "dest_url_normalized", "dest_url_raw_sample", "image_asset_id",
            "image_sha256", "countries", "first_seen_at", "last_seen_at", "impressions_total",
            "impressions_rendered", "prompts_seen_count", "category", "status",
        ),
        (
            (
                ad.id, ad.fingerprint, advertiser.id, advertiser.name, advertiser.domain,
                ad.title, ad.body or "", ad.dest_url_normalized, ad.dest_url_raw_sample,
                ad.image_asset_id or "", ad.image_sha256 or "", "|".join(sorted(ad.countries or [])),
                _iso(ad.first_seen_at), _iso(ad.last_seen_at), ad.impressions_total,
                ad.impressions_rendered, ad.prompts_seen_count, ad.category, ad.status,
            )
            for ad, advertiser in rows
        ),
    )


def export_impressions_csv(db: Session, **filters: Any) -> bytes:
    query = (
        db.query(ChatgptAdImpression, ChatgptAd, ChatgptAdAdvertiser, ChatgptAdSeedPrompt)
        .join(ChatgptAd, ChatgptAd.id == ChatgptAdImpression.ad_id)
        .join(ChatgptAdAdvertiser, ChatgptAdAdvertiser.id == ChatgptAd.advertiser_id)
        .outerjoin(
            ChatgptAdSeedPrompt,
            ChatgptAdSeedPrompt.prompt_id == ChatgptAdImpression.prompt_id,
        )
    )
    search = str(filters.get("search") or "").strip()
    advertiser_id = str(filters.get("advertiser_id") or "").strip()
    country = str(filters.get("country") or "").strip().upper()
    category = str(filters.get("category") or "").strip()
    block = str(filters.get("block") or "").strip().lower()
    rendered = filters.get("rendered")
    date_from = filters.get("date_from")
    date_to = filters.get("date_to")
    if search:
        like = f"%{search}%"
        query = query.filter(or_(
            ChatgptAd.title.ilike(like), ChatgptAd.body.ilike(like),
            ChatgptAdAdvertiser.name.ilike(like), ChatgptAdAdvertiser.domain.ilike(like),
        ))
    if advertiser_id:
        query = query.filter(ChatgptAd.advertiser_id == advertiser_id)
    query = query.filter(~_junk_creative_clause())
    if country:
        query = query.filter(ChatgptAdImpression.country == country)
    if category:
        query = query.filter(func.lower(ChatgptAd.category) == category.casefold())
    if block:
        query = query.filter(ChatgptAdSeedPrompt.bloque == block)
    if rendered is not None:
        query = query.filter(ChatgptAdImpression.rendered.is_(rendered))
    if date_from:
        query = query.filter(ChatgptAdImpression.captured_at >= date_from)
    if date_to:
        query = query.filter(ChatgptAdImpression.captured_at <= date_to)
    rows = query.order_by(ChatgptAdImpression.captured_at, ChatgptAdImpression.id).all()
    return _csv_bytes(
        (
            "impression_id", "ad_id", "advertiser_id", "advertiser_name", "prompt_id",
            "prompt_text", "prompt_category", "block", "country", "captured_at", "ads_response_index",
            "rendered", "visibility", "dest_url_raw", "run_id", "raw_json",
        ),
        (
            (
                impression.id, ad.id, advertiser.id, advertiser.name, impression.prompt_id or "",
                impression.prompt_text, prompt.categoria if prompt else "", prompt.bloque if prompt else "",
                impression.country, _iso(impression.captured_at), impression.ads_response_index,
                "" if impression.rendered is None else int(impression.rendered),
                impression.visibility or "", impression.dest_url_raw, impression.run_id or "",
                json.dumps(impression.raw_json, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
            )
            for impression, ad, advertiser, prompt in rows
        ),
    )
