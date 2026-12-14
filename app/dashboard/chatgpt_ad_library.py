"""Normalización e ingesta trazable de anuncios de ChatGPT devueltos por Cloro."""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import struct
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from app.dashboard.chatgpt_ad_categories import classify_ad_category
from app.dashboard.models import (
    ChatgptAd,
    ChatgptAdAdvertiser,
    ChatgptAdAsset,
    ChatgptAdImpression,
)

logger = logging.getLogger(__name__)

# Únicos parámetros que variaron entre impresiones del mismo creativo en el
# spike MX del 2026-08-15. No ampliar sin evidencia en datos reales.
VOLATILE_DESTINATION_PARAMS = frozenset({"olref", "oppref"})
REPEAT_IMPRESSION_LIMIT = 3
MAX_ASSET_BYTES = 12 * 1024 * 1024
JUNK_AD_TITLES = frozenset(
    {
        "más opciones",
        "mas opciones",
        "more options",
        "more info",
        "más información",
        "mas informacion",
        "see more",
        "ver más",
        "ver mas",
        "ocultar",
        "hide",
        "hide ad",
        "why this ad",
        "por qué este anuncio",
        "por que este anuncio",
        "report ad",
        "reportar",
        "compartir",
        "share",
        "copiar",
        "copy",
    }
)


def is_junk_ad_title(title: Any) -> bool:
    raw = unicodedata.normalize("NFKD", str(title or ""))
    stripped = "".join(ch for ch in raw if not unicodedata.combining(ch))
    key = re.sub(r"\s+", " ", stripped).strip().casefold()
    return bool(key) and key in JUNK_AD_TITLES


JUNK_DESTINATION_HOSTS = frozenset(
    {
        "w3.org",
        "www.w3.org",
        "schema.org",
        "www.schema.org",
    }
)
CLICK_DESTINATION_PARAM_KEYS = frozenset(
    {
        "u",
        "url",
        "dest",
        "destination",
        "target_url",
        "redirect_url",
        "redir",
        "to",
        "adurl",
        "ad_url",
        "landing_url",
        "final_url",
        "dest_url",
        "r",
        "ru",
    }
)
_DOMAIN_NAME_RE = re.compile(r"^[\w-]+\.[a-z]{2,24}$", re.IGNORECASE)
_HOST_BRAND_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(^|\.)check24\.", re.I), "CHECK24"),
    (re.compile(r"(^|\.)compramostucoche\.es$", re.I), "Compramos tu coche"),
    (re.compile(r"endesa", re.I), "Endesa"),
    (re.compile(r"(^|\.)guork\.", re.I), "Guork"),
    (re.compile(r"(^|\.)movavi\.com$", re.I), "Movavi"),
    (re.compile(r"(^|\.)sent\.dm$", re.I), "Sent"),
    (re.compile(r"(^|\.)automatizarconia\.com$", re.I), "Automatizar con IA"),
    (re.compile(r"(^|\.)octopods\.io$", re.I), "Octopods"),
    (re.compile(r"(^|\.)santalucia\.es$", re.I), "Santalucía"),
    (re.compile(r"(^|\.)tradeint\.com$", re.I), "TradeInt"),
    (re.compile(r"(^|\.)nassaunationalcable\.com$", re.I), "Nassau National Cable"),
    (re.compile(r"(^|\.)jotform\.com$", re.I), "Jotform"),
)


def is_junk_destination_url(url: Any) -> bool:
    host = advertiser_domain(url)
    if host in JUNK_DESTINATION_HOSTS or host.endswith(".w3.org"):
        return True
    raw = str(url or "").strip().lower()
    return "w3.org/2000/svg" in raw or "w3.org/1999/xhtml" in raw or "w3.org/1999/xlink" in raw


def looks_like_domain_name(value: Any) -> bool:
    raw = str(value or "").strip()
    if not raw or "://" in raw or "/" in raw or " " in raw:
        return False
    return bool(_DOMAIN_NAME_RE.fullmatch(raw))


