"""Read main UGC content plus existing comments for comment drafts."""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import httpx

from app.dashboard.content_plan_reddit_serp import reddit_thread_is_commentable
from app.dashboard.source_page_fetch import (
    _REDDIT_JSON_UA,
    _TIMEOUT,
    _reddit_thread_json_url,
    extract_published_at_from_html,
    fetch_page_text_for_citation,
)
from app.dashboard.ugc_mention_urls import (
    CHANNEL_INSTAGRAM,
    CHANNEL_LINKEDIN,
    CHANNEL_REDDIT,
    CHANNEL_YOUTUBE,
    clamp_ugc_datetime,
    is_blocked_ugc_text,
    is_generic_channel_title,
    is_removed_ugc_text,
    linkedin_published_at_from_url,
    linkedin_title_from_url,
    parse_ugc_datetime,
    tidy_ugc_caption,
    youtube_video_id,
)

logger = logging.getLogger(__name__)

_MAX_MAIN = 3500
_MAX_COMMENTS = 12
_SCRAPE_FRESH = timedelta(hours=6)


def _clip(text: str, n: int) -> str:
    s = re.sub(r"\s+", " ", (text or "").strip())
    if len(s) <= n:
        return s
    return s[: n - 1].rstrip() + "…"


def _empty() -> Dict[str, Any]:
    return {"title": "", "main": "", "comments": [], "published_at": None, "removed": False}


def _is_fresh_scrape(dt: Optional[datetime]) -> bool:
    if not dt:
        return False
    now = datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return abs(now - dt) < _SCRAPE_FRESH


def _html_meta(html: str, *names: str) -> str:
    if not html:
        return ""
    import html as html_lib

    blob = html[:200000]
    for name in names:
        esc = re.escape(name)
        for pat in (
            rf'<meta[^>]+(?:property|name)=["\']{esc}["\'][^>]+content=["\']([^"\']+)["\']',
            rf'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']{esc}["\']',
        ):
            m = re.search(pat, blob, re.I)
            if m:
                return _clip(html_lib.unescape(m.group(1) or ""), 240)
    m = re.search(r"<title[^>]*>([^<]+)</title>", blob, re.I)
    if m:
        return _clip(html_lib.unescape(m.group(1) or ""), 240)
    return ""


def _published_from_html(html: str) -> Optional[datetime]:
    if not html:
        return None
    dt = parse_ugc_datetime(extract_published_at_from_html(html))
    if dt:
        return dt
    for pat in (
        r'itemprop="(?:datePublished|uploadDate)"[^>]*content="([^"]+)"',
        r'content="([^"]+)"[^>]*itemprop="(?:datePublished|uploadDate)"',
        r'"(?:uploadDate|datePublished|publishDate)"\s*:\s*"([^"]+)"',
    ):
        m = re.search(pat, html, re.I)
        if m:
            dt = parse_ugc_datetime(m.group(1))
            if dt:
                return dt
    return None


def _fetch_html(url: str) -> str:
    u = (url or "").strip()
    if not u.startswith(("http://", "https://")):
        return ""
    try:
        with httpx.Client(
            timeout=_TIMEOUT,
            follow_redirects=True,
            headers={
                "User-Agent": _REDDIT_JSON_UA,
                "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
            },
        ) as client:
            r = client.get(u)
            if r.status_code >= 400:
                return ""
            return (r.text or "")[:400000]
    except Exception:
        logger.debug("ugc html fetch failed %s", u[:120], exc_info=True)
        return ""


def _reddit_json_urls(url: str) -> List[str]:
    ju = _reddit_thread_json_url(url)
    out: List[str] = []
    if ju.startswith(("http://", "https://")):
        out.append(ju)
        if "www.reddit.com" in ju:
            out.append(ju.replace("www.reddit.com", "old.reddit.com", 1))
        try:
            path = urlparse(ju).path or ""
            m = re.search(r"/comments/([a-z0-9]+)", path, re.I)
            if m:
                out.append(f"https://old.reddit.com/comments/{m.group(1)}.json")
                out.append(f"https://www.reddit.com/comments/{m.group(1)}.json")
        except Exception:
            pass
    seen = set()
    uniq = []
    for item in out:
        if item not in seen:
            seen.add(item)
            uniq.append(item)
    return uniq


def _reddit_removed(post: Dict[str, Any], title: str, main: str) -> bool:
    if post.get("archived") or post.get("locked"):
        return True
    if post.get("removed") is True or post.get("removed_by_category"):
        return True
    if str(post.get("banned_by") or "").strip():
        return True
    blob = f"{title} {main} {post.get('selftext') or ''}"
    if is_removed_ugc_text(blob):
        return True
    return not reddit_thread_is_commentable(
        {
            "archived": bool(post.get("archived")),
            "locked": bool(post.get("locked")),
            "removed": bool(post.get("removed")),
            "removed_by_category": str(post.get("removed_by_category") or "").strip(),
            "author": str(post.get("author") or "").strip(),
            "selftext": str(post.get("selftext") or main or ""),
            "title": str(title or post.get("title") or "").strip(),
        }
    )


