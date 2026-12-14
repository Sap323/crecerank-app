"""
Hilos Reddit para el plan de contenidos (admin): solo Google SERP vía DataForSEO.
Las consultas se arman con Ahrefs + semillas del texto on-page (content_parsing);
se filtran hilos poco relacionados con tokens del negocio.
"""
from __future__ import annotations

import logging
import re
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse, urlunparse
import httpx

from app.dashboard import dataforseo_client as dfs
from app.dashboard.content_plan_page_context import (
    extract_seeds_from_markdown,
    significant_tokens_from_seeds,
)
from app.dashboard.geo_recommendations import _location_language

logger = logging.getLogger(__name__)

_REDDIT_THREAD_PATH = re.compile(r"/r/[^/]+/comments/[a-z0-9]+", re.I)
_REDDIT_POST_ID_KEY = re.compile(r"/r/[^/]+/comments/([a-z0-9]+)", re.I)
_QUERY_STOPWORDS: Set[str] = {
    # ES
    "que",
    "como",
    "cual",
    "cuales",
    "donde",
    "cuando",
    "por",
    "para",
    "con",
    "sin",
    "del",
    "las",
    "los",
    "una",
    "uno",
    "unos",
    "unas",
    "sobre",
    "desde",
    "entre",
    "hay",
    "alguna",
    "algunas",
    "alguno",
    "algunos",
    "opinan",
    "opinion",
    "opiniones",
    "buscando",
    "buscar",
    "recomendar",
    "recomiendan",
    "recomendada",
    "mejor",
    "mejores",
    "estoy",
    "quiero",
    "puedo",
    "podes",
    "han",
    "tener",
    "tenido",
    "mas",
    "son",
    "podrias",
    "podria",
    "dar",
    "lista",
    "opcion",
    "opciones",
    # EN
    "what",
    "which",
    "where",
    "when",
    "with",
    "without",
    "from",
    "into",
    "about",
    "your",
    "best",
    "good",
    "great",
    "looking",
    "searching",
    "recommend",
    "recommended",
    "reviews",
}


def _reddit_thread_post_id_key(url: str) -> str:
    """Clave estable por hilo (id del post), para deduplicar variantes de URL del mismo thread."""
    u = (url or "").strip()
    if not u:
        return ""
    m = _REDDIT_POST_ID_KEY.search(u)
    return (m.group(1) or "").lower() if m else ""


def reddit_serp_after_date_iso(months: int = 12) -> str:
    d = date.today() - timedelta(days=int(months * 30.5))
    return d.isoformat()


def _clean_serp_term(s: str) -> str:
    t = re.sub(r'[\"<>«»]', " ", s or "")
    t = " ".join(t.split())
    return t[:88].strip()


def _prompt_phrase(prompt_texts: List[str]) -> str:
    for raw in prompt_texts or []:
        t = _clean_serp_term(raw)
        if len(t) >= 10:
            return t
    return ""


def _prompt_to_query_seed(prompt_text: str, max_terms: int = 7) -> str:
    """
    Convierte prompt libre en una query corta estilo buscador:
    elimina ruido de pregunta y conserva términos semánticos del tema.
    """
    raw = (prompt_text or "").strip().lower()
    toks = re.findall(r"[a-z0-9áéíóúñü]{3,}", raw)
    if not toks:
        return ""
    out: List[str] = []
    seen: Set[str] = set()
    for tk in toks:
        norm = unicodedata.normalize("NFKD", tk).encode("ascii", "ignore").decode("ascii").lower()
        if norm in _QUERY_STOPWORDS:
            continue
        if norm in seen:
            continue
        seen.add(norm)
        out.append(tk)
        if len(out) >= max_terms:
            break
    return _clean_serp_term(" ".join(out))


def _prompt_query_rows(prompt_texts: List[str]) -> List[Tuple[str, str]]:
    """
    Devuelve pares (prompt_original, query_seed) priorizando query compacta.
    Si el prompt queda muy vacío, usa fallback con el texto original limpio.
    """
    out: List[Tuple[str, str]] = []
    seen_seed: Set[str] = set()
    for raw in prompt_texts or []:
        ptxt = (raw or "").strip()
        if not ptxt:
            continue
        seed = _prompt_to_query_seed(ptxt)
        if len(seed) < 6:
            seed = _clean_serp_term(ptxt)
        if len(seed) < 6:
            continue
        key = seed.lower()
        if key in seen_seed:
            continue
        seen_seed.add(key)
        out.append((ptxt, seed))
    return out