def unwrap_click_destination(url: Any) -> str:
    """Si el click pasa por un wrapper (OpenAI/ads), usa el landing real."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    candidate = raw if "://" in raw else f"https://{raw}"
    try:
        parts = urlsplit(candidate)
        pairs = parse_qsl(parts.query, keep_blank_values=True)
    except ValueError:
        return raw
    for key, value in pairs:
        if key.casefold() not in CLICK_DESTINATION_PARAM_KEYS:
            continue
        inner = str(value or "").strip()
        if not inner:
            continue
        if is_junk_destination_url(inner):
            continue
        host = advertiser_domain(inner)
        if not host or host in {"chatgpt.com", "chat.openai.com", "openai.com"}:
            continue
        return inner
    return raw


PENDING_DEST_SUFFIX = ".pending.invalid"


def pending_advertiser_domain(brand_name: Any, title: Any) -> str:
    raw = normalize_text(brand_name) or normalize_text(title) or "ad"
    slug = re.sub(r"[^a-z0-9]+", "-", raw).strip("-")[:48] or "ad"
    return f"{slug}{PENDING_DEST_SUFFIX}"


def is_pending_destination_host(host: Any) -> bool:
    h = advertiser_domain(host) or str(host or "").strip().lower()
    return h.endswith(PENDING_DEST_SUFFIX) or h == "pending.invalid"


def brand_name_from_host(host: Any) -> str:
    """Marca visible a partir del host de destino, no del menú ⋮ de ChatGPT."""
    h = advertiser_domain(host)
    if not h or is_pending_destination_host(h):
        return ""
    for pattern, name in _HOST_BRAND_RULES:
        if pattern.search(h):
            return name
    labels = [part for part in h.split(".") if part]
    if len(labels) >= 3 and labels[-1] in {"uk", "au"} and labels[-2] in {"co", "com", "net", "org"}:
        label = labels[-3]
    elif len(labels) >= 2:
        label = labels[-2]
    else:
        return h
    return re.sub(r"[-_]+", " ", label).title()


def choose_advertiser_name(brand_name: Any, domain: str, title: Any) -> str:
    host = advertiser_domain(domain)
    from_host = brand_name_from_host(host)
    if from_host:
        return from_host
    name = str(brand_name or "").strip()
    if name and not is_junk_ad_title(name):
        if not looks_like_domain_name(name):
            return name
        if advertiser_domain(name) == host:
            return name
    title_text = str(title or "").strip()
    if title_text and not looks_like_domain_name(title_text) and not is_junk_ad_title(title_text):
        first = title_text.split()[0]
        if first and not looks_like_domain_name(first):
            return first if len(first) <= 40 else host
    return host


@dataclass(frozen=True)
class AdIngestContext:
    prompt_text: str
    country: str
    captured_at: datetime
    prompt_id: Optional[str] = None
    run_id: Optional[str] = None
    source_response_id: Optional[str] = None


@dataclass(frozen=True)
class FetchedAsset:
    content: bytes
    mime: str
    source_url: str
    width: Optional[int] = None
    height: Optional[int] = None

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.content).hexdigest()


@dataclass(frozen=True)
class NormalizedAdCard:
    advertiser_domain: str
    advertiser_name: str
    favicon_url: Optional[str]
    title: str
    body: Optional[str]
    dest_url_raw: str
    dest_url_normalized: str
    image_url: Optional[str]
    fingerprint: str
    ads_response_index: Optional[int]
    rendered: Optional[bool]
    visibility: Optional[str]
    card_index: int
    raw_ad: Dict[str, Any]


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def normalize_text(value: Any) -> str:
    """NFKC + espacios estables + casefold para claves, sin perder el original."""
    normalized = unicodedata.normalize("NFKC", str(value or ""))
    return re.sub(r"\s+", " ", normalized).strip().casefold()


def advertiser_domain(url: Any) -> str:
    raw = str(url or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = f"https://{raw}"
    try:
        host = (urlsplit(raw).hostname or "").rstrip(".").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def normalize_destination_url(url: Any) -> str:
    """Canonicaliza estructura y quita solo parámetros volátiles demostrados."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = f"https://{raw}"
    try:
        parts = urlsplit(raw)
        scheme = (parts.scheme or "https").lower()
        host = (parts.hostname or "").rstrip(".").lower()
        if host.startswith("www."):
            host = host[4:]
        if not host:
            return raw
        try:
            port = parts.port
        except ValueError:
            return raw
        default_port = (scheme == "https" and port == 443) or (scheme == "http" and port == 80)
        netloc = host if not port or default_port else f"{host}:{port}"
        path = parts.path.rstrip("/")
        query_pairs = [
            (key, value)
            for key, value in parse_qsl(parts.query, keep_blank_values=True)
            if key.casefold() not in VOLATILE_DESTINATION_PARAMS
        ]
        query_pairs.sort(key=lambda item: (item[0].casefold(), item[0], item[1]))
        return urlunsplit((scheme, netloc, path, urlencode(query_pairs, doseq=True), ""))
    except ValueError:
        return raw


