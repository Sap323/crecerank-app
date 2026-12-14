"""Análisis del perfil de Google Maps de una marca (DataForSEO my_business_info)."""
from __future__ import annotations

import json
import logging
import os
import re
import unicodedata
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

import httpx
from sqlalchemy.orm.attributes import flag_modified

from app.dashboard.ahrefs_client import domain_from_brand_url
from app.dashboard import dataforseo_client as dfs
from app.dashboard.scan_api_costs import record_openai_chat_response
from app.setup.ai_logic import get_country_name

logger = logging.getLogger(__name__)

INFO_PATH = "business_data/google/my_business_info/live"
PHOTO_MIN_GOOD = 10
REVIEW_MIN_GOOD = 20
RATING_MIN_GOOD = 4.0
NEGATIVE_SHARE_WARN = 0.15
PLACES_SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
PLACES_DETAILS_URL = "https://places.googleapis.com/v1/places/{place_id}"
PLACES_SEARCH_MASK = (
    "places.id,places.displayName,places.formattedAddress,places.websiteUri,"
    "places.googleMapsUri,places.types,places.businessStatus,places.rating,"
    "places.userRatingCount"
)
PLACES_DETAILS_MASK = (
    "id,displayName,formattedAddress,nationalPhoneNumber,internationalPhoneNumber,"
    "websiteUri,googleMapsUri,businessStatus,types,primaryTypeDisplayName,rating,"
    "userRatingCount,regularOpeningHours,editorialSummary,photos,"
    "reviews.rating,reviews.text,reviews.originalText,reviews.relativePublishTimeDescription,"
    "reviews.publishTime,reviews.authorAttribution.displayName"
)
_SENTIMENT_MODEL = "gpt-6-luna"
_CACHE_VERSION = 1
_DFS_NO_RESULTS = ("no search results", "no results")
_WEEKDAYS = ("sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday")
_STATUS_FROM_PLACES = {
    "OPERATIONAL": "opened",
    "CLOSED_TEMPORARILY": "temporarily_closed",
    "CLOSED_PERMANENTLY": "closed_forever",
}


def _host(value: str) -> str:
    raw = (value or "").strip()
    if not raw:
        return ""
    if "://" not in raw and not raw.startswith("www."):
        if "." in raw and " " not in raw:
            raw = "https://" + raw
        else:
            return raw.lower()
    try:
        host = (urlparse(raw if "://" in raw else "https://" + raw).netloc or "").lower()
    except Exception:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host.split(":")[0]


def _text(value: Any) -> str:
    return str(value or "").strip()