def _reddit_parts(url: str) -> Dict[str, Any]:
    empty = _empty()
    data = None
    for ju in _reddit_json_urls(url):
        try:
            with httpx.Client(
                timeout=_TIMEOUT,
                follow_redirects=True,
                headers={"User-Agent": _REDDIT_JSON_UA, "Accept": "application/json"},
            ) as client:
                r = client.get(ju)
                if r.status_code >= 400:
                    continue
                payload = r.json()
        except Exception as e:
            logger.debug("ugc reddit json failed %s: %s", ju[:120], e)
            continue
        if isinstance(payload, dict) and payload.get("error"):
            continue
        data = payload
        break
    if data is None:
        empty["removed"] = True
        return empty
    listings = data if isinstance(data, list) else [data]
    title = ""
    main = ""
    comments: List[str] = []
    published_at = None
    removed = False
    post: Dict[str, Any] = {}

    def walk_comments(node: Any) -> None:
        if len(comments) >= _MAX_COMMENTS:
            return
        if isinstance(node, dict):
            kind = str(node.get("kind") or "")
            inner = node.get("data") if isinstance(node.get("data"), dict) else node
            if kind == "t1" or (isinstance(inner.get("body"), str) and str(inner.get("name") or "").startswith("t1_")):
                body = str(inner.get("body") or "").strip()
                if body and body not in ("[deleted]", "[removed]") and not is_removed_ugc_text(body):
                    comments.append(_clip(body, 400))
            replies = inner.get("replies")
            if replies:
                walk_comments(replies)
            kids = inner.get("children")
            if isinstance(kids, list):
                for kid in kids:
                    walk_comments(kid)
        elif isinstance(node, list):
            for item in node:
                walk_comments(item)

    if listings:
        post_listing = listings[0] if isinstance(listings[0], dict) else {}
        children = ((post_listing.get("data") or {}).get("children") or []) if isinstance(post_listing, dict) else []
        if children and isinstance(children[0], dict):
            post = children[0].get("data") or {}
            title = str(post.get("title") or "").strip()
            main = str(post.get("selftext") or "").strip()
            if main in ("[deleted]", "[removed]"):
                main = ""
            published_at = parse_ugc_datetime(post.get("created_utc"), post.get("created"))
            removed = _reddit_removed(post, title, main)
    if len(listings) > 1:
        walk_comments(listings[1])
    return {
        "title": title[:240],
        "main": _clip(main, _MAX_MAIN),
        "comments": comments,
        "published_at": published_at,
        "removed": removed,
    }


def _youtube_parts(url: str, *, country_iso: str) -> Dict[str, Any]:
    from app.dashboard import dataforseo_client as dfs

    vid = youtube_video_id(url) or ""
    title = ""
    main = ""
    comments: List[str] = []
    published_at = None
    removed = False
    if vid and dfs.configured():
        try:
            info = dfs.fetch_youtube_video_info_live(vid, country_iso=country_iso)
            title = str(info.get("title") or "")[:240]
            main = str(info.get("description") or "")
            published_at = parse_ugc_datetime(info.get("published_at"))
            if _is_fresh_scrape(published_at):
                published_at = None
        except Exception:
            logger.debug("ugc youtube info failed vid=%s", vid, exc_info=True)
        try:
            comments = dfs.fetch_youtube_video_comments_live(vid, country_iso=country_iso, limit=_MAX_COMMENTS)
        except Exception:
            logger.debug("ugc youtube comments failed vid=%s", vid, exc_info=True)
    html = _fetch_html(f"https://www.youtube.com/watch?v={vid}") if vid else ""
    if html:
        if is_removed_ugc_text(html[:4000]):
            removed = True
        if not published_at:
            published_at = _published_from_html(html)
            if _is_fresh_scrape(published_at):
                published_at = None
    if (not title or not main) and not removed:
        page = fetch_page_text_for_citation(url)
        if is_removed_ugc_text(page):
            removed = True
        if not title:
            title = _clip(page, 80)
        if not main:
            main = page
    return {
        "title": title[:240],
        "main": _clip(main, _MAX_MAIN),
        "comments": [_clip(c, 400) for c in comments if str(c).strip()][:_MAX_COMMENTS],
        "published_at": published_at,
        "removed": removed or is_removed_ugc_text(f"{title} {main}"),
    }