def _reddit_search_phrases(
    ahrefs_keywords: List[str],
    prompt_texts: List[str],
    page_markdown: str,
    domain: str,
) -> List[str]:
    """Frases para site:reddit.com: prioridad Ahrefs, luego on-page, luego prompts (nunca el dominio solo)."""
    seeds = extract_seeds_from_markdown(page_markdown, domain) if (page_markdown or "").strip() else []
    seen: Set[str] = set()
    out: List[str] = []

    for k in ahrefs_keywords or []:
        if not isinstance(k, str):
            continue
        c = _clean_serp_term(k)
        if len(c) < 4 or c.lower() in seen:
            continue
        seen.add(c.lower())
        out.append(c)
        if len(out) >= 8:
            break

    for s in seeds:
        c = _clean_serp_term(s)
        if len(c) < 8 or c.lower() in seen:
            continue
        seen.add(c.lower())
        out.append(c)
        if len(out) >= 16:
            break

    pp = _prompt_phrase(prompt_texts)
    if pp and pp.lower() not in seen:
        out.append(pp)
    return out


def _normalize_reddit_thread_url(url: str) -> str:
    u = (url or "").strip()
    if not u:
        return ""
    if u.startswith("//"):
        u = "https:" + u
    if not u.startswith("http"):
        u = "https://" + u.lstrip("/")
    try:
        p = urlparse(u)
        host = (p.netloc or "").lower()
        is_reddit = host == "reddit.com" or host.endswith(".reddit.com")
        if not is_reddit:
            return ""
        path = p.path or ""
        pl = path.lower()
        if "/search" in pl or pl.rstrip("/").endswith("/search"):
            return ""
        if "/comments/" not in pl:
            return ""
        clean = urlunparse((p.scheme or "https", host, path, "", "", ""))
        return clean
    except Exception:
        return ""


def _extract_organic_threads(serp: Optional[Dict[str, Any]]) -> List[Dict[str, str]]:
    if not serp or not isinstance(serp, dict):
        return []
    items = serp.get("items")
    if not isinstance(items, list):
        return []
    out: List[Dict[str, str]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        t = it.get("type")
        if t and str(t).lower() not in ("organic", "organic_result"):
            continue
        raw_url = (it.get("url") or "").strip()
        nu = _normalize_reddit_thread_url(raw_url)
        if not nu or not _REDDIT_THREAD_PATH.search(nu):
            continue
        title = (it.get("title") or it.get("extended_title") or "").strip()
        snippet = (it.get("description") or it.get("snippet") or it.get("extended_snippet") or "").strip()
        out.append({"url": nu, "title": title[:300], "snippet": snippet[:400]})
    return out


_META_CACHE: Dict[str, Tuple[float, Optional[Dict[str, Any]]]] = {}
_META_TTL_OK_S = 30 * 60
_META_TTL_MISS_S = 90


def reddit_thread_is_commentable(meta: Optional[Dict[str, Any]]) -> bool:
    """True si el hilo existe, no está archivado/bloqueado/retirado y acepta comentarios."""
    if not meta or not isinstance(meta, dict):
        return False
    if meta.get("archived") or meta.get("locked"):
        return False
    if meta.get("removed") or meta.get("removed_by_category"):
        return False
    author = str(meta.get("author") or "").strip().lower()
    if author in ("[deleted]", "[removed]"):
        return False
    title = str(meta.get("title") or "").strip().lower()
    if not title or title in ("[removed]", "[deleted]"):
        return False
    selftext = str(meta.get("selftext") or "").strip().lower()
    if selftext in ("[removed]", "[deleted]"):
        return False
    return True


def reddit_url_is_commentable(url: str) -> bool:
    """True solo si Reddit confirma que el hilo sigue abierto a comentarios."""
    return reddit_thread_is_commentable(_reddit_thread_meta(url))


def commentable_reddit_urls(urls: List[str]) -> Set[str]:
    """Devuelve las URLs de la lista en las que todavía se puede comentar."""
    unique: List[str] = []
    seen: Set[str] = set()
    for raw in urls or []:
        u = str(raw or "").strip()
        if not u or u in seen:
            continue
        seen.add(u)
        unique.append(u)
    if not unique:
        return set()
    ok: Set[str] = set()
    workers = min(4, len(unique))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(reddit_url_is_commentable, u): u for u in unique}
        for fut in as_completed(futures):
            u = futures[fut]
            try:
                if fut.result():
                    ok.add(u)
            except Exception:
                logger.debug("reddit commentable check failed %s", u[:120], exc_info=True)
    return ok