def _int(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return None


def _float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _has_hours(item: Dict[str, Any]) -> bool:
    wt = item.get("work_time") if isinstance(item.get("work_time"), dict) else {}
    wh = wt.get("work_hours") if isinstance(wt.get("work_hours"), dict) else {}
    timetable = wh.get("timetable")
    if isinstance(timetable, dict):
        for slots in timetable.values():
            if isinstance(slots, list) and slots:
                return True
    return False


def _current_status(item: Dict[str, Any]) -> str:
    wt = item.get("work_time") if isinstance(item.get("work_time"), dict) else {}
    wh = wt.get("work_hours") if isinstance(wt.get("work_hours"), dict) else {}
    return _text(wh.get("current_status")).lower()


_NAME_NOISE = re.compile(
    r"\b(uruguay|argentina|mexico|españa|spain|united states|usa|sa|srl|ltda|inc|llc|spa|sas)\b",
    re.I,
)


def _norm_name(value: str) -> str:
    text = unicodedata.normalize("NFKD", _text(value))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = _NAME_NOISE.sub(" ", text.lower())
    return re.sub(r"[^a-z0-9]+", "", text)


def _title_score(title: str, names: Sequence[str]) -> int:
    t_norm = _norm_name(title)
    if not t_norm:
        return 0
    best = 0
    for name in names:
        n_norm = _norm_name(name)
        if len(n_norm) < 4:
            continue
        if t_norm == n_norm:
            return 100
        shorter, longer = (n_norm, t_norm) if len(n_norm) <= len(t_norm) else (t_norm, n_norm)
        if len(shorter) >= 5 and shorter in longer:
            best = max(best, 80)
            continue
        if SequenceMatcher(None, t_norm, n_norm).ratio() >= 0.88:
            best = max(best, 70)
    return best


def pick_item(
    items: Sequence[Dict[str, Any]],
    *,
    brand_domain: str,
    names: Sequence[str],
) -> Tuple[Optional[Dict[str, Any]], str]:
    ranked: List[Tuple[int, int, Dict[str, Any], str]] = []
    host = (brand_domain or "").lower().strip()
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        item_host = _host(_text(item.get("domain") or item.get("url")))
        title = _text(item.get("title"))
        score = 0
        reason = "first"
        if host and item_host and (item_host == host or item_host.endswith("." + host) or host.endswith("." + item_host)):
            score += 200
            reason = "domain"
        title_pts = _title_score(title, names)
        if title_pts and reason != "domain":
            reason = "title"
        score += title_pts
        rank = _int(item.get("rank_absolute")) or (idx + 1)
        ranked.append((score, -rank, item, reason))
    if not ranked:
        return None, ""
    ranked.sort(key=lambda row: (row[0], row[1]), reverse=True)
    top = ranked[0]
    if top[0] <= 0:
        return None, ""
    return top[2], top[3]


def _flatten_attributes(attrs: Any) -> List[str]:
    if not isinstance(attrs, dict):
        return []
    available = attrs.get("available_attributes")
    if not isinstance(available, dict):
        return []
    out: List[str] = []
    for values in available.values():
        if isinstance(values, list):
            for v in values:
                text = _text(v)
                if text:
                    out.append(text)
    return out


def completeness_from_item(item: Dict[str, Any]) -> Dict[str, Any]:
    photos = _int(item.get("total_photos")) or 0
    checks: List[Dict[str, Any]] = []
    if item.get("is_claimed") is not None:
        checks.append({"id": "claimed", "ok": item.get("is_claimed") is True})
    checks.extend(
        [
            {"id": "phone", "ok": bool(_text(item.get("phone")))},
            {"id": "website", "ok": bool(_text(item.get("url") or item.get("domain")))},
            {"id": "address", "ok": bool(_text(item.get("address")))},
            {"id": "hours", "ok": _has_hours(item)},
            {"id": "category", "ok": bool(_text(item.get("category")))},
            {"id": "description", "ok": bool(_text(item.get("description")))},
            {"id": "photos", "ok": photos >= 1},
            {"id": "logo", "ok": bool(_text(item.get("logo") or item.get("main_image")))},
        ]
    )
    done = sum(1 for c in checks if c["ok"])
    total = len(checks)
    score = round(100.0 * done / total) if total else 0
    return {"score": score, "done": done, "total": total, "checks": checks}


def recommendations_from_item(
    item: Dict[str, Any],
    *,
    brand_domain: str = "",
    match_reason: str = "",
) -> List[Dict[str, Any]]:
    recs: List[Dict[str, Any]] = []
    rating = item.get("rating") if isinstance(item.get("rating"), dict) else {}
    votes = _int(rating.get("votes_count")) or 0
    value = _float(rating.get("value"))
    photos = _int(item.get("total_photos")) or 0
    dist = item.get("rating_distribution") if isinstance(item.get("rating_distribution"), dict) else {}
    low = (_int(dist.get("1")) or 0) + (_int(dist.get("2")) or 0)
    status = _current_status(item)
    maps_host = _host(_text(item.get("domain") or item.get("url")))

    if status == "closed_forever":
        recs.append({"id": "closed_forever", "severity": "high", "params": {}})
    elif status == "temporarily_closed":
        recs.append({"id": "temporarily_closed", "severity": "high", "params": {}})

    if item.get("is_claimed") is False:
        recs.append({"id": "unclaimed", "severity": "high", "params": {}})
    if not _text(item.get("phone")):
        recs.append({"id": "missing_phone", "severity": "high", "params": {}})
    if not _text(item.get("url") or item.get("domain")):
        recs.append({"id": "missing_website", "severity": "high", "params": {}})
    if not _text(item.get("address")):
        recs.append({"id": "missing_address", "severity": "medium", "params": {}})
    if not _has_hours(item):
        recs.append({"id": "missing_hours", "severity": "medium", "params": {}})
    if not _text(item.get("category")):
        recs.append({"id": "missing_category", "severity": "medium", "params": {}})
    if not _text(item.get("description")):
        recs.append({"id": "missing_description", "severity": "medium", "params": {}})
    if photos <= 0:
        recs.append({"id": "missing_photos", "severity": "high", "params": {}})
    elif photos < PHOTO_MIN_GOOD:
        recs.append({"id": "few_photos", "severity": "medium", "params": {"count": photos, "min": PHOTO_MIN_GOOD}})
    if not _text(item.get("logo") or item.get("main_image")):
        recs.append({"id": "missing_logo", "severity": "low", "params": {}})

    if votes <= 0:
        recs.append({"id": "no_reviews", "severity": "high", "params": {}})
    elif votes < REVIEW_MIN_GOOD:
        recs.append({"id": "few_reviews", "severity": "medium", "params": {"count": votes, "min": REVIEW_MIN_GOOD}})
    if value is not None and votes > 0 and value < RATING_MIN_GOOD:
        recs.append({"id": "low_rating", "severity": "high", "params": {"rating": round(value, 1)}})
    if votes >= 8 and low / votes >= NEGATIVE_SHARE_WARN:
        recs.append({"id": "negative_reviews", "severity": "medium", "params": {"low": low, "total": votes}})

    extra = item.get("additional_categories")
    if not (isinstance(extra, list) and extra):
        recs.append({"id": "add_categories", "severity": "low", "params": {}})

    if brand_domain and maps_host and maps_host != brand_domain and match_reason != "domain":
        recs.append({
            "id": "domain_mismatch",
            "severity": "medium",
            "params": {"maps_domain": maps_host, "brand_domain": brand_domain},
        })
    if votes > 0:
        recs.append({"id": "ask_reviews", "severity": "medium", "params": {}})
        recs.append({"id": "reply_reviews", "severity": "medium", "params": {}})
    recs.append({"id": "publish_content", "severity": "medium", "params": {}})
    recs.append({"id": "upload_videos", "severity": "medium", "params": {}})
    recs.append({"id": "keywords_copy", "severity": "medium", "params": {}})
    recs.append({"id": "products_services", "severity": "low", "params": {}})
    recs.append({"id": "q_and_a", "severity": "low", "params": {}})
    return recs


def profile_from_item(
    item: Dict[str, Any],
    *,
    check_url: str = "",
    match_reason: str = "",
    brand_domain: str = "",
) -> Dict[str, Any]:
    rating = item.get("rating") if isinstance(item.get("rating"), dict) else {}
    dist = item.get("rating_distribution") if isinstance(item.get("rating_distribution"), dict) else {}
    address_info = item.get("address_info") if isinstance(item.get("address_info"), dict) else {}
    topics_raw = item.get("place_topics") if isinstance(item.get("place_topics"), dict) else {}
    topics = [
        {"topic": k, "count": _int(v) or 0}
        for k, v in topics_raw.items()
        if _text(k)
    ]
    topics.sort(key=lambda row: row["count"], reverse=True)
    also = []
    for row in item.get("people_also_search") or []:
        if not isinstance(row, dict):
            continue
        r = row.get("rating") if isinstance(row.get("rating"), dict) else {}
        also.append({
            "title": _text(row.get("title")),
            "cid": _text(row.get("cid")),
            "rating": _float(r.get("value")),
            "votes_count": _int(r.get("votes_count")),
        })
    place_id = _text(item.get("place_id"))
    maps_url = _text(check_url)
    if not maps_url and place_id:
        maps_url = f"https://www.google.com/maps/place/?q=place_id:{place_id}"
    review_url = f"https://search.google.com/local/writereview?placeid={place_id}" if place_id else None
    completeness = completeness_from_item(item)
    return {
        "title": _text(item.get("title")),
        "original_title": _text(item.get("original_title")) or None,
        "description": _text(item.get("description")) or None,
        "category": _text(item.get("category")) or None,
        "additional_categories": [
            _text(c) for c in (item.get("additional_categories") or []) if _text(c)
        ],
        "cid": _text(item.get("cid")) or None,
        "place_id": place_id or None,
        "address": _text(item.get("address")) or None,
        "city": _text(address_info.get("city")) or None,
        "phone": _text(item.get("phone")) or None,
        "url": _text(item.get("url")) or None,
        "domain": _host(_text(item.get("domain") or item.get("url"))) or None,
        "logo": _text(item.get("logo")) or None,
        "main_image": _text(item.get("main_image")) or None,
        "total_photos": _int(item.get("total_photos")) or 0,
        "is_claimed": None if item.get("is_claimed") is None else item.get("is_claimed") is True,
        "photos_is_sample": bool(item.get("photos_is_sample")),
        "current_status": _current_status(item) or None,
        "rating": _float(rating.get("value")),
        "votes_count": _int(rating.get("votes_count")) or 0,
        "rating_distribution": {
            "1": _int(dist.get("1")) or 0,
            "2": _int(dist.get("2")) or 0,
            "3": _int(dist.get("3")) or 0,
            "4": _int(dist.get("4")) or 0,
            "5": _int(dist.get("5")) or 0,
        },
        "attributes": _flatten_attributes(item.get("attributes")),
        "place_topics": topics[:12],
        "people_also_search": also[:8],
        "sentiment": None,
        "maps_url": maps_url or None,
        "review_url": review_url,
        "match_reason": match_reason,
        "brand_domain": brand_domain or None,
        "completeness": completeness,
        "recommendations": recommendations_from_item(
            item, brand_domain=brand_domain, match_reason=match_reason
        ),
    }


def search_keyword_for_brand(brand: Any, keyword_override: str = "") -> str:
    queries = search_queries_for_brand(brand, keyword_override)
    if not queries:
        raise ValueError("La marca no tiene nombre ni dominio para buscar en Maps.")
    return queries[0]


def _unique_queries(values: Sequence[str], limit: int = 8) -> List[str]:
    out: List[str] = []
    seen = set()
    for raw in values:
        text = _text(raw)[:700]
        key = re.sub(r"\s+", " ", text).strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(text)
        if len(out) >= limit:
            break
    return out


def _split_brand_name(name: str) -> str:
    text = _text(name)
    if not text or " " in text:
        return ""
    spaced = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)
    return spaced if spaced != text else ""


