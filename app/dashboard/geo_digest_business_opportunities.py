"""
Digest GEO · Oportunidades de negocio: huecos en competidores a partir de reseñas y comentarios.

Recolecta señales (Google, Trustpilot, Clutch, Reddit, YouTube, LinkedIn) en el idioma del mercado
y en inglés, las agrupa por tema, rankea por frecuencia y redacta oportunidades para el cliente.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from urllib.parse import quote_plus, urlparse

from app.dashboard import dataforseo_client as dfs
from app.dashboard.analytics import openai_chat_output_limit_kwargs, openai_chat_sampling_kwargs
from app.dashboard.geo_digest_competitors import pick_competitors
from app.dashboard.gmb_profile import (
    places_configured,
    places_details,
    places_search_text,
    reviews_from_places,
)
from app.dashboard.scan_api_costs import record_openai_chat_response

logger = logging.getLogger(__name__)

MAX_COMPETITORS = 3
MAX_SIGNALS_PER_CHANNEL = 12
MAX_OPPORTUNITIES = 8
MAX_JUSTIFICATION_SOURCES = 5
OPENAI_MODEL = os.getenv("GEO_DIGEST_OPP_MODEL", "gpt-6-luna").strip() or "gpt-6-luna"
SERP_TIMEOUT = float(os.getenv("GEO_DIGEST_OPP_SERP_TIMEOUT", "45"))

_COMPLAINT_RE = re.compile(
    r"("
    r"wish|would love|should (?:have|be|offer)|missing|lack(?:s|ing)?|never|"
    r"too slow|too expensive|poor|worst|awful|terrible|disappointed|frustrat|"
    r"but |however |except |unfortunately|"
    r"ojal[aá]|me gustar[ií]a|falta|faltan|lento|lenta|caro|cara|pésimo|pesimo|"
    r"horrible|decepcion|frustra|pero |aunque |no responde|no contest|"
    r"tardan|demoran|malo|mala|peor|sin soporte|sin soporte"
    r")",
    re.I,
)
_WS_RE = re.compile(r"\s+")
_YT_ID_RE = re.compile(r"(?:v=|/shorts/|youtu\.be/)([A-Za-z0-9_-]{6,20})")


def _host(url: str) -> str:
    try:
        h = (urlparse(url if "://" in url else "https://" + url).netloc or "").lower()
    except Exception:
        h = ""
    return h[4:] if h.startswith("www.") else h


def _text(value: Any) -> str:
    return _WS_RE.sub(" ", str(value or "").strip())


def _clip(text: str, limit: int = 320) -> str:
    cleaned = _text(text)
    if len(cleaned) <= limit:
        return cleaned
    cut = cleaned[: limit - 1].rsplit(" ", 1)[0]
    return (cut or cleaned[: limit - 1]) + "…"


def detect_language(text: str) -> str:
    """Heuristic coarse language label for evidence (es|en|other)."""
    t = (text or "").lower()
    if not t:
        return "other"
    es_hits = len(re.findall(r"\b(que|por|para|con|una|los|las|del|está|esta|muy|pero|también|tambien|ojalá|ojala)\b", t))
    en_hits = len(re.findall(r"\b(the|and|for|with|that|this|but|would|should|they|their|not|have)\b", t))
    if es_hits > en_hits and es_hits >= 2:
        return "es"
    if en_hits > es_hits and en_hits >= 2:
        return "en"
    if es_hits and not en_hits:
        return "es"
    if en_hits and not es_hits:
        return "en"
    return "other"


def looks_like_complaint(text: str, rating: Optional[float] = None) -> bool:
    """True if rating suggests dissatisfaction or text has complaint/wish language."""
    if rating is not None:
        try:
            if float(rating) < 5.0:
                return True
        except (TypeError, ValueError):
            pass
    return bool(_COMPLAINT_RE.search(text or ""))


def compute_relevance(
    mention_count: int,
    mention_share: float,
    channels: Sequence[str],
) -> int:
    """
    Relevancia 0–100 por frecuencia.
    - base = round(100 * mention_share)
    - si mention_count == 1 → relevance ≤ 35
    - si mention_count >= 5 → no bajar del base
    - +5 por canal adicional distinto (cap +15)
    """
    count = max(0, int(mention_count or 0))
    share = max(0.0, min(1.0, float(mention_share or 0.0)))
    base = int(round(100.0 * share))
    uniq = {str(c).lower() for c in (channels or []) if c}
    boost = min(15, max(0, len(uniq) - 1) * 5)
    relevance = base + boost
    if count <= 1:
        relevance = min(relevance, 35)
    elif count < 5:
        # Soft dampen low volume: keep some of base but don't over-rank singles-ish.
        relevance = min(relevance, max(base, 35 + count * 8) + boost)
    relevance = max(0, min(100, relevance))
    return relevance


def stable_opp_id(competitor_domain: str, theme: str) -> str:
    raw = f"{_host(competitor_domain) or competitor_domain}:{(theme or '').strip().lower()}"
    return "opp_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def _serp_organic_rows(serp: Optional[Dict[str, Any]], *, limit: int = 8) -> List[Dict[str, str]]:
    if not serp or not isinstance(serp, dict):
        return []
    items = serp.get("items")
    if not isinstance(items, list):
        return []
    out: List[Dict[str, str]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        typ = (it.get("type") or "").strip().lower()
        if typ and typ != "organic":
            continue
        url = _text(it.get("url"))
        if not url:
            continue
        out.append(
            {
                "url": url,
                "title": _clip(_text(it.get("title")), 200),
                "snippet": _clip(_text(it.get("description") or it.get("snippet") or it.get("extended_snippet")), 400),
            }
        )
        if len(out) >= limit:
            break
    return out


def _youtube_video_id(url: str) -> str:
    m = _YT_ID_RE.search(url or "")
    return m.group(1) if m else ""


def _mk_signal(
    *,
    channel: str,
    competitor_name: str,
    competitor_domain: str,
    quote: str,
    url: str,
    rating: Optional[float] = None,
    language: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    q = _clip(quote, 420)
    u = _text(url)
    if not q or not u.startswith(("http://", "https://")):
        return None
    if not looks_like_complaint(q, rating):
        return None
    return {
        "channel": channel,
        "competitor_name": competitor_name,
        "competitor_domain": competitor_domain,
        "quote": q,
        "url": u,
        "rating": float(rating) if rating is not None else None,
        "language": language or detect_language(q),
    }


# ---------------------------------------------------------------------------
# Collectors
# ---------------------------------------------------------------------------


def collect_google_signals(
    competitor: Dict[str, Any],
    *,
    country_iso: str,
    english: bool,
) -> Tuple[List[Dict[str, Any]], float]:
    """Places reviews (sync). Cost tracked as 0 for Places; DFS fallback not billed here either."""
    name = str(competitor.get("name") or competitor.get("domain") or "").strip()
    domain = _host(str(competitor.get("domain") or ""))
    if not name or not places_configured():
        return [], 0.0
    region = (country_iso or "").upper()[:2]
    lang = "en" if english else "es"
    signals: List[Dict[str, Any]] = []
    try:
        places = places_search_text(f"{name} {domain}".strip(), region_code=region, language_code=lang)
        if not places and not english:
            places = places_search_text(f"{name} {domain}".strip(), region_code=region, language_code="en")
        place = places[0] if places else None
        if not place:
            return [], 0.0
        pid = _text(place.get("id") or place.get("name")).split("/")[-1]
        details = places_details(pid, language_code=lang) if pid else {}
        if not details and not english:
            details = places_details(pid, language_code="en") if pid else {}
        reviews = reviews_from_places(details or place)
        maps_url = _text((details or place).get("googleMapsUri")) or (
            f"https://www.google.com/maps/search/?api=1&query={quote_plus(name)}" if name else ""
        )
        for rev in reviews:
            rating = rev.get("rating")
            try:
                rating_f = float(rating) if rating is not None else None
            except (TypeError, ValueError):
                rating_f = None
            sig = _mk_signal(
                channel="google",
                competitor_name=name,
                competitor_domain=domain,
                quote=_text(rev.get("text")),
                url=maps_url,
                rating=rating_f,
            )
            if sig:
                signals.append(sig)
            if len(signals) >= MAX_SIGNALS_PER_CHANNEL:
                break
    except Exception as e:
        logger.warning("opp google signals %s failed: %s", name, e)
    return signals[:MAX_SIGNALS_PER_CHANNEL], 0.0


def _serp_site_signals(
    *,
    channel: str,
    site: str,
    competitor: Dict[str, Any],
    country_iso: str,
    english: bool,
    depth: int = 8,
) -> Tuple[List[Dict[str, Any]], float]:
    name = str(competitor.get("name") or "").strip()
    domain = _host(str(competitor.get("domain") or ""))
    if not name or not dfs.configured():
        return [], 0.0
    loc, lang = dfs.ads_location_language(country_iso)
    # Market language SERP; when not EN, also run an English SERP to catch EN mentions.
    queries = [f'site:{site} "{name}"']
    if not english and (lang or "").lower()[:2] != "en":
        queries.append(f'site:{site} "{name}" review OR complaint OR "wish they"')
    signals: List[Dict[str, Any]] = []
    cost = 0.0
    seen_urls: set = set()
    for q in queries:
        try:
            serp = dfs.serp_google_organic(q, loc, "en" if "review OR" in q else lang, depth, timeout_s=SERP_TIMEOUT)
            # Cost is recorded inside _post_json; approximate via pricing if needed — use 0 extra bookkeeping
            # beyond what scan_api_costs already logs. Keep local cost bump for digest summary.
            cost += float(os.getenv("DATAFORSEO_SERP_USD_HINT", "0.002") or 0.002)
            for row in _serp_organic_rows(serp, limit=depth):
                url = row["url"]
                if url in seen_urls:
                    continue
                seen_urls.add(url)
                blob = f"{row['title']}. {row['snippet']}".strip()
                sig = _mk_signal(
                    channel=channel,
                    competitor_name=name,
                    competitor_domain=domain,
                    quote=blob,
                    url=url,
                )
                if sig:
                    signals.append(sig)
                if len(signals) >= MAX_SIGNALS_PER_CHANNEL:
                    return signals[:MAX_SIGNALS_PER_CHANNEL], cost
        except Exception as e:
            logger.warning("opp serp %s %s failed: %s", channel, name, e)
    return signals[:MAX_SIGNALS_PER_CHANNEL], cost


def collect_trustpilot_signals(competitor: Dict[str, Any], *, country_iso: str, english: bool) -> Tuple[List[Dict[str, Any]], float]:
    return _serp_site_signals(channel="trustpilot", site="trustpilot.com", competitor=competitor, country_iso=country_iso, english=english)


def collect_clutch_signals(competitor: Dict[str, Any], *, country_iso: str, english: bool) -> Tuple[List[Dict[str, Any]], float]:
    return _serp_site_signals(channel="clutch", site="clutch.co", competitor=competitor, country_iso=country_iso, english=english)


def collect_reddit_signals(competitor: Dict[str, Any], *, country_iso: str, english: bool) -> Tuple[List[Dict[str, Any]], float]:
    return _serp_site_signals(channel="reddit", site="reddit.com", competitor=competitor, country_iso=country_iso, english=english)


def collect_linkedin_signals(competitor: Dict[str, Any], *, country_iso: str, english: bool) -> Tuple[List[Dict[str, Any]], float]:
    return _serp_site_signals(channel="linkedin", site="linkedin.com", competitor=competitor, country_iso=country_iso, english=english, depth=6)


def collect_youtube_signals(competitor: Dict[str, Any], *, country_iso: str, english: bool) -> Tuple[List[Dict[str, Any]], float]:
    name = str(competitor.get("name") or "").strip()
    domain = _host(str(competitor.get("domain") or ""))
    if not name or not dfs.configured():
        return [], 0.0
    loc, lang = dfs.ads_location_language(country_iso)
    cost = 0.0
    signals: List[Dict[str, Any]] = []
    try:
        q = f'site:youtube.com "{name}"'
        serp = dfs.serp_google_organic(q, loc, lang, 6, timeout_s=SERP_TIMEOUT)
        cost += float(os.getenv("DATAFORSEO_SERP_USD_HINT", "0.002") or 0.002)
        rows = _serp_organic_rows(serp, limit=4)
        for row in rows:
            vid = _youtube_video_id(row["url"])
            if not vid:
                # Snippet-only signal from SERP
                sig = _mk_signal(
                    channel="youtube",
                    competitor_name=name,
                    competitor_domain=domain,
                    quote=f"{row['title']}. {row['snippet']}",
                    url=row["url"],
                )
                if sig:
                    signals.append(sig)
                continue
            try:
                comments = dfs.fetch_youtube_video_comments_live(vid, country_iso=country_iso, limit=10)
                cost += float(os.getenv("DATAFORSEO_YT_COMMENTS_USD_HINT", "0.002") or 0.002)
            except Exception as e:
                logger.warning("opp youtube comments %s failed: %s", vid, e)
                comments = []
            watch_url = f"https://www.youtube.com/watch?v={vid}"
            for cmt in comments:
                sig = _mk_signal(
                    channel="youtube",
                    competitor_name=name,
                    competitor_domain=domain,
                    quote=cmt,
                    url=watch_url,
                )
                if sig:
                    signals.append(sig)
                if len(signals) >= MAX_SIGNALS_PER_CHANNEL:
                    break
            if len(signals) >= MAX_SIGNALS_PER_CHANNEL:
                break
    except Exception as e:
        logger.warning("opp youtube %s failed: %s", name, e)
    return signals[:MAX_SIGNALS_PER_CHANNEL], cost


def collect_all_signals_for_competitor(
    competitor: Dict[str, Any],
    *,
    country_iso: str,
    english: bool,
) -> Tuple[List[Dict[str, Any]], float]:
    collectors = (
        collect_google_signals,
        collect_trustpilot_signals,
        collect_clutch_signals,
        collect_reddit_signals,
        collect_youtube_signals,
        collect_linkedin_signals,
    )
    signals: List[Dict[str, Any]] = []
    cost = 0.0
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(fn, competitor, country_iso=country_iso, english=english): fn.__name__ for fn in collectors}
        for f in as_completed(futs):
            try:
                rows, c = f.result()
                signals.extend(rows or [])
                cost += float(c or 0)
            except Exception as e:
                logger.warning("opp collector %s failed: %s", futs[f], e)
    # Dedupe by quote prefix + url
    seen: set = set()
    uniq: List[Dict[str, Any]] = []
    for s in signals:
        key = (_text(s.get("url")), _text(s.get("quote")).lower()[:120])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(s)
    return uniq, cost


# ---------------------------------------------------------------------------
# Clustering + synthesis
# ---------------------------------------------------------------------------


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


def _heuristic_theme(quote: str) -> str:
    q = (quote or "").lower()
    rules = (
        (("slow", "lento", "tardan", "demoran", "respuesta", "support", "soporte", "atención", "atencion"), "soporte lento"),
        (("price", "precio", "caro", "cara", "expensive", "cost"), "precio"),
        (("quality", "calidad", "bug", "broken", "roto", "falla"), "calidad"),
        (("feature", "falta", "missing", "wish", "ojalá", "ojala", "should"), "funcionalidad faltante"),
        (("delivery", "entrega", "shipping", "envío", "envio"), "entrega"),
    )
    for keys, theme in rules:
        if any(k in q for k in keys):
            return theme
    return "otra insatisfacción"


def cluster_signals_heuristic(signals: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Group by competitor + heuristic theme; compute frequency metrics."""
    buckets: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    by_comp_total: Dict[str, int] = {}
    for s in signals:
        if not isinstance(s, dict):
            continue
        dom = _host(str(s.get("competitor_domain") or "")) or str(s.get("competitor_name") or "")
        theme = _heuristic_theme(str(s.get("quote") or ""))
        buckets.setdefault((dom, theme), []).append(s)
        by_comp_total[dom] = by_comp_total.get(dom, 0) + 1

    clusters: List[Dict[str, Any]] = []
    for (dom, theme), rows in buckets.items():
        channels = sorted({str(r.get("channel") or "") for r in rows if r.get("channel")})
        total = max(1, by_comp_total.get(dom, len(rows)))
        share = len(rows) / float(total)
        with_url = [r for r in rows if _text(r.get("url")).startswith("http")]
        if not with_url:
            continue
        primary = with_url[0]
        clusters.append(
            {
                "theme": theme,
                "competitor_name": str(primary.get("competitor_name") or ""),
                "competitor_domain": dom,
                "signals": with_url,
                "mention_count": len(with_url),
                "mention_share": round(share, 4),
                "channels": channels,
                "relevance": compute_relevance(len(with_url), share, channels),
            }
        )
    clusters.sort(key=lambda c: (-int(c["relevance"]), -int(c["mention_count"]), c["theme"]))
    return clusters


