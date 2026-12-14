"""Royalty-free stock and real YouTube videos for content-studio articles."""
from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import quote_plus, urlencode
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)

_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
_YT_ID = re.compile(r"(?:watch\?v=|/shorts/|youtu\.be/)([\w-]{11})")
_YT_JSON = re.compile(r'"videoId":"([\w-]{11})"')
_YT_RENDERER = re.compile(r'"videoRenderer":\{"videoId":"([\w-]{11})"')
_YT_SHORTS = re.compile(r'"reelWatchEndpoint"[^}]{0,120}"videoId":"([\w-]{11})"')
_YT_TITLE = re.compile(r'"title"\s*:\s*"((?:\\.|[^"\\])*)"')
_VIDEO_FILTER = "EgIQAQ%3D%3D"
_YT_BUDGET_S = 18.0
_YT_MAX_QUERIES = 2
_YT_MAX_CANDIDATES = 3
_PHOTO_SOURCES = "unsplash,pexels,pixabay,flickr,rawpixel,stocksnap"
_PHOTO_MIME = frozenset({"image/jpeg", "image/jpg", "image/png", "image/webp", "image/gif"})
_PREFERRED_HOST = re.compile(r"unsplash\.com|images\.pexels\.com|pixabay\.com|flickr\.com|rawpixel\.com", re.I)
_BAD_STOCK = re.compile(
    r"\.(djvu|pdf|tiff?|ogv|webm|svg)\b|tomo\b|documentos para|file:|scan of|wikisource|"
    r"historia argentina|colonia",
    re.I,
)
_WATERMARK = re.compile(
    r"watermark|marca[\s-]?de[\s-]?agua|shutterstock|getty(?:images)?|alamy|"
    r"adobe[\s-]?stock|istock|depositphotos|dreamstime|123rf|vectorstock|"
    r"preview[\s-]?only|sample[\s-]?image|copyright[\s-]?stamp",
    re.I,
)
_ABSTRACT_TOPIC = re.compile(
    r"\b(seo|geo|sem|smo|sea|marketing|posicionamiento|analytics|contenido|content|"
    r"keyword|keywords|serp|ia|llm|chatgpt|visibilidad|ranking)\b",
    re.I,
)
_GEO_WORD = re.compile(
    r"\b(uruguay|españa|espana|spain|argentina|mexico|méxico|valencia|montevideo|"
    r"madrid|barcelona|colombia|chile|peru|perú|portugal|brasil|brazil|italia|"
    r"france|francia|alemania|germany)\b",
    re.I,
)
_ES_TOKEN = re.compile(
    r"[áéíóúñü¿¡]|"
    r"\b(cómo|qué|cuál|porqué|para|una|unos|unas|los|las|del|con|sin|sobre|"
    r"guía|guia|mejores|mejor|clínica|clinica|español|espanol|uruguay|españa|espana|"
    r"méxico|mexico|argentina|explicado|posicionamiento|búsqueda|busqueda|"
    r"herramientas|estrategia|estrategias|artículo|articulo)\b",
    re.I,
)
_EN_ONLY = re.compile(
    r"\b(how to|what is|what are|the best|explained|for beginners|complete guide|"
    r"in english|tools for|crash course|full course)\b",
    re.I,
)
_STOP = frozenset(
    "el la los las un una de del en y o a para por con sin the an of in on for and or to "
    "que se al lo su sus una unos".split()
)


def _get(url: str, timeout: float = 8.0) -> bytes:
    req = Request(url, headers={"User-Agent": _UA, "Accept": "application/json,text/html"})
    with urlopen(req, timeout=timeout) as resp:
        return resp.read()[:400_000]


def _uniq(items: Iterable[str]) -> List[str]:
    seen = set()
    out: List[str] = []
    for item in items:
        key = re.sub(r"\s+", " ", (item or "").strip())
        low = key.lower()
        if not key or low in seen:
            continue
        seen.add(low)
        out.append(key)
    return out


def _stock_search_queries(query: str, extras: Optional[Iterable[str]] = None, *, english: bool = False) -> List[str]:
    extra_list = [str(x).strip() for x in (extras or []) if str(x).strip()]
    q = re.sub(r"\s+", " ", (query or "").strip())
    return _uniq(extra_list + ([q] if q else []) + _visual_scenes(q, english))[:6]