def ad_fingerprint(domain: str, title: Any, dest_url_normalized: str) -> str:
    payload = f"{advertiser_domain(domain)}|{normalize_text(title)}|{dest_url_normalized}"
    return _sha256_text(payload)


def prompt_identity(prompt_id: Optional[str], prompt_text: str) -> str:
    return _sha256_text(f"{prompt_id or ''}|{normalize_text(prompt_text)}")


def iter_normalized_ads(ads: Any) -> Iterable[NormalizedAdCard]:
    """Convierte cada card de result.ads en un creativo, preservando el ad crudo."""
    if not isinstance(ads, list):
        return
    for ad_index, ad in enumerate(ads):
        if not isinstance(ad, dict):
            continue
        brand = ad.get("brand") if isinstance(ad.get("brand"), dict) else {}
        cards = ad.get("cards") if isinstance(ad.get("cards"), list) else []
        for card_index, card in enumerate(cards):
            if not isinstance(card, dict):
                continue
            card_url = unwrap_click_destination(card.get("url") or "")
            brand_url = unwrap_click_destination(brand.get("url") or "")
            dest_raw = card_url or brand_url
            if is_junk_destination_url(dest_raw) and brand_url and not is_junk_destination_url(brand_url):
                dest_raw = brand_url
            if is_junk_destination_url(dest_raw) and card_url and not is_junk_destination_url(card_url):
                dest_raw = card_url
            title = str(card.get("title") or "").strip()
            brand_domain = advertiser_domain(brand_url)
            dest_domain = advertiser_domain(dest_raw)
            if brand_domain and not is_junk_destination_url(brand_url):
                domain = brand_domain
            else:
                domain = dest_domain
            dest_normalized = normalize_destination_url(dest_raw)
            if is_junk_ad_title(title):
                logger.warning("Ad omitido por título de UI ChatGPT: %r", title)
                continue
            if not title:
                logger.warning("Ad Cloro omitido por título vacío: url=%r", dest_raw)
                continue
            if is_junk_destination_url(dest_raw) or is_junk_destination_url(dest_normalized):
                dest_raw = ""
                dest_normalized = ""
                dest_domain = ""
                domain = brand_domain if brand_domain and not is_junk_destination_url(brand_url) else ""
            if not dest_normalized:
                domain = pending_advertiser_domain(brand.get("name") or title, title)
            elif not domain:
                logger.warning(
                    "Ad Cloro omitido por dominio faltante: title=%r url=%r",
                    title,
                    dest_raw,
                )
                continue
            response_index = ad.get("adsResponseIndex")
            try:
                response_index = int(response_index) if response_index is not None else ad_index
            except (TypeError, ValueError):
                response_index = ad_index
            rendered = ad.get("rendered") if isinstance(ad.get("rendered"), bool) else None
            visibility = str(ad.get("visibility") or "").strip().lower() or None
            yield NormalizedAdCard(
                advertiser_domain=domain,
                advertiser_name=choose_advertiser_name(brand.get("name"), domain, title),
                favicon_url=str(brand.get("favicon") or "").strip() or None,
                title=title,
                body=str(card.get("body") or "").strip() or None,
                dest_url_raw=dest_raw,
                dest_url_normalized=dest_normalized,
                image_url=str(card.get("image") or "").strip() or None,
                fingerprint=ad_fingerprint(domain, title, dest_normalized),
                ads_response_index=response_index,
                rendered=rendered,
                visibility=visibility,
                card_index=card_index,
                raw_ad=ad,
            )


