"""Classify commentable UGC URLs cited by AI (YouTube, Reddit, LinkedIn, Instagram)."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, unquote, urlparse, urlunparse

CHANNEL_YOUTUBE = "youtube"
CHANNEL_REDDIT = "reddit"
CHANNEL_LINKEDIN = "linkedin"
CHANNEL_INSTAGRAM = "instagram"
CHANNELS = (CHANNEL_YOUTUBE, CHANNEL_REDDIT, CHANNEL_LINKEDIN, CHANNEL_INSTAGRAM)

_YT_ID = re.compile(r"^[A-Za-z0-9_-]{6,}$")
_REDDIT_THREAD = re.compile(r"/r/([^/]+)/comments/([a-z0-9]+)", re.I)
_REDDIT_SLUG = re.compile(r"/r/[^/]+/comments/[a-z0-9]+/([^/?#]+)", re.I)
_LI_POST = re.compile(r"linkedin\.com/(?:posts/|feed/update/|pulse/)", re.I)
_LI_ACTIVITY = re.compile(r"(?:activity-|urn:li:activity:)(\d{15,22})", re.I)
_IG_POST = re.compile(r"instagram\.com/(p|reel|reels|tv)/([A-Za-z0-9_-]{5,})", re.I)
_LI_JUNK_TITLE = re.compile(r"^(?:activity|urn:li:activity:?|ugcpost)\s*[\d:_-]*$", re.I)
_GENERIC_TITLES = frozenset(
    {
        "reddit",
        "youtube",
        "linkedin",
        "instagram",
        "reddit.com",
        "youtube.com",
        "linkedin.com",
        "instagram.com",
        "www.reddit.com",
        "www.youtube.com",
        "www.linkedin.com",
        "www.instagram.com",
    }
)
_CHANNEL_PREFIX = re.compile(
    r"^(?:www\.)?(?:reddit|youtube|linkedin|instagram)(?:\.com)?\s*[-|:–—]\s*",
    re.I,
)
_JUNK_MARKERS = (
    "prove your humanity",
    "committed to safety",
    "before you continue",
    "just a moment",
    "unusual traffic",
    "are you a robot",
    "enable javascript",
    "please verify",
    "access denied",
    "attention required",
    "captcha",
    "verify you are human",
    "checking your browser",
)
_REMOVED_MARKERS = (
    "sorry, this post was removed",
    "this post was removed",
    "this post was deleted",
    "this content is no longer available",
    "this video is unavailable",
    "video unavailable",
    "este video no está disponible",
    "this video is private",
    "this post is no longer available",
    "contenido ya no está disponible",
    "esta publicación ya no está disponible",
    "[removed]",
    "[deleted]",
)


def _host(url: str) -> str:
    try:
        return (urlparse(url).netloc or "").lower().split(":")[0]
    except Exception:
        return ""


def youtube_video_id(url: str) -> Optional[str]:
    raw = (url or "").strip()
    if not raw:
        return None
    try:
        p = urlparse(raw)
    except Exception:
        return None
    host = (p.netloc or "").lower()
    path = (p.path or "").strip("/")
    if "youtu.be" in host:
        vid = path.split("/")[0].split("?")[0]
        return vid if _YT_ID.match(vid) else None
    if "youtube.com" not in host and "youtube-nocookie.com" not in host:
        return None
    q = parse_qs(p.query or "")
    if q.get("v"):
        vid = (q["v"][0] or "").strip()
        return vid if _YT_ID.match(vid) else None
    parts = path.split("/")
    if len(parts) >= 2 and parts[0].lower() in ("shorts", "embed", "live", "v"):
        vid = parts[1].split("?")[0]
        return vid if _YT_ID.match(vid) else None
    return None


def classify_ugc_url(url: str) -> Optional[str]:
    raw = (url or "").strip()
    if not raw.startswith(("http://", "https://")):
        return None
    host = _host(raw)
    path = ""
    try:
        path = (urlparse(raw).path or "").lower()
    except Exception:
        return None
    if "youtube.com" in host or "youtu.be" in host:
        return CHANNEL_YOUTUBE if youtube_video_id(raw) else None
    if "reddit.com" in host:
        return CHANNEL_REDDIT if _REDDIT_THREAD.search(path) else None
    if "linkedin.com" in host:
        return CHANNEL_LINKEDIN if _LI_POST.search(raw.lower()) else None
    if "instagram.com" in host or host.endswith("instagr.am") or host == "instagr.am":
        return CHANNEL_INSTAGRAM if _IG_POST.search(raw) else None
    return None


def normalize_ugc_url(url: str) -> str:
    raw = (url or "").strip()
    channel = classify_ugc_url(raw)
    if not channel:
        return raw.split("#", 1)[0].rstrip("/")
    try:
        p = urlparse(raw)
    except Exception:
        return raw
    if channel == CHANNEL_YOUTUBE:
        vid = youtube_video_id(raw)
        return f"https://www.youtube.com/watch?v={vid}" if vid else raw
    if channel == CHANNEL_REDDIT:
        m = _REDDIT_THREAD.search(p.path or "")
        if not m:
            return raw.split("#", 1)[0].rstrip("/")
        return f"https://www.reddit.com/r/{m.group(1)}/comments/{m.group(2)}"
    if channel == CHANNEL_INSTAGRAM:
        m = _IG_POST.search(raw)
        if not m:
            return raw.split("#", 1)[0].rstrip("/")
        kind = "reel" if m.group(1).lower() in ("reel", "reels") else ("tv" if m.group(1).lower() == "tv" else "p")
        return f"https://www.instagram.com/{kind}/{m.group(2)}"
    clean = p._replace(fragment="", query="")
    if clean.path.endswith("/") and len(clean.path) > 1:
        clean = clean._replace(path=clean.path.rstrip("/"))
    return urlunparse(clean)


def citation_relevance(source: Dict[str, Any]) -> float:
    score = source.get("relevance_score")
    try:
        base = float(score) if score is not None else 0.0
    except (TypeError, ValueError):
        base = 0.0
    try:
        cites = float(source.get("citation_count") or 0)
    except (TypeError, ValueError):
        cites = 0.0
    return round(base + min(cites, 20.0) * 2.0, 2)


def is_blocked_ugc_text(text: str) -> bool:
    key = re.sub(r"\s+", " ", (text or "")).strip().casefold()
    if not key:
        return False
    return any(marker in key for marker in _JUNK_MARKERS)


def is_removed_ugc_text(text: str) -> bool:
    key = re.sub(r"\s+", " ", (text or "")).strip().casefold()
    if not key:
        return False
    if key in ("[removed]", "[deleted]"):
        return True
    return any(marker in key for marker in _REMOVED_MARKERS)


def fold_ugc_title(title: str) -> str:
    key = re.sub(r"\s+", " ", (title or "").strip()).casefold()
    return _CHANNEL_PREFIX.sub("", key).strip()


def is_broken_ugc_title(title: str) -> bool:
    t = str(title or "")
    if re.search(r"%[0-9A-Fa-f]{2}", t):
        return True
    if re.search(r"activity[\s_-]?\d{8,}", t, re.I):
        return True
    return bool(re.search(r"urn:li:", t, re.I))


def is_generic_channel_title(title: str, channel: str = "") -> bool:
    key = fold_ugc_title(title)
    if not key:
        return True
    if is_blocked_ugc_text(key):
        return True
    if key in _GENERIC_TITLES:
        return True
    if _LI_JUNK_TITLE.match(key) or re.fullmatch(r"activity\s+\d{8,}", key):
        return True
    if is_broken_ugc_title(title):
        return True
    ch = (channel or "").strip().casefold()
    return bool(ch) and key == ch


def reddit_title_from_url(url: str) -> str:
    try:
        path = urlparse(url or "").path or ""
    except Exception:
        return ""
    m = _REDDIT_SLUG.search(path)
    if not m:
        return ""
    slug = unquote(m.group(1) or "").replace("_", " ").replace("-", " ").strip()
    slug = re.sub(r"\s+", " ", slug)
    if not slug or is_generic_channel_title(slug, CHANNEL_REDDIT):
        return ""
    return slug[:1].upper() + slug[1:]


def linkedin_title_from_url(url: str) -> str:
    try:
        path = unquote(urlparse(url or "").path or "")
    except Exception:
        return ""
    parts = [p for p in path.split("/") if p]
    if not parts:
        return ""
    last = unquote(parts[-1])
    slug = ""
    m = re.search(r"^[^_]+_(.+?)-activity-\d+", last, re.I)
    if m:
        slug = m.group(1)
    else:
        m = re.search(r"^(.+?)-activity-\d+", last, re.I)
        slug = m.group(1) if m else ""
        if not slug and parts[0].lower() == "pulse":
            slug = last
        elif not slug and "activity" not in last.lower() and "urn:li" not in last.lower():
            slug = last
    slug = unquote(slug).replace("_", " ").replace("-", " ")
    slug = re.sub(r"\s+", " ", slug).strip()
    slug = re.sub(r"\b(?:activity|ugcpost|urn:li)\b[\s\d:_-]*", "", slug, flags=re.I).strip()
    if not slug or is_generic_channel_title(slug, CHANNEL_LINKEDIN):
        return ""
    if len(slug) < 6 or re.fullmatch(r"[\d\s._-]+", slug):
        return ""
    return (slug[:1].upper() + slug[1:])[:240]


def instagram_shortcode(url: str) -> Optional[str]:
    m = _IG_POST.search(url or "")
    return m.group(2) if m else None


_HASHTAG = re.compile(r"#[\wáéíóúüñÁÉÍÓÚÜÑ]+")
_EMOJI = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U0001F600-\U0001F64F"
    "\U00002700-\U000027BF"
    "\U00002600-\U000026FF"
    "\U0000FE00-\U0000FE0F"
    "\U0000200D"
    "]+"
)


def tidy_ugc_caption(text: str) -> str:
    """Drop hashtags, emojis, and quote marks so captions can be used as a title."""
    s = _HASHTAG.sub(" ", str(text or ""))
    s = _EMOJI.sub(" ", s)
    s = re.sub(r"[«»“”\"']", "", s)
    s = re.sub(r"\s+", " ", s).strip(" -|·")
    return s


def display_ugc_title(channel: str, url: str, *candidates: Any) -> str:
    for raw in candidates:
        text = re.sub(r"\s+", " ", unquote(str(raw or ""))).strip()
        text = _CHANNEL_PREFIX.sub("", text).strip()
        text = tidy_ugc_caption(text)
        if text and not is_generic_channel_title(text, channel) and not is_broken_ugc_title(text):
            return text[:240]
    if (channel or "") == CHANNEL_REDDIT:
        slug = tidy_ugc_caption(reddit_title_from_url(url))
        if slug:
            return slug[:240]
    if (channel or "") == CHANNEL_LINKEDIN:
        slug = tidy_ugc_caption(linkedin_title_from_url(url))
        if slug:
            return slug[:240]
    return ""


def pick_balanced_ugc(rows: list, *, limit: int = 20) -> list:
    """Round-robin across channels so one platform cannot take the whole batch."""
    buckets: Dict[str, list] = {ch: [] for ch in CHANNELS}
    for row in rows:
        ch = str(row.get("channel") or "")
        if ch in buckets:
            buckets[ch].append(row)
    for ch in CHANNELS:
        buckets[ch].sort(key=lambda r: (-float(r.get("relevance") or 0), r.get("url") or ""))
    out: list = []
    idx = {ch: 0 for ch in CHANNELS}
    while len(out) < max(0, int(limit)):
        added = False
        for ch in CHANNELS:
            i = idx[ch]
            if i < len(buckets[ch]) and len(out) < int(limit):
                out.append(buckets[ch][i])
                idx[ch] = i + 1
                added = True
        if not added:
            break
    return out


def clamp_ugc_datetime(dt: Optional[datetime], *, now: Optional[datetime] = None) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    stamp = now or datetime.now(timezone.utc)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    if dt > stamp + timedelta(days=1) or dt.year < 2005:
        return None
    return dt


def parse_ugc_datetime(*values: Any) -> Optional[datetime]:
    from app.dashboard.source_page_fetch import normalize_published_at

    for value in values:
        iso = normalize_published_at(value)
        if not iso:
            continue
        try:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", iso):
                dt = datetime.strptime(iso, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            else:
                dt = datetime.fromisoformat(iso)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
            dt = clamp_ugc_datetime(dt)
            if dt:
                return dt
        except ValueError:
            continue
    return None


def linkedin_published_at_from_url(url: str) -> Optional[datetime]:
    m = _LI_ACTIVITY.search(url or "")
    if not m:
        return None
    try:
        snowflake = int(m.group(1))
    except ValueError:
        return None
    ts_ms = snowflake >> 22
    if not (1_200_000_000_000 <= ts_ms <= 2_200_000_000_000):
        return None
    try:
        return clamp_ugc_datetime(datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc))
    except (ValueError, OSError, OverflowError):
        return None


def source_providers(source: Dict[str, Any]) -> list:
    raw = source.get("providers")
    if isinstance(raw, list):
        return [str(p) for p in raw if p][:8]
    if isinstance(raw, str) and raw.strip():
        return [raw.strip()]
    return []