def _visual_scenes(query: str, english: bool) -> List[str]:
    if _ABSTRACT_TOPIC.search(query or ""):
        if english:
            return [
                "marketing team working laptop office",
                "person analyzing website analytics computer",
                "digital strategy meeting desk",
            ]
        return [
            "equipo marketing trabajando laptop oficina",
            "persona analizando datos computadora",
            "oficina estrategia digital",
        ]
    cleaned = re.sub(r"\s+", " ", _GEO_WORD.sub(" ", query or "")).strip()
    if cleaned:
        return [
            f"{cleaned} {'office photo' if english else 'consultorio foto'}",
            cleaned,
        ]
    return ["professional working laptop office"] if english else ["persona trabajando laptop oficina"]


def _usable_stock(item: Dict[str, str]) -> bool:
    src = str(item.get("url") or "")
    alt = str(item.get("alt") or "")
    credit = str(item.get("credit") or "")
    mime = str(item.get("mime") or "")
    blob = " ".join((src, alt, credit))
    if _BAD_STOCK.search(blob) or _WATERMARK.search(blob):
        return False
    if mime and mime.lower() not in _PHOTO_MIME:
        return False
    return src.startswith("http")


def _terms(*parts: str) -> List[str]:
    blob = " ".join(p or "" for p in parts).lower()
    return [w for w in re.findall(r"[a-záéíóúñü]{3,}", blob) if w not in _STOP][:12]


def _score_stock(item: Dict[str, str], terms: List[str]) -> int:
    blob = f"{item.get('alt') or ''} {item.get('url') or ''} {item.get('credit') or ''}".lower()
    score = sum(2 for term in terms if term in blob)
    if _PREFERRED_HOST.search(str(item.get("url") or "")):
        score += 4
    return score


def fetch_stock_image(query: str, extras: Optional[Iterable[str]] = None, *, english: bool = False) -> Dict[str, str]:
    terms = _terms(query, *list(extras or []))
    best: Dict[str, str] = {}
    best_score = -1
    for q in _stock_search_queries(query, extras, english=english):
        for stock in (_openverse_stock(q), _wikimedia_stock(q)):
            if not stock or not _usable_stock(stock):
                continue
            score = _score_stock(stock, terms or _terms(q))
            if score > best_score:
                best = stock
                best_score = score
            if score >= 4:
                best.pop("mime", None)
                return best
    if best:
        best.pop("mime", None)
        return best
    return {}


def _openverse_stock(q: str) -> Dict[str, str]:
    params = [
        {"q": q, "page_size": "12", "license_type": "commercial", "category": "photograph", "source": _PHOTO_SOURCES},
        {"q": q, "page_size": "8", "license_type": "commercial", "category": "photograph"},
    ]
    for payload in params:
        try:
            url = "https://api.openverse.org/v1/images/?" + urlencode(payload)
            data = json.loads(_get(url).decode("utf-8", "ignore"))
            ranked: List[Tuple[int, Dict[str, str]]] = []
            for row in data.get("results") or []:
                src = str(row.get("url") or row.get("thumbnail") or "").strip()
                if not src.startswith("http"):
                    continue
                title = str(row.get("title") or q)
                creator = str(row.get("creator") or "Openverse")
                license_name = str(row.get("license") or "CC")
                landing = str(row.get("foreign_landing_url") or row.get("license_url") or src)
                item = {
                    "url": src,
                    "alt": title[:160],
                    "credit": f"{creator} · {license_name}",
                    "source_url": landing,
                }
                if not _usable_stock(item):
                    continue
                ranked.append((_score_stock(item, _terms(q)), item))
            ranked.sort(key=lambda pair: pair[0], reverse=True)
            if ranked:
                return ranked[0][1]
        except Exception:
            logger.info("content-studio openverse stock failed for %s", q)
    return {}


def _wikimedia_stock(query: str) -> Dict[str, str]:
    if _GEO_WORD.fullmatch((query or "").strip()):
        return {}
    try:
        url = "https://commons.wikimedia.org/w/api.php?" + urlencode(
            {
                "action": "query",
                "generator": "search",
                "gsrsearch": query,
                "gsrnamespace": "6",
                "gsrlimit": "8",
                "prop": "imageinfo",
                "iiprop": "url|extmetadata|mime",
                "format": "json",
            }
        )
        data = json.loads(_get(url).decode("utf-8", "ignore"))
        pages = (data.get("query") or {}).get("pages") or {}
        for page in pages.values():
            infos = page.get("imageinfo") or []
            if not infos:
                continue
            info = infos[0]
            src = str(info.get("url") or "").strip()
            mime = str(info.get("mime") or "")
            title = str(page.get("title") or query)
            meta = info.get("extmetadata") or {}
            artist = str((meta.get("Artist") or {}).get("value") or "Wikimedia Commons")
            artist = re.sub(r"<[^>]+>", "", artist).strip() or "Wikimedia Commons"
            license_name = str((meta.get("LicenseShortName") or {}).get("value") or "CC")
            desc = str((meta.get("ImageDescription") or {}).get("value") or "")
            item = {
                "url": src,
                "alt": re.sub(r"^File:", "", title)[:160],
                "credit": f"{artist} · {license_name}",
                "source_url": str(info.get("descriptionurl") or src),
                "mime": mime,
            }
            if _WATERMARK.search(desc) or not _usable_stock(item):
                continue
            return item
    except Exception:
        logger.info("content-studio wikimedia stock fallback failed")
    return {}