def _image_dimensions(content: bytes, mime: str) -> tuple[Optional[int], Optional[int]]:
    try:
        if content.startswith(b"\x89PNG\r\n\x1a\n") and len(content) >= 24:
            return struct.unpack(">II", content[16:24])
        if mime in ("image/jpeg", "image/jpg") or content.startswith(b"\xff\xd8"):
            cursor = 2
            while cursor + 9 < len(content):
                if content[cursor] != 0xFF:
                    cursor += 1
                    continue
                marker = content[cursor + 1]
                cursor += 2
                if marker in (0xD8, 0xD9):
                    continue
                segment_length = struct.unpack(">H", content[cursor : cursor + 2])[0]
                if marker in range(0xC0, 0xC4):
                    height, width = struct.unpack(">HH", content[cursor + 3 : cursor + 7])
                    return width, height
                cursor += segment_length
        if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
            kind = content[12:16]
            if kind == b"VP8X" and len(content) >= 30:
                return (
                    1 + int.from_bytes(content[24:27], "little"),
                    1 + int.from_bytes(content[27:30], "little"),
                )
            if kind == b"VP8L" and len(content) >= 25:
                bits = int.from_bytes(content[21:25], "little")
                return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    except (IndexError, struct.error, ValueError):
        pass
    return None, None


def fetch_asset(source_url: str) -> FetchedAsset:
    """Capa sustituible de assets: soporta data URI y HTTP sin dependencias nuevas."""
    if source_url.startswith("data:"):
        header, encoded = source_url.split(",", 1)
        metadata = header[5:].split(";")
        mime = metadata[0] or "application/octet-stream"
        content = base64.b64decode(encoded, validate=True) if "base64" in metadata[1:] else encoded.encode()
        stored_source = f"data:{mime};base64"
    else:
        with httpx.Client(timeout=30.0, follow_redirects=True) as client:
            response = client.get(source_url)
            response.raise_for_status()
            content = response.content
            mime = (response.headers.get("content-type") or "application/octet-stream").split(";", 1)[0].strip()
        stored_source = source_url
    if not content:
        raise ValueError("asset vacío")
    if len(content) > MAX_ASSET_BYTES:
        raise ValueError(f"asset supera {MAX_ASSET_BYTES} bytes")
    width, height = _image_dimensions(content, mime)
    return FetchedAsset(content=content, mime=mime, source_url=stored_source, width=width, height=height)


class SqlAlchemyAdRepository:
    def __init__(self, db: Any):
        self.db = db

    def get_advertiser(self, domain: str) -> Optional[ChatgptAdAdvertiser]:
        return self.db.query(ChatgptAdAdvertiser).filter_by(domain=domain).one_or_none()

    def get_ad(self, fingerprint: str) -> Optional[ChatgptAd]:
        return self.db.query(ChatgptAd).filter_by(fingerprint=fingerprint).one_or_none()

    def get_asset(self, sha256: str) -> Optional[ChatgptAdAsset]:
        return self.db.query(ChatgptAdAsset).filter_by(sha256=sha256).one_or_none()

    def get_impression(self, dedupe_key: str) -> Optional[ChatgptAdImpression]:
        return self.db.query(ChatgptAdImpression).filter_by(dedupe_key=dedupe_key).one_or_none()

    def has_prompt(self, ad_id: str, prompt_key: str) -> bool:
        return (
            self.db.query(ChatgptAdImpression.id)
            .filter_by(ad_id=ad_id, prompt_key=prompt_key)
            .first()
            is not None
        )

    def add(self, value: Any) -> None:
        self.db.add(value)

    def flush(self) -> None:
        self.db.flush()

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()


