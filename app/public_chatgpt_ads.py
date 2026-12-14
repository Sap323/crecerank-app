"""Galería pública de solo lectura para embeber en WordPress.

No toca capturas: Admin → Testing sigue siendo el único lugar que dispara corridas.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.orm import Session

from app.dashboard import admin_chatgpt_ad_library_catalog as ad_library_catalog
from app.dashboard.chatgpt_ad_categories import category_label
from app.database import get_db
from app.public_chatgpt_ad_seo import (
    ads_library_origin,
    build_country_seo,
    country_iso_from_slug,
    render_countries_index,
    render_country_page,
    render_gallery_nav,
    render_sitemap,
)
from app.setup.ai_logic import COUNTRY_NAMES

router = APIRouter()
GALLERY_HTML = Path(__file__).resolve().parent / "static" / "chatgpt_ads_gallery.html"


def country_flag_emoji(code: str) -> str:
    iso = str(code or "").strip().upper()
    if len(iso) != 2 or not iso.isalpha():
        return ""
    return chr(0x1F1E6 + ord(iso[0]) - 65) + chr(0x1F1E6 + ord(iso[1]) - 65)


def public_country(code: str) -> Dict[str, str]:
    iso = str(code or "").strip().upper()
    name = COUNTRY_NAMES.get(iso, iso)
    flag = country_flag_emoji(iso)
    label = f"{flag} {name}".strip() if flag else name
    return {"code": iso, "name": name, "flag": flag, "label": label}


def public_ad_payload(row: Dict[str, Any]) -> Dict[str, Any]:
    advertiser = row.get("advertiser") or {}
    category = row.get("category")
    return {
        "id": row.get("id"),
        "title": row.get("title"),
        "body": row.get("body"),
        "category": category,
        "category_label": category_label(category),
        "countries": row.get("countries") or [],
        "first_seen_at": row.get("first_seen_at"),
        "last_seen_at": row.get("last_seen_at"),
        "impressions_total": row.get("impressions_total") or 0,
        "image_asset_id": row.get("image_asset_id"),
        "dest_url": row.get("dest_url_normalized") or row.get("dest_url"),
        "advertiser_name": advertiser.get("name") or row.get("advertiser_name") or "",
        "advertiser_domain": advertiser.get("domain") or row.get("advertiser_domain") or "",
        "preview_prompt_text": row.get("preview_prompt_text"),
    }


def public_ad_detail(row: Dict[str, Any]) -> Dict[str, Any]:
    payload = public_ad_payload(row)
    payload["prompts"] = [
        {
            "prompt_id": item.get("prompt_id"),
            "prompt_text": item.get("prompt_text"),
            "countries": item.get("countries") or [],
            "impressions": item.get("impressions") or 0,
        }
        for item in row.get("prompts") or []
    ]
    payload["impressions"] = [
        {
            "id": item.get("id"),
            "prompt_id": item.get("prompt_id"),
            "prompt_text": item.get("prompt_text"),
            "prompt_category": item.get("prompt_category"),
            "country": item.get("country"),
            "captured_at": item.get("captured_at"),
            "ads_response_index": item.get("ads_response_index"),
            "rendered": item.get("rendered"),
            "visibility": item.get("visibility"),
        }
        for item in row.get("impressions") or []
    ]
    return payload


def _gallery_template() -> str:
    if not GALLERY_HTML.is_file():
        raise HTTPException(status_code=500, detail="Galería no encontrada")
    return GALLERY_HTML.read_text(encoding="utf-8")


def _advertiser_names(ads: list) -> list:
    names = []
    seen = set()
    for ad in ads:
        name = str(ad.get("advertiser_name") or "").strip()
        key = name.casefold()
        if not name or key in seen:
            continue
        seen.add(key)
        names.append(name)
    return names


@router.get("/chatgpt-ads", response_class=HTMLResponse)
def public_chatgpt_ads_gallery() -> HTMLResponse:
    return HTMLResponse(
        content=render_gallery_nav(_gallery_template()),
        headers={
            "Cache-Control": "no-store",
            "X-Robots-Tag": "noindex",
        },
    )


@router.get("/chatgpt-ads/paises", response_class=HTMLResponse)
def public_chatgpt_ads_countries(db: Session = Depends(get_db)) -> HTMLResponse:
    coverage = ad_library_catalog.country_coverage(db)
    return HTMLResponse(
        content=render_countries_index(coverage),
        headers={"Cache-Control": "public, max-age=600", "X-Robots-Tag": "index, follow"},
    )


@router.get("/chatgpt-ads/pais/{slug}", response_class=HTMLResponse)
def public_chatgpt_ads_country(slug: str, db: Session = Depends(get_db)) -> HTMLResponse:
    iso = country_iso_from_slug(slug)
    if not iso:
        raise HTTPException(status_code=404, detail="País no encontrado")
    payload = ad_library_catalog.list_ads(db, limit=24, offset=0, country=iso)
    ads = [public_ad_payload(row) for row in payload.get("ads") or []]
    facets = ad_library_catalog.library_facets(db, country=iso)
    stats = facets.get("stats") or {}
    seo = build_country_seo(
        iso,
        ads_count=int(stats.get("ads") or payload.get("total") or 0),
        advertiser_count=int(stats.get("advertisers") or 0),
        advertiser_names=_advertiser_names(ads),
        origin=ads_library_origin(),
    )
    return HTMLResponse(
        content=render_country_page(_gallery_template(), seo, ads),
        headers={"Cache-Control": "public, max-age=600", "X-Robots-Tag": "index, follow"},
    )


@router.get("/chatgpt-ads/sitemap.xml")
def public_chatgpt_ads_sitemap() -> Response:
    return Response(
        content=render_sitemap(),
        media_type="application/xml",
        headers={"Cache-Control": "public, max-age=600", "X-Robots-Tag": "index, follow"},
    )


@router.get("/chatgpt-ads/ads")
def public_chatgpt_ads_list(
    limit: int = Query(48, ge=1, le=200),
    offset: int = Query(0, ge=0),
    search: str = Query("", max_length=500),
    category: str = Query("", max_length=128),
    country: str = Query("", max_length=2),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    payload = ad_library_catalog.list_ads(
        db,
        limit=limit,
        offset=offset,
        search=search,
        category=category,
        country=country,
    )
    return {
        "ads": [public_ad_payload(row) for row in payload.get("ads") or []],
        "total": int(payload.get("total") or 0),
    }


@router.get("/chatgpt-ads/facets")
def public_chatgpt_ads_facets(
    country: str = Query("", max_length=2),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    payload = ad_library_catalog.library_facets(db, country=country)
    stats = payload.get("stats") or {}
    categories = sorted(
        (
            {"id": value, "label": category_label(value)}
            for value in payload.get("categories") or []
            if value
        ),
        key=lambda item: item["label"].casefold(),
    )
    countries = sorted(
        (public_country(value) for value in payload.get("countries") or [] if value),
        key=lambda item: item["name"].casefold(),
    )
    return {
        "categories": categories,
        "countries": countries,
        "stats": {
            "ads": int(stats.get("ads") or 0),
            "advertisers": int(stats.get("advertisers") or 0),
            "categories": int(stats.get("categories") or 0),
            "searches": int(stats.get("searches") or stats.get("prompts_analyzed") or 0),
            "searches_with_ads": int(stats.get("searches_with_ads") or stats.get("prompts_with_ads") or 0),
            "fill_rate_pct": stats.get("fill_rate_pct") or stats.get("chrome_fill_rate_pct") or 0,
        },
    }


@router.get("/chatgpt-ads/ads/{ad_id}")
def public_chatgpt_ads_detail(ad_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    ad = ad_library_catalog.get_ad_detail(db, ad_id)
    if ad is None:
        raise HTTPException(status_code=404, detail="Anuncio no encontrado")
    return public_ad_detail(ad)


@router.get("/chatgpt-ads/asset/{asset_id}")
def public_chatgpt_ads_asset(asset_id: str, db: Session = Depends(get_db)) -> Response:
    asset = ad_library_catalog.get_asset(db, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Asset no encontrado")
    return Response(
        content=asset.bytes,
        media_type=asset.mime,
        headers={
            "Cache-Control": "public, max-age=86400, immutable",
            "ETag": f'"{asset.sha256}"',
            "X-Robots-Tag": "noindex, nofollow",
        },
    )