def synthesize_opportunities_openai(
    clusters: Sequence[Dict[str, Any]],
    *,
    brand_name: str,
    english: bool,
    signals: Sequence[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], int]:
    """
    One OpenAI call: re-cluster cross-language themes if needed and write client-facing copy.
    Returns (opportunity payloads, openai_calls).
    """
    if not clusters:
        return [], 0
    if not (os.getenv("OPENAI_API_KEY") or "").strip():
        return [_cluster_to_opportunity(c, brand_name=brand_name, english=english) for c in clusters[:MAX_OPPORTUNITIES]], 0

    # Compact signal index for the model
    indexed = []
    for i, s in enumerate(signals[:80]):
        indexed.append(
            {
                "i": i,
                "channel": s.get("channel"),
                "competitor": s.get("competitor_name"),
                "domain": s.get("competitor_domain"),
                "quote": s.get("quote"),
                "url": s.get("url"),
                "rating": s.get("rating"),
                "language": s.get("language"),
            }
        )
    lang_rule = (
        "Write title, summary and why_it_matters in English (tú→you for the client)."
        if english
        else "Escribe title, summary y why_it_matters en español con tuteo (tú/tu). Nunca vos ni usted."
    )
    prompt = f"""Eres analista comercial de CreceRank. Marca cliente: {brand_name}.

Tienes señales (reseñas/comentarios) sobre COMPETIDORES. Agrupa por tema semántico
(incluso si unas están en español y otras en inglés) y genera oportunidades de negocio
para {brand_name}: qué puede ofrecer o mejorar para ganar a clientes insatisfechos del rival.

{lang_rule}
- Solo usa lo que está en las señales. No inventes URLs ni citas.
- Cada oportunidad necesita al menos un evidence index (i) con URL.
- Prioriza temas con más menciones / share alto.
- Máximo {MAX_OPPORTUNITIES} oportunidades.
- JSON estricto, sin markdown:
{{"opportunities":[{{"theme":"...","competitor_name":"...","competitor_domain":"...","signal_indexes":[0,1],"title":"...","summary":"...","why_it_matters":"..."}}]}}

Señales:
{json.dumps(indexed, ensure_ascii=False)}
"""
    try:
        from app.setup.ai_logic import _client

        resp = _client().chat.completions.create(
            model=OPENAI_MODEL,
            messages=[{"role": "user", "content": prompt}],
            **openai_chat_sampling_kwargs(0.2, model=OPENAI_MODEL),
            **openai_chat_output_limit_kwargs(2200, model=OPENAI_MODEL),
        )
        record_openai_chat_response(resp)
        raw = _strip_json_fence((resp.choices[0].message.content or "").strip())
        data = json.loads(raw)
        rows = data.get("opportunities") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            return [_cluster_to_opportunity(c, brand_name=brand_name, english=english) for c in clusters[:MAX_OPPORTUNITIES]], 1

        # Totals per competitor for share
        by_comp_total: Dict[str, int] = {}
        for s in signals:
            dom = _host(str(s.get("competitor_domain") or "")) or str(s.get("competitor_name") or "")
            by_comp_total[dom] = by_comp_total.get(dom, 0) + 1

        out: List[Dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            idxs = row.get("signal_indexes") or []
            picked: List[Dict[str, Any]] = []
            for ix in idxs:
                try:
                    i = int(ix)
                except (TypeError, ValueError):
                    continue
                if 0 <= i < len(signals):
                    picked.append(signals[i])
            picked = [p for p in picked if _text(p.get("url")).startswith("http")]
            if not picked:
                continue
            dom = _host(str(row.get("competitor_domain") or picked[0].get("competitor_domain") or ""))
            channels = sorted({str(p.get("channel") or "") for p in picked if p.get("channel")})
            total = max(1, by_comp_total.get(dom, len(picked)))
            share = len(picked) / float(total)
            theme = _text(row.get("theme")) or _heuristic_theme(picked[0].get("quote") or "")
            opp = _build_opportunity_payload(
                theme=theme,
                competitor_name=_text(row.get("competitor_name")) or str(picked[0].get("competitor_name") or ""),
                competitor_domain=dom,
                signals=picked,
                mention_count=len(picked),
                mention_share=share,
                channels=channels,
                title=_text(row.get("title")),
                summary=_text(row.get("summary")),
                why=_text(row.get("why_it_matters")),
                brand_name=brand_name,
                english=english,
            )
            if opp:
                out.append(opp)
            if len(out) >= MAX_OPPORTUNITIES:
                break
        if not out:
            return [_cluster_to_opportunity(c, brand_name=brand_name, english=english) for c in clusters[:MAX_OPPORTUNITIES]], 1
        out.sort(key=lambda o: (-int(o.get("relevance") or 0), -int(o.get("mention_count") or 0)))
        return out[:MAX_OPPORTUNITIES], 1
    except Exception as e:
        logger.warning("opp openai synthesis failed: %s", e)
        return [_cluster_to_opportunity(c, brand_name=brand_name, english=english) for c in clusters[:MAX_OPPORTUNITIES]], 1


def _fallback_copy(theme: str, competitor_name: str, brand_name: str, *, english: bool) -> Tuple[str, str, str]:
    if english:
        title = f"Win customers unhappy with {competitor_name}'s {theme}"
        summary = f"People complain about {theme} at {competitor_name}. Offer a clearer alternative from {brand_name}."
        why = f"Repeated feedback about {competitor_name} shows a gap you can cover."
    else:
        title = f"Gana clientes insatisfechos con {theme} de {competitor_name}"
        summary = f"La gente se queja de {theme} en {competitor_name}. Ofrece una alternativa más clara desde {brand_name}."
        why = f"Ese reclamo se repite sobre {competitor_name}: es un hueco que puedes cubrir."
    return title, summary, why


def _build_opportunity_payload(
    *,
    theme: str,
    competitor_name: str,
    competitor_domain: str,
    signals: Sequence[Dict[str, Any]],
    mention_count: int,
    mention_share: float,
    channels: Sequence[str],
    title: str,
    summary: str,
    why: str,
    brand_name: str,
    english: bool,
) -> Optional[Dict[str, Any]]:
    with_url = [s for s in signals if _text(s.get("url")).startswith("http")]
    if not with_url:
        return None
    primary = with_url[0]
    if not title or not summary:
        ft, fs, fw = _fallback_copy(theme, competitor_name, brand_name, english=english)
        title = title or ft
        summary = summary or fs
        why = why or fw
    sources = []
    seen = set()
    for s in with_url:
        u = _text(s.get("url"))
        if u in seen:
            continue
        seen.add(u)
        sources.append(
            {
                "channel": s.get("channel") or "other",
                "url": u,
                "quote": _clip(s.get("quote") or "", 360),
                "rating": s.get("rating"),
                "language": s.get("language") or detect_language(str(s.get("quote") or "")),
            }
        )
        if len(sources) >= MAX_JUSTIFICATION_SOURCES:
            break
    channel = channels[0] if len(channels) == 1 else ("mixed" if len(channels) > 1 else str(primary.get("channel") or "other"))
    return {
        "id": stable_opp_id(competitor_domain or competitor_name, theme),
        "title": _clip(title, 160),
        "summary": _clip(summary, 420),
        "competitor_name": competitor_name,
        "competitor_domain": competitor_domain,
        "channel": channel,
        "relevance": compute_relevance(mention_count, mention_share, channels),
        "mention_count": int(mention_count),
        "mention_share": round(float(mention_share), 4),
        "evidence_quote": _clip(primary.get("quote") or "", 360),
        "evidence_url": _text(primary.get("url")),
        "evidence_rating": primary.get("rating"),
        "justification": {"theme": theme, "sources": sources},
        "why_it_matters": _clip(why, 360),
    }


def _cluster_to_opportunity(cluster: Dict[str, Any], *, brand_name: str, english: bool) -> Optional[Dict[str, Any]]:
    theme = str(cluster.get("theme") or "otra insatisfacción")
    name = str(cluster.get("competitor_name") or "")
    title, summary, why = _fallback_copy(theme, name, brand_name, english=english)
    return _build_opportunity_payload(
        theme=theme,
        competitor_name=name,
        competitor_domain=str(cluster.get("competitor_domain") or ""),
        signals=list(cluster.get("signals") or []),
        mention_count=int(cluster.get("mention_count") or 0),
        mention_share=float(cluster.get("mention_share") or 0),
        channels=list(cluster.get("channels") or []),
        title=title,
        summary=summary,
        why=why,
        brand_name=brand_name,
        english=english,
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def build_business_opportunities(
    *,
    brand_name: str,
    brand_domain: str,
    brand_visibility: Optional[float],
    competitors: Sequence[Dict[str, Any]],
    country_iso: str,
    english: bool,
    progress: Optional[Callable[[str, Dict[str, Any]], None]] = None,
    competitors_by_prompt: Optional[Dict[str, Any]] = None,
    brand_visibility_by_prompt: Optional[Dict[str, Any]] = None,
    collect_fn: Callable[..., Tuple[List[Dict[str, Any]], float]] = collect_all_signals_for_competitor,
    synthesize_fn: Callable[..., Tuple[List[Dict[str, Any]], int]] = synthesize_opportunities_openai,
) -> Dict[str, Any]:
    """
    {items, meta, cost: {dfseo_usd, openai_calls}, warnings}.
    items ordenados por relevance desc; cada uno con evidence_url obligatorio.
    """
    cost = {"dfseo_usd": 0.0, "openai_calls": 0}
    warnings: List[str] = []

    def _p(step: str, **info: Any) -> None:
        if progress:
            try:
                progress(step, info)
            except Exception:
                pass

    chosen, skipped = pick_competitors(
        competitors,
        brand_visibility=brand_visibility,
        brand_domain=brand_domain,
        limit=MAX_COMPETITORS,
        competitors_by_prompt=competitors_by_prompt,
        brand_visibility_by_prompt=brand_visibility_by_prompt,
    )
    meta: Dict[str, Any] = {
        "competitors_considered": len(chosen),
        "skipped_no_domain": skipped[:5],
        "signals_total": 0,
        "places_configured": places_configured(),
        "dfs_configured": dfs.configured(),
    }
    if skipped:
        warnings.append(
            ("Competitors without a known domain were skipped: " if english else "Se saltaron competidores sin dominio conocido: ")
            + ", ".join(skipped[:5])
        )
    if not chosen:
        return {"items": [], "meta": meta, "cost": cost, "warnings": warnings}

    all_signals: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=MAX_COMPETITORS) as ex:
        futs = {
            ex.submit(collect_fn, c, country_iso=country_iso, english=english): c for c in chosen
        }
        for f in as_completed(futs):
            c = futs[f]
            try:
                rows, c_cost = f.result()
                all_signals.extend(rows or [])
                cost["dfseo_usd"] += float(c_cost or 0)
                _p("competitor", domain=c.get("domain") or "")
            except Exception as e:
                logger.warning("opp collect %s failed: %s", c.get("domain"), e)
                warnings.append(f"{c.get('name') or c.get('domain')}: {e}")

    meta["signals_total"] = len(all_signals)
    if not all_signals:
        if english:
            warnings.append("No review or comment signals found for competitors.")
        else:
            warnings.append("No encontramos reseñas o comentarios útiles sobre los competidores.")
        return {"items": [], "meta": meta, "cost": cost, "warnings": warnings}

    _p("cluster")
    clusters = cluster_signals_heuristic(all_signals)
    meta["clusters"] = len(clusters)
    _p("synthesize")
    items, oi_calls = synthesize_fn(clusters, brand_name=brand_name, english=english, signals=all_signals)
    cost["openai_calls"] += int(oi_calls or 0)
    # Hard filter: must have evidence_url
    items = [i for i in (items or []) if isinstance(i, dict) and _text(i.get("evidence_url")).startswith("http")]
    items.sort(key=lambda i: (-int(i.get("relevance") or 0), -int(i.get("mention_count") or 0)))
    items = items[:MAX_OPPORTUNITIES]
    meta["opportunities"] = len(items)
    return {"items": items, "meta": meta, "cost": cost, "warnings": warnings}