def _earliest(current: datetime, candidate: datetime) -> datetime:
    return candidate if candidate < current else current


def _latest(current: datetime, candidate: datetime) -> datetime:
    return candidate if candidate > current else current


def _load_asset(
    repo: Any,
    source_url: Optional[str],
    asset_loader: Callable[[str], FetchedAsset],
    stats: Dict[str, int],
) -> Optional[ChatgptAdAsset]:
    if not source_url:
        return None
    try:
        fetched = asset_loader(source_url)
        existing = repo.get_asset(fetched.sha256)
        if existing is not None:
            return existing
        asset = ChatgptAdAsset(
            id=str(uuid.uuid4()),
            sha256=fetched.sha256,
            mime=fetched.mime,
            bytes=fetched.content,
            width=fetched.width,
            height=fetched.height,
            source_url=fetched.source_url,
            fetched_at=datetime.now(timezone.utc),
        )
        repo.add(asset)
        repo.flush()
        stats["assets_new"] += 1
        return asset
    except Exception as exc:
        stats["asset_errors"] += 1
        logger.warning("No se pudo espejar asset %s: %s", source_url[:160], exc)
        return None


def _dedupe_key(card: NormalizedAdCard, context: AdIngestContext) -> str:
    source = context.source_response_id or "|".join(
        (
            context.run_id or "",
            context.prompt_id or "",
            normalize_text(context.prompt_text),
            context.captured_at.astimezone(timezone.utc).isoformat(),
        )
    )
    return _sha256_text(
        f"{source}|{card.fingerprint}|{card.ads_response_index}|{card.card_index}"
    )