def plan_reddit_thread_url(idea: Dict[str, Any]) -> str:
    url = str(idea.get("thread_url") or "").strip()
    if url:
        return url
    for row in idea.get("evidence") or []:
        if not isinstance(row, dict):
            continue
        candidate = str(row.get("result_url") or "").strip()
        if "/comments/" in candidate.lower():
            return candidate
    return ""


def plan_without_closed_reddit_threads(plan: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Quita ideas Reddit cuyo hilo está archivado, eliminado o cerrado a comentarios."""
    if not isinstance(plan, dict):
        return plan
    ideas = plan.get("ideas")
    if not isinstance(ideas, list):
        return plan
    reddit_urls = [
        plan_reddit_thread_url(idea)
        for idea in ideas
        if isinstance(idea, dict) and str(idea.get("channel") or "") == "reddit"
    ]
    open_urls = commentable_reddit_urls([u for u in reddit_urls if u])
    kept: List[Any] = []
    for idea in ideas:
        if not isinstance(idea, dict) or str(idea.get("channel") or "") != "reddit":
            kept.append(idea)
            continue
        url = plan_reddit_thread_url(idea)
        if url and url in open_urls:
            kept.append(idea)
    if len(kept) == len(ideas):
        return plan
    out = dict(plan)
    out["ideas"] = kept
    return out


def _reddit_thread_meta(url: str) -> Optional[Dict[str, Any]]:
    """
    Devuelve metadatos verificables del hilo usando Reddit .json.
    Requisitos: post con fecha (created_utc), comentarios abiertos y engagement mínimo.
    """
    u = _normalize_reddit_thread_url(url)
    if not u:
        return None
    now = time.monotonic()
    cached = _META_CACHE.get(u)
    if cached and now - cached[0] < (_META_TTL_OK_S if cached[1] else _META_TTL_MISS_S):
        return cached[1]
    meta = _fetch_reddit_thread_meta(u)
    _META_CACHE[u] = (now, meta)
    return meta


def _fetch_reddit_thread_meta(u: str) -> Optional[Dict[str, Any]]:
    json_url = f"{u.rstrip('/')}.json"
    try:
        with httpx.Client(
            timeout=8.0,
            follow_redirects=True,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 CreceRank/1.0"
                ),
                "Accept": "application/json",
            },
        ) as client:
            r = client.get(json_url)
            if r.status_code >= 400:
                return None
            data = r.json()
            if not (isinstance(data, list) and len(data) >= 1):
                return None
            post_children = (
                data[0].get("data", {}).get("children", [])
                if isinstance(data[0], dict)
                else []
            )
            if not post_children:
                return None
            post = post_children[0].get("data", {}) if isinstance(post_children[0], dict) else {}
            created = post.get("created_utc")
            try:
                created_ts = int(float(created))
            except (TypeError, ValueError):
                return None
            locked = bool(post.get("locked"))
            archived = bool(post.get("archived"))
            removed = bool(post.get("removed"))
            removed_by_category = str(post.get("removed_by_category") or "").strip()
            author = str(post.get("author") or "").strip()
            selftext = str(post.get("selftext") or "")
            comments = int(post.get("num_comments") or 0)
            subreddit = str(post.get("subreddit") or "").strip()
            title = str(post.get("title") or "").strip()
            return {
                "created_utc": created_ts,
                "locked": locked,
                "archived": archived,
                "removed": removed,
                "removed_by_category": removed_by_category,
                "author": author,
                "selftext": selftext,
                "num_comments": comments,
                "subreddit": subreddit,
                "title": title,
            }
    except Exception:
        return None


def _thread_matches_business(
    title: str,
    snippet: str,
    relevance_tokens: Set[str],
) -> bool:
    if not relevance_tokens:
        return False
    blob = f"{title} {snippet}".lower()
    hits = sum(1 for tok in relevance_tokens if tok in blob)
    need = 2 if len(relevance_tokens) >= 16 else 1
    return hits >= need


def _thread_matches_prompt(
    title: str,
    snippet: str,
    prompt_text: str,
) -> bool:
    toks = [t for t in re.findall(r"[a-zA-Z0-9áéíóúñü]{4,}", (prompt_text or "").lower())]
    if not toks:
        return True
    blob = f"{title} {snippet}".lower()
    uniq = []
    seen = set()
    for t in toks:
        if t in seen:
            continue
        seen.add(t)
        uniq.append(t)
    hits = sum(1 for t in uniq[:14] if t in blob)
    need = 2 if len(uniq) >= 6 else 1
    return hits >= need


def fetch_reddit_threads_for_content_plan(
    *,
    country_iso: str,
    ahrefs_keywords: List[str],
    prompt_texts: List[str],
    max_threads: int = 12,
    min_threads: int = 3,
    serp_depth: int = 48,
    page_markdown: str = "",
    domain: str = "",
    serp_months_windows: Optional[List[int]] = None,
) -> Tuple[List[Dict[str, str]], Optional[str]]:
    """
    SERP Google (DataForSEO) site:reddit.com. Requiere keywords Ahrefs y/o on-page para armar consultas y filtrar relevancia.
    Prueba ventanas temporales (p. ej. 3 y 12 meses) hasta reunir min_threads hilos válidos.
    """
    if not dfs.configured():
        return [], "DataForSEO no configurado (DATAFORSEO_LOGIN / DATAFORSEO_PASSWORD)."

    dom = (domain or "").strip().lower()
    seeds = extract_seeds_from_markdown(page_markdown, dom) if (page_markdown or "").strip() else []
    phrases = _reddit_search_phrases(ahrefs_keywords, prompt_texts, page_markdown, dom)
    if not phrases:
        return [], (
            "No hay frases de búsqueda para Reddit: cargá keywords Ahrefs y/o activá on-page DataForSEO "
            "(content_parsing de la home) para entender el sitio."
        )

    relevance_tokens = significant_tokens_from_seeds(seeds, ahrefs_keywords or [])
    if not relevance_tokens:
        return [], (
            "No se pudo derivar vocabulario del negocio (on-page vacío y sin keywords Ahrefs). "
            "Sin eso no buscamos hilos Reddit para evitar resultados aleatorios."
        )

    loc, lang = _location_language(country_iso or "US")
    want_min = max(1, int(min_threads))
    want_max = max(want_min, int(max_threads))
    month_windows = [int(m) for m in (serp_months_windows or [6]) if int(m) > 0]
    if not month_windows:
        month_windows = [6]

    collected: List[Dict[str, str]] = []
    seen_url: set[str] = set()
    seen_post_id: set[str] = set()
    last_err: Optional[str] = None
    serp_calls = 0
    max_serp_calls = 8
    serp_timeout_s = 18.0

    prompt_rows = _prompt_query_rows(prompt_texts)
    if not prompt_rows:
        prompt_rows = [(phrases[0], phrases[0])] if phrases else []
    cutoff_date = date.today() - timedelta(days=183)
    after_cutoff_ts = int(datetime.combine(cutoff_date, datetime.min.time(), tzinfo=timezone.utc).timestamp())

    def _consider_row(row: Dict[str, str], q: str, months: int, prompt_text: str) -> None:
        nonlocal collected
        u = row["url"]
        if u in seen_url:
            return
        pid = _reddit_thread_post_id_key(u)
        if pid and pid in seen_post_id:
            return
        business_match = _thread_matches_business(row.get("title") or "", row.get("snippet") or "", relevance_tokens)
        prompt_match = _thread_matches_prompt(row.get("title") or "", row.get("snippet") or "", prompt_text)
        # Flexibilización: exigimos match de prompt; el match de negocio queda como señal blanda.
        if not prompt_match:
            return
        meta = _reddit_thread_meta(u)
        if not meta or not reddit_thread_is_commentable(meta):
            return
        if meta.get("created_utc", 0) < after_cutoff_ts:
            return
        if int(meta.get("num_comments") or 0) < 2:
            return
        seen_url.add(u)
        if pid:
            seen_post_id.add(pid)
        collected.append(
            {
                "url": u,
                "title": ((meta or {}).get("title") or row.get("title") or "")[:300],
                "snippet": row.get("snippet") or "",
                "serp_keyword": q[:500],
                "serp_months_window": months,
                "business_match": bool(business_match),
                "json_validated": bool(meta),
                "created_utc": int((meta or {}).get("created_utc") or 0),
                "num_comments": int((meta or {}).get("num_comments") or 0),
                "subreddit": (((meta or {}).get("subreddit") or "")[:80]),
                "prompt_text": prompt_text[:500],
            }
        )

    for months in month_windows:
        after = reddit_serp_after_date_iso(months)
        for original_prompt, query_seed in prompt_rows:
            if len(collected) >= want_max:
                break
            if serp_calls >= max_serp_calls:
                break
            q = f"site:reddit.com {query_seed} after:{after}"
            try:
                serp_calls += 1
                serp = dfs.serp_google_organic(q, loc, lang, serp_depth, timeout_s=serp_timeout_s)
            except Exception as e:
                logger.warning("reddit serp request failed: %s", e)
                last_err = str(e)[:200]
                continue
            if not serp:
                last_err = last_err or "SERP sin resultado o error de API."
                continue
            rows = _extract_organic_threads(serp)
            for row in rows:
                before = len(collected)
                _consider_row(row, q, months, original_prompt)
                if len(collected) > before:
                    break
        # Si faltan hilos, ampliar con consultas de seeds generales.
        if len(collected) < want_min:
            for phrase in phrases:
                if len(collected) >= want_max:
                    break
                if serp_calls >= max_serp_calls:
                    break
                q = f"site:reddit.com {phrase} after:{after}"
                try:
                    serp_calls += 1
                    serp = dfs.serp_google_organic(q, loc, lang, serp_depth, timeout_s=serp_timeout_s)
                except Exception as e:
                    logger.warning("reddit serp request failed: %s", e)
                    last_err = str(e)[:200]
                    continue
                if not serp:
                    continue
                for row in _extract_organic_threads(serp):
                    if len(collected) >= want_max:
                        break
                    _consider_row(row, q, months, phrase)
        if len(collected) >= want_min:
            break

    if not collected:
        return [], (
            last_err
            or "No hubo hilos Reddit que superen el filtro de relevancia (título/snippet vs tu nicho). "
            "Probá más keywords Ahrefs o revisá que el on-page refleje el negocio."
        )

    # Diversificar: máximo 1 hilo por prompt cuando sea posible.
    if prompt_rows:
        first_by_prompt: Dict[str, Dict[str, Any]] = {}
        rest: List[Dict[str, Any]] = []
        for th in collected:
            ptxt = str(th.get("prompt_text") or "").strip()
            if ptxt and ptxt not in first_by_prompt:
                first_by_prompt[ptxt] = th
            else:
                rest.append(th)
        ordered = list(first_by_prompt.values()) + rest
    else:
        ordered = collected
    return ordered[:want_max], None


def enrich_reddit_threads_with_body_text(
    threads: List[Dict[str, str]],
    *,
    max_chars_per_thread: int = 3200,
) -> List[Dict[str, Any]]:
    """
    Añade thread_text (post + comentarios vía Reddit .json) para que OpenAI redacte
    comentarios que respondan al contenido real del hilo.
    """
    from app.dashboard.source_page_fetch import fetch_reddit_thread_text_for_plan

    out: List[Dict[str, Any]] = []
    for th in threads or []:
        row: Dict[str, Any] = dict(th)
        url = (row.get("url") or "").strip()
        blob = fetch_reddit_thread_text_for_plan(url, max_chars=max_chars_per_thread) if url else ""
        row["thread_text"] = blob
        out.append(row)
    return out