def _youtube_ids(html: str, *, allow_shorts: bool = False) -> List[str]:
    shorts = set(_YT_SHORTS.findall(html or ""))
    out: List[str] = []
    seen = set()
    for pat in (_YT_RENDERER, _YT_JSON, _YT_ID):
        for m in pat.finditer(html or ""):
            vid = m.group(1)
            if len(vid) != 11 or vid in seen:
                continue
            if not allow_shorts and vid in shorts:
                continue
            if vid.lower() in {"watch", "videoseries"}:
                continue
            seen.add(vid)
            out.append(vid)
    return out


def _yt_locale(english: bool, country_iso: str) -> Tuple[str, str]:
    cc = (country_iso or "").strip().upper()[:2]
    if cc == "UK":
        cc = "GB"
    if english:
        return "en", cc or "US"
    return "es", cc or "ES"


def _search_youtube_ids(query: str, *, allow_shorts: bool = False, hl: str = "", gl: str = "") -> List[str]:
    q = (query or "").strip()
    if not q:
        return []
    encoded = quote_plus(q[:80])
    locale = ""
    if hl:
        locale += f"&hl={hl}"
    if gl:
        locale += f"&gl={gl}"
    urls = [
        f"https://www.youtube.com/results?search_query={encoded}{locale}&sp={_VIDEO_FILTER}",
        f"https://www.youtube.com/results?search_query={encoded}{locale}",
    ]
    for url in urls:
        try:
            html = _get(url, timeout=5.0).decode("utf-8", "ignore")
            ids = _youtube_ids(html, allow_shorts=allow_shorts)
            if ids:
                return ids
        except Exception:
            logger.info("content-studio youtube lookup failed for %s", q)
    return []


def _invidious_ids(query: str, *, hl: str = "") -> List[Tuple[str, str]]:
    q = (query or "").strip()
    if not q:
        return []
    params = {"q": q, "type": "video"}
    if hl:
        params["hl"] = hl
    for base in (
        "https://inv.nadeko.net/api/v1/search",
        "https://yewtu.be/api/v1/search",
    ):
        try:
            data = json.loads(_get(f"{base}?{urlencode(params)}", timeout=4.0).decode("utf-8", "ignore"))
            out: List[Tuple[str, str]] = []
            for row in data if isinstance(data, list) else []:
                vid = str(row.get("videoId") or "").strip()
                if len(vid) == 11:
                    out.append((vid, str(row.get("title") or "")))
            if out:
                return out
        except Exception:
            logger.info("content-studio invidious lookup failed for %s", q)
    return []


def _ddg_youtube_ids(query: str) -> List[str]:
    q = (query or "").strip()
    if not q:
        return []
    try:
        html = _get(
            "https://html.duckduckgo.com/html/?" + urlencode({"q": f"site:youtube.com {q}"}),
            timeout=4.0,
        ).decode("utf-8", "ignore")
        return _youtube_ids(html, allow_shorts=True)
    except Exception:
        logger.info("content-studio ddg youtube lookup failed for %s", q)
        return []


def _youtube_search_queries(wanted: List[str], keyword: str, *, english: bool) -> List[str]:
    bases = _uniq(wanted + [keyword])[:1]
    out: List[str] = []
    for base in bases:
        if not english and "español" not in base.lower():
            out.append(f"{base} español")
        out.append(base)
    return _uniq(out)[:_YT_MAX_QUERIES]


def _collect_video_candidates(query: str, *, hl: str, gl: str) -> List[Tuple[str, str]]:
    out: List[Tuple[str, str]] = []
    seen = set()

    def add(vid: str, title: str = "") -> None:
        if len(vid) != 11 or vid in seen:
            return
        seen.add(vid)
        out.append((vid, title))

    for vid in _search_youtube_ids(query, hl=hl, gl=gl):
        add(vid)
    if out:
        return out
    for vid in _search_youtube_ids(query, allow_shorts=True, hl=hl, gl=gl):
        add(vid)
    if out:
        return out
    for vid, title in _invidious_ids(query, hl=hl):
        add(vid, title)
        if out:
            return out
    if not out:
        for vid in _ddg_youtube_ids(query):
            add(vid)
    return out