def ingest_cloro_ads(
    ads: Any,
    context: AdIngestContext,
    *,
    db: Any = None,
    repository: Any = None,
    asset_loader: Callable[[str], FetchedAsset] = fetch_asset,
    commit: bool = True,
) -> Dict[str, int]:
    """Normaliza y persiste result.ads. Reprocesar la misma fuente es idempotente."""
    if repository is None:
        if db is None:
            raise ValueError("Se requiere db o repository")
        repository = SqlAlchemyAdRepository(db)
    repo = repository
    captured_at = context.captured_at
    if captured_at.tzinfo is None:
        captured_at = captured_at.replace(tzinfo=timezone.utc)
    country = (context.country or "").strip().upper()
    if len(country) != 2 or not country.isalpha():
        raise ValueError("country debe ser ISO-2")
    prompt_text = (context.prompt_text or "").strip()
    if not prompt_text:
        raise ValueError("prompt_text es obligatorio")
    prompt_key = prompt_identity(context.prompt_id, prompt_text)
    stats = {
        "cards_seen": 0,
        "advertisers_new": 0,
        "ads_new": 0,
        "ads_known": 0,
        "impressions_new": 0,
        "impressions_duplicate": 0,
        "ads_repeated": 0,
        "assets_new": 0,
        "asset_errors": 0,
    }
    try:
        for card in iter_normalized_ads(ads):
            stats["cards_seen"] += 1
            advertiser = repo.get_advertiser(card.advertiser_domain)
            if advertiser is None:
                advertiser = ChatgptAdAdvertiser(
                    id=str(uuid.uuid4()),
                    domain=card.advertiser_domain,
                    name=card.advertiser_name,
                    first_seen_at=captured_at,
                    last_seen_at=captured_at,
                    ads_count=0,
                    countries=[country],
                )
                repo.add(advertiser)
                repo.flush()
                stats["advertisers_new"] += 1
            else:
                advertiser.name = card.advertiser_name or advertiser.name
                advertiser.first_seen_at = _earliest(advertiser.first_seen_at, captured_at)
                advertiser.countries = sorted(set(advertiser.countries or []) | {country})

            favicon = _load_asset(repo, card.favicon_url, asset_loader, stats)
            if favicon is not None:
                advertiser.favicon_asset_id = favicon.id

            pending_fp = ad_fingerprint(
                pending_advertiser_domain(card.advertiser_name, card.title),
                card.title,
                "",
            )
            ad = repo.get_ad(card.fingerprint)
            if ad is None and card.dest_url_normalized and pending_fp != card.fingerprint:
                ad = repo.get_ad(pending_fp)
            image = _load_asset(repo, card.image_url, asset_loader, stats)
            category = classify_ad_category(
                title=card.title,
                body=card.body,
                destination_url=card.dest_url_normalized,
                advertiser_name=advertiser.name,
                advertiser_domain=advertiser.domain,
            )
            if ad is None:
                ad = ChatgptAd(
                    id=str(uuid.uuid4()),
                    fingerprint=card.fingerprint,
                    advertiser_id=advertiser.id,
                    title=card.title,
                    body=card.body,
                    dest_url_normalized=card.dest_url_normalized,
                    dest_url_raw_sample=card.dest_url_raw,
                    category=category,
                    image_asset_id=image.id if image else None,
                    image_sha256=image.sha256 if image else None,
                    countries=[country],
                    first_seen_at=captured_at,
                    last_seen_at=captured_at,
                    impressions_total=0,
                    impressions_rendered=0,
                    prompts_seen_count=0,
                    status="active",
                )
                repo.add(ad)
                repo.flush()
                advertiser.ads_count += 1
                stats["ads_new"] += 1
            else:
                if card.dest_url_normalized and not str(ad.dest_url_normalized or "").strip():
                    pending_adv = repo.get_advertiser(
                        pending_advertiser_domain(card.advertiser_name, card.title)
                    )
                    if pending_adv is not None and pending_adv.id != advertiser.id:
                        pending_adv.ads_count = max(0, int(pending_adv.ads_count or 0) - 1)
                        advertiser.ads_count = int(advertiser.ads_count or 0) + 1
                    ad.advertiser_id = advertiser.id
                    ad.dest_url_normalized = card.dest_url_normalized
                    ad.dest_url_raw_sample = card.dest_url_raw
                    ad.fingerprint = card.fingerprint
                ad.first_seen_at = _earliest(ad.first_seen_at, captured_at)
                ad.countries = sorted(set(ad.countries or []) | {country})
                ad.category = category
                if image is not None and image.sha256 != ad.image_sha256:
                    ad.image_asset_id = image.id
                    ad.image_sha256 = image.sha256
                stats["ads_known"] += 1
                if int(ad.impressions_total or 0) >= REPEAT_IMPRESSION_LIMIT:
                    stats["ads_repeated"] += 1
                    continue

            dedupe_key = _dedupe_key(card, context)
            if repo.get_impression(dedupe_key) is not None:
                stats["impressions_duplicate"] += 1
                continue
            advertiser.last_seen_at = _latest(advertiser.last_seen_at, captured_at)
            ad.last_seen_at = _latest(ad.last_seen_at, captured_at)
            prompt_was_seen = repo.has_prompt(ad.id, prompt_key)
            impression = ChatgptAdImpression(
                id=str(uuid.uuid4()),
                ad_id=ad.id,
                run_id=context.run_id,
                prompt_text=prompt_text,
                prompt_id=context.prompt_id,
                prompt_key=prompt_key,
                dedupe_key=dedupe_key,
                country=country,
                captured_at=captured_at,
                ads_response_index=card.ads_response_index,
                rendered=card.rendered,
                visibility=card.visibility,
                dest_url_raw=card.dest_url_raw,
                raw_json=json.loads(json.dumps(card.raw_ad, ensure_ascii=False)),
            )
            repo.add(impression)
            repo.flush()
            ad.impressions_total += 1
            if card.rendered is True:
                ad.impressions_rendered += 1
            if not prompt_was_seen:
                ad.prompts_seen_count += 1
            stats["impressions_new"] += 1
        if commit:
            repo.commit()
        return stats
    except Exception:
        repo.rollback()
        raise