def search_queries_for_brand(brand: Any, keyword_override: str = "") -> List[str]:
    override = _text(keyword_override)
    if override:
        return _unique_queries([override])
    cc = _text(getattr(brand, "country_iso", None)).upper()[:2]
    country = get_country_name(cc) if cc else ""
    domain = domain_from_brand_url(getattr(brand, "url", "") or "")
    names: List[str] = []
    official = _text(getattr(brand, "official_name", None))
    if official:
        names.append(official)
        spaced = _split_brand_name(official)
        if spaced:
            names.append(spaced)
    for row in getattr(brand, "variations", None) or []:
        names.append(_text(getattr(row, "variation", row)))
    if domain:
        names.append(domain)
        stem = domain.split(".")[0]
        if stem and stem.lower() not in {n.lower() for n in names}:
            names.append(stem)
    queries: List[str] = []
    for name in names:
        queries.append(name)
        if country and name.lower() != country.lower():
            queries.append(f"{name} {country}")
    return _unique_queries(queries)


def _explicit_place_id(keyword: str) -> str:
    raw = _text(keyword)
    low = raw.lower()
    if low.startswith("place_id:"):
        return _text(raw.split(":", 1)[1]).split("/")[-1]
    if raw.startswith("places/"):
        return raw.split("/", 1)[1]
    if raw.startswith("ChIJ") and " " not in raw:
        return raw
    return ""