def _linkedin_parts(url: str) -> Dict[str, Any]:
    html = _fetch_html(url)
    page = fetch_page_text_for_citation(url)
    title = (
        _html_meta(html, "og:title", "twitter:title")
        or linkedin_title_from_url(url)
        or ""
    )
    comments: List[str] = []
    low = page.lower()
    for marker in ("comments", "comentarios", "commented on this"):
        idx = low.find(marker)
        if idx >= 80:
            tail = page[idx : idx + 1800]
            bits = [b.strip() for b in re.split(r"(?:\n{2,}|\s{2,})", tail) if 40 <= len(b.strip()) <= 400]
            comments = bits[:_MAX_COMMENTS]
            page = page[:idx]
            break
    if not title and page:
        title = _clip(page, 80)
    published_at = clamp_ugc_datetime(linkedin_published_at_from_url(url) or _published_from_html(html))
    if _is_fresh_scrape(published_at) and not linkedin_published_at_from_url(url):
        published_at = None
    removed = is_removed_ugc_text(f"{title} {page} {html[:3000]}")
    return {
        "title": title[:240],
        "main": _clip(page, _MAX_MAIN),
        "comments": comments,
        "published_at": published_at,
        "removed": removed,
    }


def _instagram_parts(url: str) -> Dict[str, Any]:
    html = _fetch_html(url)
    page = fetch_page_text_for_citation(url)
    title = tidy_ugc_caption(_html_meta(html, "og:title", "twitter:title"))
    desc = tidy_ugc_caption(_html_meta(html, "og:description", "twitter:description", "description"))
    main = desc or tidy_ugc_caption(page)
    if not title or is_generic_channel_title(title, CHANNEL_INSTAGRAM) or title.casefold() == "instagram":
        title = desc or (_clip(page, 80) if page else "")
        title = tidy_ugc_caption(title)
    if not main or is_generic_channel_title(main, CHANNEL_INSTAGRAM) or main.casefold() == "instagram":
        main = ""
    published_at = clamp_ugc_datetime(_published_from_html(html))
    if _is_fresh_scrape(published_at):
        published_at = None
    removed = is_removed_ugc_text(f"{title} {main} {html[:3000]}")
    return {
        "title": title[:240],
        "main": _clip(main, _MAX_MAIN),
        "comments": [],
        "published_at": published_at,
        "removed": removed,
    }


def _scrub_blocked(parts: Dict[str, Any]) -> Dict[str, Any]:
    title = str(parts.get("title") or "")
    main = str(parts.get("main") or "")
    comments = [str(c) for c in (parts.get("comments") or []) if str(c).strip()]
    removed = bool(parts.get("removed")) or is_removed_ugc_text(f"{title} {main}")
    if is_blocked_ugc_text(title) or is_removed_ugc_text(title):
        title = ""
    if is_blocked_ugc_text(main) or is_removed_ugc_text(main):
        main = ""
    comments = [c for c in comments if not is_blocked_ugc_text(c) and not is_removed_ugc_text(c)]
    return {
        "title": title[:240],
        "main": main,
        "comments": comments[:_MAX_COMMENTS],
        "published_at": parts.get("published_at"),
        "removed": removed,
    }


def fetch_ugc_context(url: str, channel: str, *, country_iso: str) -> Dict[str, Any]:
    if channel == CHANNEL_REDDIT:
        parts = _reddit_parts(url)
    elif channel == CHANNEL_YOUTUBE:
        parts = _youtube_parts(url, country_iso=country_iso)
    elif channel == CHANNEL_LINKEDIN:
        parts = _linkedin_parts(url)
    elif channel == CHANNEL_INSTAGRAM:
        parts = _instagram_parts(url)
    else:
        parts = {
            "title": "",
            "main": _clip(fetch_page_text_for_citation(url), _MAX_MAIN),
            "comments": [],
            "published_at": None,
            "removed": False,
        }
    parts = _scrub_blocked(parts)
    if channel != CHANNEL_REDDIT and not parts.get("main") and not parts.get("comments") and not parts.get("removed"):
        fallback = fetch_page_text_for_citation(url)
        if fallback and is_removed_ugc_text(fallback):
            parts["removed"] = True
        elif fallback and not is_blocked_ugc_text(fallback):
            parts["main"] = _clip(fallback, _MAX_MAIN)
            if not parts.get("title"):
                parts["title"] = _clip(fallback, 80)
            parts = _scrub_blocked(parts)
    published_at = clamp_ugc_datetime(parts.get("published_at"))
    if channel == CHANNEL_LINKEDIN and not published_at:
        published_at = linkedin_published_at_from_url(url)
    if channel != CHANNEL_REDDIT and _is_fresh_scrape(published_at):
        published_at = None
    published_at = clamp_ugc_datetime(published_at)
    return {
        "title": str(parts.get("title") or "")[:240],
        "main": str(parts.get("main") or ""),
        "comments": [str(c) for c in (parts.get("comments") or []) if str(c).strip()][:_MAX_COMMENTS],
        "published_at": published_at,
        "removed": bool(parts.get("removed")),
    }