def _title_matches_language(title: str, *, english: bool) -> bool:
    text = (title or "").strip()
    if not text:
        return True
    spanish = bool(_ES_TOKEN.search(text))
    english_only = bool(_EN_ONLY.search(text))
    if english:
        return not (spanish and not english_only and not re.search(r"\b(the|and|for|how|what|best|guide)\b", text, re.I))
    if spanish:
        return True
    if english_only:
        return False
    return True


def _embed_meta(video_id: str) -> Optional[Dict[str, str]]:
    vid = (video_id or "").strip()
    if len(vid) != 11:
        return None
    try:
        html = _get(f"https://www.youtube-nocookie.com/embed/{vid}", timeout=4).decode("utf-8", "ignore")
    except Exception:
        return {"video_id": vid, "title": ""}
    low = html.lower()
    blocked = (
        "playback on other websites has been disabled",
        "reproducción en otros sitios",
        "video unavailable",
        "vídeo no está disponible",
        "el vídeo no está disponible",
    )
    if any(token in low for token in blocked):
        return None
    title = ""
    match = _YT_TITLE.search(html)
    if match:
        raw = match.group(1)
        try:
            title = bytes(raw, "utf-8").decode("unicode_escape")
        except Exception:
            title = raw
    return {"video_id": vid, "title": title}


def resolve_youtube(
    videos: List[Any],
    keyword: str,
    *,
    english: bool = False,
    country_iso: str = "",
) -> List[Dict[str, str]]:
    wanted: List[Dict[str, str]] = []
    rows = list(videos or [])[:1] or [{"title": keyword, "query": keyword}]
    for raw in rows:
        if isinstance(raw, dict):
            query = str(raw.get("query") or raw.get("title") or keyword or "").strip()
            title = str(raw.get("title") or query).strip()
            existing = str(raw.get("video_id") or "").strip()
        else:
            query = str(raw or keyword or "").strip()
            title = query
            existing = ""
        if query or existing:
            wanted.append({"title": title[:140] or query, "query": query or keyword, "video_id": existing})
    hl, gl = _yt_locale(english, country_iso)
    deadline = time.monotonic() + _YT_BUDGET_S
    candidates: List[Tuple[str, str]] = []
    seen = set()
    for row in wanted:
        vid = row.get("video_id") or ""
        if vid and vid not in seen:
            seen.add(vid)
            candidates.append((vid, row.get("title") or ""))
    for q in _youtube_search_queries([row["query"] for row in wanted], keyword, english=english):
        if time.monotonic() >= deadline or len(candidates) >= _YT_MAX_CANDIDATES:
            break
        for vid, title in _collect_video_candidates(q, hl=hl, gl=gl):
            if vid in seen:
                continue
            seen.add(vid)
            candidates.append((vid, title))
            if len(candidates) >= _YT_MAX_CANDIDATES:
                break
    fallback_title = (wanted[0]["title"] if wanted else keyword) or keyword
    fallback_query = (wanted[0]["query"] if wanted else keyword) or keyword

    def _pack(video_id: str, title: str) -> Dict[str, str]:
        return {
            "title": (title or fallback_title)[:140],
            "query": fallback_query,
            "video_id": video_id,
            "watch_url": f"https://www.youtube.com/watch?v={video_id}",
            "thumb": f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
            "embed": f"https://www.youtube-nocookie.com/embed/{video_id}",
        }

    def _pick(require_lang: bool) -> List[Dict[str, str]]:
        for video_id, known_title in candidates[:_YT_MAX_CANDIDATES]:
            if time.monotonic() >= deadline:
                break
            meta = _embed_meta(video_id)
            if not meta:
                continue
            title = (known_title or meta.get("title") or fallback_title).strip()
            if require_lang and not _title_matches_language(title or meta.get("title") or "", english=english):
                continue
            if require_lang and meta.get("title") and not _title_matches_language(meta.get("title") or title, english=english):
                continue
            return [_pack(video_id, title)]
        return []

    picked = _pick(True) or _pick(False)
    if picked:
        logger.info("content-studio youtube resolved kw=%r id=%s", keyword, picked[0]["video_id"])
        return picked
    if candidates:
        video_id, title = candidates[0]
        logger.info("content-studio youtube fallback kw=%r id=%s", keyword, video_id)
        return [_pack(video_id, title or fallback_title)]
    logger.info("content-studio youtube empty kw=%r", keyword)
    return []