def _explicit_cid(keyword: str) -> str:
    raw = _text(keyword)
    if raw.lower().startswith("cid:"):
        return _text(raw.split(":", 1)[1])
    return ""


def places_configured() -> bool:
    return bool((os.getenv("GOOGLE_PLACES_API_KEY") or "").strip())


def _places_key() -> str:
    return (os.getenv("GOOGLE_PLACES_API_KEY") or "").strip()


def _places_text(value: Any) -> str:
    if isinstance(value, dict):
        return _text(value.get("text") or value.get("name"))
    return _text(value)


def _clip_review(text: str, limit: int = 280) -> str:
    cleaned = re.sub(r"\s+", " ", _text(text))
    if len(cleaned) <= limit:
        return cleaned
    cut = cleaned[: limit - 1].rsplit(" ", 1)[0]
    return (cut or cleaned[: limit - 1]) + "…"


def reviews_from_places(details: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    src = details if isinstance(details, dict) else {}
    out: List[Dict[str, Any]] = []
    seen = set()
    for row in src.get("reviews") or []:
        if not isinstance(row, dict):
            continue
        text = _places_text(row.get("text")) or _places_text(row.get("originalText"))
        if not text:
            continue
        key = re.sub(r"\s+", " ", text).strip().lower()[:240]
        if key in seen:
            continue
        seen.add(key)
        author_info = row.get("authorAttribution") if isinstance(row.get("authorAttribution"), dict) else {}
        out.append({
            "rating": _int(row.get("rating")),
            "text": text,
            "author": _text(author_info.get("displayName")) or None,
            "published": _text(row.get("relativePublishTimeDescription") or row.get("publishTime")) or None,
        })
        if len(out) >= 12:
            break
    return out


def reviews_from_item(item: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    src = item if isinstance(item, dict) else {}
    out: List[Dict[str, Any]] = []
    seen = set()
    for row in src.get("reviews") or []:
        if not isinstance(row, dict):
            continue
        text = _places_text(row.get("text")) or _text(row.get("review_text") or row.get("original_text"))
        if not text:
            continue
        key = re.sub(r"\s+", " ", text).strip().lower()[:240]
        if key in seen:
            continue
        seen.add(key)
        rating = row.get("rating")
        if isinstance(rating, dict):
            rating = rating.get("value")
        out.append({
            "rating": _int(rating),
            "text": text,
            "author": _text(row.get("author") or row.get("profile_name")) or None,
            "published": _text(row.get("published") or row.get("time_ago")) or None,
        })
        if len(out) >= 12:
            break
    if out:
        return out
    return reviews_from_places(src)


def heuristic_review_sentiment(
    reviews: Sequence[Dict[str, Any]],
    *,
    language_code: str = "es",
) -> Optional[Dict[str, Any]]:
    rows = [r for r in reviews if isinstance(r, dict) and _text(r.get("text"))]
    if not rows:
        return None
    spanish = not (language_code or "es").lower().startswith("en")
    pos = [_clip_review(_text(r.get("text"))) for r in rows if (_int(r.get("rating")) or 0) >= 4]
    neg = [_clip_review(_text(r.get("text"))) for r in rows if (_int(r.get("rating")) or 0) <= 2]
    if spanish:
        positive = ("En tus reseñas destacan esto: " + " ".join(pos[:3])) if pos else ""
        negative = ("Lo que más critican de tu marca: " + " ".join(neg[:3])) if neg else ""
    else:
        positive = ("People highlight this in your reviews: " + " ".join(pos[:3])) if pos else ""
        negative = ("What they criticize: " + " ".join(neg[:3])) if neg else ""
    if not positive and not negative:
        return None
    return {
        "positive": positive,
        "negative": negative,
        "review_sample": len(rows),
        "source": "heuristic",
    }


def _strip_json_fence(raw: str) -> str:
    text = (raw or "").strip()
    if not text.startswith("```"):
        return text
    lines = text.split("\n")
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines).strip()


def summarize_review_sentiment(
    reviews: Sequence[Dict[str, Any]],
    *,
    brand_name: str,
    language_code: str = "es",
) -> Optional[Dict[str, Any]]:
    rows = [r for r in reviews if isinstance(r, dict) and _text(r.get("text"))]
    if not rows:
        return None
    fallback = heuristic_review_sentiment(rows, language_code=language_code)
    if not (os.getenv("OPENAI_API_KEY") or "").strip():
        return fallback
    spanish = not (language_code or "es").lower().startswith("en")
    name = _text(brand_name) or ("tu marca" if spanish else "your brand")
    lines = []
    for row in rows[:10]:
        stars = _int(row.get("rating"))
        star_bit = f"{stars}/5" if stars is not None else "?"
        lines.append(f"- {star_bit}: {_clip_review(_text(row.get('text')), 420)}")
    if spanish:
        prompt = f"""Resume lo que dice la gente en reseñas de Google sobre {name}.

Reglas:
- Español, tuteo (tú/tu). Nunca usted ni vos.
- Habla de "tu marca".
- Solo lo que está en las reseñas. No inventes.
- JSON estricto, sin markdown: {{"positive":"...","negative":"..."}}
- positive: 2 a 4 frases con lo que destacan (atención, precio, calidad, rapidez, etc.). Si no hay positivas, "".
- negative: 2 a 4 frases con quejas concretas. Si no hay negativas, "".
- Párrafos corridos, concretos, sin marketing.

Reseñas:
{chr(10).join(lines)}"""
    else:
        prompt = f"""Summarize what people say in Google reviews about {name}.

Rules:
- English, second person ("your brand").
- Only what is in the reviews. Do not invent.
- Strict JSON, no markdown: {{"positive":"...","negative":"..."}}
- positive: 2 to 4 sentences on what they praise. If none, "".
- negative: 2 to 4 sentences with concrete complaints. If none, "".
- Plain, specific, no marketing.

Reviews:
{chr(10).join(lines)}"""
    try:
        from app.setup.ai_logic import _client

        from app.dashboard.analytics import openai_chat_output_limit_kwargs, openai_chat_sampling_kwargs

        response = _client().chat.completions.create(
            model=_SENTIMENT_MODEL,
            messages=[{"role": "user", "content": prompt}],
            **openai_chat_sampling_kwargs(0.2, model=_SENTIMENT_MODEL),
            **openai_chat_output_limit_kwargs(500, model=_SENTIMENT_MODEL),
        )
        record_openai_chat_response(response)
        raw = _strip_json_fence((response.choices[0].message.content or "").strip())
        data = json.loads(raw)
        if not isinstance(data, dict):
            return fallback
        positive = _text(data.get("positive"))
        negative = _text(data.get("negative"))
        if not positive and not negative:
            return fallback
        return {
            "positive": positive,
            "negative": negative,
            "review_sample": len(rows),
            "source": "openai",
        }
    except Exception as e:
        logger.warning("GMB sentiment summary failed: %s", e)
        return fallback


def _places_headers(field_mask: str) -> Dict[str, str]:
    return {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": _places_key(),
        "X-Goog-FieldMask": field_mask,
    }


def places_search_text(query: str, *, region_code: str = "", language_code: str = "es") -> List[Dict[str, Any]]:
    if not places_configured():
        return []
    body: Dict[str, Any] = {
        "textQuery": query,
        "pageSize": 10,
        "languageCode": (language_code or "es")[:8],
        "includePureServiceAreaBusinesses": True,
        "rankPreference": "RELEVANCE",
    }
    if region_code:
        body["regionCode"] = region_code[:2].upper()
    with httpx.Client(timeout=30.0) as http:
        response = http.post(PLACES_SEARCH_URL, headers=_places_headers(PLACES_SEARCH_MASK), json=body)
    if response.status_code >= 400:
        raise RuntimeError(f"Places searchText {response.status_code}: {(response.text or '')[:300]}")
    payload = response.json() if response.content else {}
    places = payload.get("places") if isinstance(payload, dict) else None
    return [p for p in (places or []) if isinstance(p, dict)]


def places_details(place_id: str, *, language_code: str = "es") -> Dict[str, Any]:
    pid = _text(place_id).split("/")[-1]
    if not pid or not places_configured():
        return {}
    params = {"languageCode": (language_code or "es")[:8]}
    url = PLACES_DETAILS_URL.format(place_id=pid)
    with httpx.Client(timeout=30.0) as http:
        response = http.get(url, headers=_places_headers(PLACES_DETAILS_MASK), params=params)
    if response.status_code >= 400:
        raise RuntimeError(f"Places details {response.status_code}: {(response.text or '')[:300]}")
    payload = response.json() if response.content else {}
    return payload if isinstance(payload, dict) else {}


def _hours_from_places(details: Dict[str, Any]) -> Dict[str, Any]:
    hours = details.get("regularOpeningHours") if isinstance(details.get("regularOpeningHours"), dict) else {}
    timetable: Dict[str, Any] = {day: None for day in _WEEKDAYS}
    for period in hours.get("periods") or []:
        if not isinstance(period, dict):
            continue
        open_at = period.get("open") if isinstance(period.get("open"), dict) else {}
        close_at = period.get("close") if isinstance(period.get("close"), dict) else {}
        day_idx = _int(open_at.get("day"))
        if day_idx is None or day_idx < 0 or day_idx > 6:
            continue
        slot = {
            "open": {"hour": _int(open_at.get("hour")) or 0, "minute": _int(open_at.get("minute")) or 0},
            "close": {"hour": _int(close_at.get("hour")) or 0, "minute": _int(close_at.get("minute")) or 0},
        }
        day = _WEEKDAYS[day_idx]
        if not isinstance(timetable[day], list):
            timetable[day] = []
        timetable[day].append(slot)
    if not any(isinstance(v, list) and v for v in timetable.values()):
        return {}
    status = _STATUS_FROM_PLACES.get(_text(details.get("businessStatus")), "")
    return {"work_hours": {"timetable": timetable, "current_status": status or None}}


def place_to_item(place: Dict[str, Any], details: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    src = dict(place or {})
    if details:
        src.update(details)
    pid = _text(src.get("id") or src.get("name")).split("/")[-1]
    url = _text(src.get("websiteUri"))
    types = [_text(t) for t in (src.get("types") or []) if _text(t)]
    primary = _places_text(src.get("primaryTypeDisplayName")) or (types[0].replace("_", " ") if types else "")
    extra = [t.replace("_", " ") for t in types[1:6] if t not in {"point_of_interest", "establishment"}]
    photos = src.get("photos") if isinstance(src.get("photos"), list) else []
    hours = _hours_from_places(src)
    status = _STATUS_FROM_PLACES.get(_text(src.get("businessStatus")), "")
    rating_value = _float(src.get("rating"))
    votes = _int(src.get("userRatingCount")) or 0
    item: Dict[str, Any] = {
        "title": _places_text(src.get("displayName")),
        "description": _places_text(src.get("editorialSummary")) or None,
        "category": primary or None,
        "additional_categories": extra,
        "place_id": pid or None,
        "address": _text(src.get("formattedAddress")) or None,
        "phone": _text(src.get("internationalPhoneNumber") or src.get("nationalPhoneNumber")) or None,
        "url": url or None,
        "domain": _host(url) or None,
        "total_photos": len(photos),
        "photos_is_sample": True,
        "is_claimed": None,
        "google_maps_uri": _text(src.get("googleMapsUri")) or None,
        "rating": {"value": rating_value, "votes_count": votes} if rating_value is not None or votes else None,
    }
    if hours:
        item["work_time"] = hours
    elif status:
        item["work_time"] = {"work_hours": {"current_status": status}}
    reviews = reviews_from_places(src)
    if reviews:
        item["reviews"] = reviews
    return item


def _merge_items(base: Dict[str, Any], extra: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    for key, value in extra.items():
        if value in (None, "", [], {}):
            continue
        if key == "photos_is_sample":
            continue
        if key == "rating" and isinstance(value, dict) and isinstance(out.get("rating"), dict):
            merged = dict(out["rating"])
            merged.update({k: v for k, v in value.items() if v not in (None, "")})
            out["rating"] = merged
            continue
        if key == "total_photos":
            out[key] = value
            out["photos_is_sample"] = False
            continue
        if key == "reviews":
            if isinstance(value, list) and value:
                out[key] = value
            continue
        out[key] = value
    return out


def _dfs_is_no_results(message: str) -> bool:
    low = _text(message).lower()
    return any(token in low for token in _DFS_NO_RESULTS)


def _dfs_task_error(data: Optional[dict]) -> str:
    if not data:
        return "DataForSEO no respondió."
    if data.get("status_code") != 20000:
        msg = _text(data.get("status_message")) or "Error de DataForSEO."
        return "" if _dfs_is_no_results(msg) else msg
    tasks = data.get("tasks") or []
    if not tasks or not isinstance(tasks[0], dict):
        return "DataForSEO no devolvió resultados."
    task = tasks[0]
    if task.get("status_code") != 20000:
        msg = _text(task.get("status_message")) or f"Error DataForSEO {task.get('status_code')}."
        return "" if _dfs_is_no_results(msg) else msg
    return ""


def fetch_my_business_info(keyword: str, location_code: int, language_code: str) -> Dict[str, Any]:
    if not dfs.configured():
        raise RuntimeError("DATAFORSEO_LOGIN/PASSWORD no configuradas")
    payload = {
        "keyword": keyword,
        "location_code": int(location_code),
        "language_code": (language_code or "en")[:8],
    }
    data = dfs._post_json(INFO_PATH, [payload], timeout=60.0)
    err = _dfs_task_error(data)
    if err:
        raise RuntimeError(err)
    if not data:
        return {"items": [], "check_url": "", "cost_usd": None, "location_code": int(location_code), "language_code": language_code}
    tasks = data.get("tasks") or []
    task = tasks[0] if tasks and isinstance(tasks[0], dict) else {}
    result = (task.get("result") or [None])[0]
    if not isinstance(result, dict):
        return {
            "items": [],
            "check_url": "",
            "cost_usd": _float(data.get("cost")) if data.get("cost") is not None else _float(task.get("cost")),
            "location_code": int(location_code),
            "language_code": language_code,
        }
    items = [it for it in (result.get("items") or []) if isinstance(it, dict)]
    return {
        "items": items,
        "check_url": _text(result.get("check_url")),
        "cost_usd": _float(data.get("cost")) if data.get("cost") is not None else _float(task.get("cost")),
        "location_code": _int(result.get("location_code")) or int(location_code),
        "language_code": _text(result.get("language_code")) or language_code,
    }


def _dfs_locations(country_iso: str) -> List[Tuple[int, str]]:
    loc, lang = dfs.ads_location_language(country_iso)
    out = [(loc, lang)]
    if loc != 2840:
        out.append((2840, "en"))
    return out


def _brand_names(brand: Any) -> List[str]:
    names = [_text(getattr(brand, "official_name", None))]
    for row in getattr(brand, "variations", None) or []:
        names.append(_text(getattr(row, "variation", row)))
    return [n for n in names if n]


def _place_id_of(item: Optional[Dict[str, Any]]) -> str:
    return _text((item or {}).get("place_id")).split("/")[-1]


def _excluded_ids(values: Sequence[str]) -> List[str]:
    out: List[str] = []
    seen = set()
    for raw in values or []:
        pid = _text(raw).split("/")[-1]
        if not pid or pid in seen:
            continue
        seen.add(pid)
        out.append(pid)
    return out


def _without_excluded(items: Sequence[Dict[str, Any]], excluded: Sequence[str]) -> List[Dict[str, Any]]:
    skip = set(excluded or [])
    if not skip:
        return [it for it in items if isinstance(it, dict)]
    return [it for it in items if isinstance(it, dict) and _place_id_of(it) not in skip]


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load_profile_cache(brand: Any) -> Dict[str, Any]:
    raw = getattr(brand, "gmb_profile_cache", None)
    if not isinstance(raw, dict):
        return {"version": _CACHE_VERSION, "updated_at": None, "excluded_place_ids": [], "result": None}
    excluded = _excluded_ids(raw.get("excluded_place_ids") or [])
    result = raw.get("result") if isinstance(raw.get("result"), dict) else None
    return {
        "version": _CACHE_VERSION,
        "updated_at": _text(raw.get("updated_at")) or None,
        "excluded_place_ids": excluded,
        "result": result,
    }


def save_profile_cache(
    db: Any,
    brand: Any,
    *,
    result: Optional[Dict[str, Any]] = None,
    excluded_place_ids: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    cache = load_profile_cache(brand)
    if excluded_place_ids is not None:
        cache["excluded_place_ids"] = _excluded_ids(excluded_place_ids)
    if result is not None:
        cache["result"] = result
    cache["updated_at"] = _now_iso()
    cache["version"] = _CACHE_VERSION
    brand.gmb_profile_cache = cache
    try:
        flag_modified(brand, "gmb_profile_cache")
    except Exception:
        pass
    if db is not None:
        db.add(brand)
        db.commit()
    return cache


def _empty_result(brand: Any, *, country_iso: str, keyword: str, queries: Sequence[str], cost_usd: Optional[float]) -> Dict[str, Any]:
    return {
        "found": False,
        "brand_id": getattr(brand, "id", None),
        "brand_url": getattr(brand, "url", None),
        "country_iso": country_iso,
        "keyword": keyword,
        "source": None,
        "queries_tried": list(queries),
        "location_code": None,
        "language_code": None,
        "cost_usd": cost_usd,
        "candidates": [],
        "profile": None,
        "recommendations": [{"id": "no_listing", "severity": "high", "params": {}}],
    }


def _lookup_places(
    queries: Sequence[str],
    *,
    country_iso: str,
    language_code: str,
    brand_domain: str,
    names: Sequence[str],
    explicit_place_id: str = "",
    exclude_place_ids: Sequence[str] = (),
) -> Tuple[List[Dict[str, Any]], List[str], Optional[Dict[str, Any]]]:
    tried: List[str] = []
    hits: List[Dict[str, Any]] = []
    excluded = set(_excluded_ids(exclude_place_ids))
    if explicit_place_id:
        tried.append(f"place_id:{explicit_place_id}")
        try:
            details = places_details(explicit_place_id, language_code=language_code)
        except RuntimeError:
            details = {}
        if details:
            return [place_to_item(details, details)], tried, details
        return [], tried, None

    seen_ids = set()
    for idx, query in enumerate(queries[:5]):
        region = country_iso if idx == 0 else ""
        label = f"places:{query}" + (f"@{region}" if region else "")
        tried.append(label)
        try:
            places = places_search_text(query, region_code=region, language_code=language_code)
        except RuntimeError as e:
            msg = str(e)
            if " 401:" in msg or " 403:" in msg:
                raise
            continue
        for place in places:
            pid = _text(place.get("id") or place.get("name")).split("/")[-1]
            if not pid or pid in seen_ids or pid in excluded:
                continue
            seen_ids.add(pid)
            hits.append(place_to_item(place))
        picked, reason = pick_item(hits, brand_domain=brand_domain, names=names)
        if picked and reason in {"domain", "title"}:
            break

    if not hits:
        return [], tried, None
    item, _reason = pick_item(hits, brand_domain=brand_domain, names=names)
    details = {}
    if item:
        try:
            details = places_details(_text(item.get("place_id")), language_code=language_code)
        except RuntimeError:
            details = {}
    if details and item:
        detailed = place_to_item(item, details)
        pid = _text(detailed.get("place_id"))
        hits = [detailed if _text(h.get("place_id")) == pid else h for h in hits]
    return hits, tried, details if details else None


def analyze_brand(
    brand: Any,
    *,
    keyword: str = "",
    country_iso: str = "",
    exclude_place_ids: Sequence[str] = (),
) -> Dict[str, Any]:
    cc = (_text(country_iso) or _text(getattr(brand, "country_iso", None)) or "US").upper()[:2]
    loc, lang = dfs.ads_location_language(cc)
    queries = search_queries_for_brand(brand, keyword)
    if not queries:
        raise ValueError("La marca no tiene nombre ni dominio para buscar en Maps.")
    primary = queries[0]
    brand_domain = domain_from_brand_url(getattr(brand, "url", "") or "")
    names = _brand_names(brand)
    explicit_pid = _explicit_place_id(keyword)
    explicit_cid = _explicit_cid(keyword)
    excluded = [pid for pid in _excluded_ids(exclude_place_ids) if pid != explicit_pid]
    queries_tried: List[str] = []
    cost_usd = 0.0
    source_parts: List[str] = []
    places_items: List[Dict[str, Any]] = []
    places_details_raw: Optional[Dict[str, Any]] = None
    location_code = loc
    language_code = lang

    if not places_configured() and not dfs.configured():
        raise RuntimeError("Configurá GOOGLE_PLACES_API_KEY o DATAFORSEO_LOGIN/PASSWORD")
    if places_configured() and not explicit_cid:
        places_items, places_tried, places_details_raw = _lookup_places(
            queries,
            country_iso=cc,
            language_code=lang,
            brand_domain=brand_domain,
            names=names,
            explicit_place_id=explicit_pid,
            exclude_place_ids=excluded,
        )
        queries_tried.extend(places_tried)
        places_items = _without_excluded(places_items, excluded)
        if places_items:
            source_parts.append("places")

    dfs_items: List[Dict[str, Any]] = []
    dfs_check_url = ""
    if dfs.configured():
        dfs_keywords: List[str] = []
        picked_place = None
        if places_items:
            picked_place, _ = pick_item(places_items, brand_domain=brand_domain, names=names)
            pid = _text((picked_place or {}).get("place_id"))
            if pid:
                dfs_keywords.append(f"place_id:{pid}")
        if explicit_cid:
            dfs_keywords.append(f"cid:{explicit_cid}")
        if not dfs_keywords:
            dfs_keywords.extend(queries[:2])
        locations = _dfs_locations(cc)
        for dfs_kw in dfs_keywords:
            found_here = False
            for loc_code, loc_lang in locations:
                label = f"dfs:{dfs_kw}@{loc_code}"
                queries_tried.append(label)
                fetched = fetch_my_business_info(dfs_kw, loc_code, loc_lang)
                if fetched.get("cost_usd") is not None:
                    cost_usd += float(fetched["cost_usd"] or 0)
                if fetched.get("items"):
                    filtered = _without_excluded(fetched["items"], excluded)
                    if not filtered:
                        continue
                    dfs_items = filtered
                    dfs_check_url = fetched.get("check_url") or ""
                    location_code = fetched.get("location_code") or loc_code
                    language_code = fetched.get("language_code") or loc_lang
                    source_parts.append("dataforseo")
                    found_here = True
                    break
            if found_here:
                break

    places_pick, places_reason = pick_item(places_items, brand_domain=brand_domain, names=names) if places_items else (None, "")
    dfs_pick, dfs_reason = pick_item(dfs_items, brand_domain=brand_domain, names=names) if dfs_items else (None, "")
    item = None
    match_reason = ""
    if dfs_pick and places_pick:
        same = _text(dfs_pick.get("place_id")) == _text(places_pick.get("place_id"))
        if same:
            item = _merge_items(places_pick, dfs_pick)
            match_reason = places_reason if places_reason != "first" else dfs_reason
        elif places_reason in {"domain", "title"} and dfs_reason == "first":
            item = places_pick
            match_reason = places_reason
            source_parts = [p for p in source_parts if p != "dataforseo"]
            dfs_check_url = ""
        else:
            item = dfs_pick
            match_reason = dfs_reason
    elif dfs_pick:
        item = dfs_pick
        match_reason = dfs_reason
    elif places_pick:
        item = places_pick
        match_reason = places_reason
    else:
        return _empty_result(brand, country_iso=cc, keyword=primary, queries=queries_tried or queries, cost_usd=cost_usd or None)

    maps_url = _text(item.get("google_maps_uri")) or dfs_check_url
    profile = profile_from_item(
        item,
        check_url=maps_url,
        match_reason=match_reason,
        brand_domain=brand_domain,
    )
    reviews = reviews_from_item(item)
    if not reviews:
        reviews = reviews_from_places(places_details_raw if places_configured() else None)
    if not reviews and places_configured() and _text(item.get("place_id")):
        try:
            review_details = places_details(_text(item.get("place_id")), language_code=language_code)
        except RuntimeError:
            review_details = {}
        reviews = reviews_from_places(review_details)
    profile["sentiment"] = summarize_review_sentiment(
        reviews,
        brand_name=profile.get("title") or (names[0] if names else ""),
        language_code=language_code,
    )
    candidates = []
    picked_id = _text(item.get("place_id"))
    for it in (places_items or dfs_items)[:8]:
        if _text(it.get("place_id")) == picked_id:
            continue
        if not pick_item([it], brand_domain=brand_domain, names=names)[0]:
            continue
        candidates.append({
            "title": _text(it.get("title")),
            "address": _text(it.get("address")),
            "domain": _host(_text(it.get("domain") or it.get("url"))),
            "place_id": _text(it.get("place_id")),
        })
        if len(candidates) >= 5:
            break
    source = "+".join(dict.fromkeys(source_parts)) or None
    return {
        "found": True,
        "brand_id": getattr(brand, "id", None),
        "brand_url": getattr(brand, "url", None),
        "country_iso": cc,
        "keyword": primary,
        "source": source,
        "queries_tried": queries_tried,
        "location_code": location_code,
        "language_code": language_code,
        "cost_usd": round(cost_usd, 6) if cost_usd else None,
        "candidates": candidates,
        "profile": profile,
    }

