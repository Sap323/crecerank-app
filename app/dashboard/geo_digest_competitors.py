"""
Digest GEO · Competidores: los 2 rivales más relevantes y por qué la IA (o su sitio) les saca ventaja.

Toma los competidores del último análisis (scan.summary["competitors"]: visibilidad IA y posición media).
Si alguno supera a la marca en visibilidad total, elige esos. Si la marca va 1ª en el conjunto,
igual elige a los más cercanos (priorizando a los que ganan en prompts sueltos) y compara:

- autoridad: DR (Ahrefs; si falta, rank de DataForSEO), dominios de referencia y backlinks (DataForSEO backlinks/summary)
- Google: keywords orgánicas y tráfico estimado (DataForSEO Labs domain_rank_overview) + puntaje PageSpeed (Lighthouse)
- contenido: páginas en el sitemap
- técnica: checks del digest que el competidor pasa y la marca no
- redes: perfiles sociales enlazados desde la home

Cada competidor sale con `reasons`: las métricas donde gana (con margen), ordenadas por impacto, y un consejo.
"""
from __future__ import annotations

import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

from app.dashboard import dataforseo_client as dfs
from app.dashboard.ahrefs_client import ahrefs_api_configured, fetch_current_domain_rating
from app.dashboard.geo_digest_content import fetch_sitemap_urls
from app.dashboard.geo_recommendations import technical_basics_for_url
from app.dashboard.scan_api_costs import pricing_config

logger = logging.getLogger(__name__)

MAX_COMPETITORS = 2
MAX_REASONS = 4
MAX_PROMPT_WINS = 2
AHREFS_UNITS_PER_DR_CALL = 50.0

# (id, mayor-es-mejor, peso para ordenar razones)
METRICS: Tuple[Tuple[str, bool, int], ...] = (
    ("domain_rating", True, 100),
    ("referring_domains", True, 95),
    ("backlinks", True, 60),
    ("organic_traffic", True, 90),
    ("organic_keywords", True, 85),
    ("pages", True, 70),
    ("technical_ok", True, 65),
    ("social_platforms", True, 50),
    ("pagespeed", True, 40),
)
METRIC_WEIGHT = {m: w for m, _hb, w in METRICS}

_SOCIAL_HOSTS: Tuple[Tuple[str, str], ...] = (
    ("instagram.com", "Instagram"),
    ("linkedin.com", "LinkedIn"),
    ("youtube.com", "YouTube"),
    ("youtu.be", "YouTube"),
    ("tiktok.com", "TikTok"),
    ("x.com", "X"),
    ("twitter.com", "X"),
    ("facebook.com", "Facebook"),
    ("threads.net", "Threads"),
    ("pinterest.com", "Pinterest"),
    ("reddit.com", "Reddit"),
    ("github.com", "GitHub"),
)
_HREF_RE = re.compile(r"""href\s*=\s*["']([^"']+)["']""", re.I)


def _host(url: str) -> str:
    try:
        h = (urlparse(url if "://" in url else "https://" + url).netloc or "").lower()
    except Exception:
        h = ""
    return h[4:] if h.startswith("www.") else h


def _num(v: Any) -> Optional[float]:
    try:
        if v is None:
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def social_platforms_from_html(html: str, *, own_host: str = "") -> List[str]:
    """Plataformas sociales enlazadas desde la home (sin repetir, orden estable)."""
    out: List[str] = []
    for m in _HREF_RE.finditer(html or ""):
        href = m.group(1).strip()
        if not href.startswith(("http://", "https://")):
            continue
        h = _host(href)
        if not h or h == own_host:
            continue
        for dom, label in _SOCIAL_HOSTS:
            if (h == dom or h.endswith("." + dom)) and label not in out:
                # Evitar links a "compartir" o a contenido ajeno: pedimos un path (perfil) y no /share|/intent.
                path = urlparse(href).path or "/"
                if path in ("", "/") or "/share" in path or "/intent" in path or "sharer" in path:
                    break
                out.append(label)
                break
    return out


# ---------------------------------------------------------------------------
# Proveedores (con costo)
# ---------------------------------------------------------------------------


def dfs_backlinks_summary(domain: str) -> Tuple[Dict[str, Any], float]:
    if not domain or not dfs.configured():
        return {}, 0.0
    payload = [{"target": domain, "include_subdomains": True, "exclude_internal_backlinks": True, "backlinks_status_type": "live", "internal_list_limit": 1}]
    data = dfs._post_json("backlinks/summary/live", payload, timeout=float(os.getenv("DATAFORSEO_BACKLINKS_TIMEOUT", "30")))
    row = dfs._first_task_result(data) or {}
    cost = dfs._response_cost_usd(data)
    if not row:
        return {}, cost
    return (
        {
            "backlinks": _num(row.get("backlinks")),
            "referring_domains": _num(row.get("referring_domains")),
            "referring_main_domains": _num(row.get("referring_main_domains")),
            "dfs_rank": _num(row.get("rank")),
        },
        cost,
    )


def dfs_domain_overview(domain: str, country_iso: str) -> Tuple[Dict[str, Any], float]:
    if not domain or not dfs.configured():
        return {}, 0.0
    loc, lang = dfs.ads_location_language(country_iso)
    payload = [{"target": domain, "location_code": int(loc), "language_code": (lang or "en")[:8], "limit": 1}]
    data = dfs._post_json("dataforseo_labs/google/domain_rank_overview/live", payload, timeout=float(os.getenv("DATAFORSEO_LABS_TIMEOUT", "45")))
    row = dfs._first_task_result(data) or {}
    cost = dfs._response_cost_usd(data)
    items = row.get("items") if isinstance(row, dict) else None
    it = items[0] if isinstance(items, list) and items and isinstance(items[0], dict) else {}
    metrics = (it.get("metrics") or {}).get("organic") or {}
    return {"organic_keywords": _num(metrics.get("count")), "organic_traffic": _num(metrics.get("etv"))}, cost


def dfs_pagespeed(url: str) -> Tuple[Optional[float], float]:
    """Puntaje performance 0–100 de Lighthouse (móvil), vía DataForSEO OnPage."""
    if not url or not dfs.configured() or (os.getenv("GEO_DIGEST_LIGHTHOUSE", "1").strip() in ("0", "false", "no")):
        return None, 0.0
    u = url if url.startswith(("http://", "https://")) else "https://" + url
    payload = [{"url": u, "for_mobile": True, "categories": ["performance"]}]
    data = dfs._post_json("on_page/lighthouse/live/json", payload, timeout=float(os.getenv("DATAFORSEO_LIGHTHOUSE_TIMEOUT", "120")))
    row = dfs._first_task_result(data) or {}
    cost = dfs._response_cost_usd(data)
    perf = ((row.get("categories") or {}).get("performance") or {}) if isinstance(row, dict) else {}
    sc = _num(perf.get("score"))
    if sc is None:
        return None, cost
    return (round(sc * 100, 0) if sc <= 1.0 else round(sc, 0)), cost


# ---------------------------------------------------------------------------
# Perfil de un dominio
# ---------------------------------------------------------------------------


def profile_domain(
    domain: str,
    *,
    country_iso: str,
    known_dr: Optional[float] = None,
    tech: Optional[Dict[str, Any]] = None,
    sitemap_count: Optional[int] = None,
    home_html: Optional[str] = None,
    fetch_tech: Callable[[str], Dict[str, Any]] = technical_basics_for_url,
    fetch_sitemap: Callable[..., Dict[str, Any]] = fetch_sitemap_urls,
    with_pagespeed: bool = True,
) -> Dict[str, Any]:
    """
    Métricas comparables de un dominio. Lo que ya se conoce (tech de la marca, DR del scan) se pasa para no repetir llamadas.
    Devuelve {domain, url, metrics: {...}, technical_pass: [ids], social: [labels], cost: {dfseo_usd, ahrefs_units}, errors: [...]}.
    """
    dom = _host(domain) or domain
    url = f"https://{dom}"
    out: Dict[str, Any] = {"domain": dom, "url": url, "metrics": {}, "technical_pass": [], "technical_fail": [], "social": [], "cost": {"dfseo_usd": 0.0, "ahrefs_units": 0.0}, "errors": []}
    m = out["metrics"]

    with ThreadPoolExecutor(max_workers=5) as ex:
        futs: Dict[Any, str] = {}
        if tech is None:
            futs[ex.submit(fetch_tech, url)] = "tech"
        futs[ex.submit(dfs_backlinks_summary, dom)] = "backlinks"
        futs[ex.submit(dfs_domain_overview, dom, country_iso)] = "overview"
        if with_pagespeed:
            futs[ex.submit(dfs_pagespeed, url)] = "pagespeed"
        if known_dr is None and ahrefs_api_configured():
            futs[ex.submit(fetch_current_domain_rating, dom)] = "dr"
        results: Dict[str, Any] = {}
        for f in as_completed(futs):
            key = futs[f]
            try:
                results[key] = f.result()
            except Exception as e:  # pragma: no cover - red
                logger.warning("competitor profile %s/%s failed: %s", dom, key, e)
                out["errors"].append(key)

    if tech is None:
        tech = results.get("tech") or {}
    checks = tech.get("checks") or []
    out["technical_pass"] = [c["id"] for c in checks if c.get("status") == "pass"]
    out["technical_fail"] = [c["id"] for c in checks if c.get("status") == "fail"]
    m["technical_ok"] = float(len(out["technical_pass"])) if checks else None
    m["technical_total"] = float(len(checks)) if checks else None

    html = home_html if home_html is not None else (tech.get("home_html") or "")
    out["social"] = social_platforms_from_html(html, own_host=dom)
    m["social_platforms"] = float(len(out["social"])) if html else None

    if sitemap_count is None:
        try:
            sm = fetch_sitemap(url, robots_txt=tech.get("robots_txt") or "", max_urls=5000, max_child_sitemaps=25)
            sitemap_count = len(sm.get("urls") or []) if sm.get("sitemap_url") or sm.get("urls") else None
        except Exception as e:  # pragma: no cover - red
            logger.warning("competitor sitemap %s failed: %s", dom, e)
            sitemap_count = None
    m["pages"] = float(sitemap_count) if sitemap_count is not None else None

    bl, bl_cost = results.get("backlinks") or ({}, 0.0)
    out["cost"]["dfseo_usd"] += bl_cost
    m["backlinks"] = bl.get("backlinks")
    m["referring_domains"] = bl.get("referring_domains")
    m["dfs_rank"] = bl.get("dfs_rank")

    ov, ov_cost = results.get("overview") or ({}, 0.0)
    out["cost"]["dfseo_usd"] += ov_cost
    m["organic_keywords"] = ov.get("organic_keywords")
    m["organic_traffic"] = ov.get("organic_traffic")

    ps, ps_cost = results.get("pagespeed") or (None, 0.0)
    out["cost"]["dfseo_usd"] += ps_cost
    m["pagespeed"] = ps

    dr = known_dr
    if dr is None and "dr" in results:
        dr = _num(results.get("dr"))
        out["cost"]["ahrefs_units"] += AHREFS_UNITS_PER_DR_CALL
    m["domain_rating"] = _num(dr)
    m["dr_source"] = "ahrefs" if m["domain_rating"] is not None else None
    if m["domain_rating"] is None and m.get("dfs_rank") is not None:
        # DataForSEO rank es 0–1000: lo llevamos a 0–100 para comparar con DR (etiquetado como estimado).
        m["domain_rating"] = round(float(m["dfs_rank"]) / 10.0, 1)
        m["dr_source"] = "dataforseo"
    return out


# ---------------------------------------------------------------------------
# Comparación
# ---------------------------------------------------------------------------


def _fmt_int(v: Optional[float]) -> str:
    if v is None:
        return "—"
    n = int(round(v))
    return f"{n:,}".replace(",", ".")


def format_metric(metric: str, v: Optional[float], *, english: bool, total: Optional[float] = None) -> str:
    if v is None:
        return "—"
    if metric == "domain_rating":
        return f"{v:.0f}/100"
    if metric == "pagespeed":
        return f"{v:.0f}/100"
    if metric == "technical_ok":
        return f"{int(v)}/{int(total)}" if total else str(int(v))
    if metric == "ai_visibility":
        return f"{v:.0f}%"
    if metric == "ai_position":
        return f"#{v:.1f}"
    return _fmt_int(v)


def _beats(metric: str, comp: Optional[float], brand: Optional[float]) -> bool:
    """El competidor gana con un margen que vale la pena mencionar."""
    if comp is None or brand is None:
        return False
    diff = comp - brand
    ratio = (comp / brand) if brand > 0 else (float("inf") if comp > 0 else 1.0)
    if metric == "domain_rating":
        return diff >= 5
    if metric in ("referring_domains",):
        return diff >= 20 and ratio >= 1.3
    if metric == "backlinks":
        return diff >= 100 and ratio >= 1.5
    if metric in ("organic_keywords", "organic_traffic"):
        return ratio >= 1.5 and diff >= 50
    if metric == "pages":
        return ratio >= 1.5 and diff >= 20
    if metric == "technical_ok":
        return diff >= 1
    if metric == "social_platforms":
        return diff >= 1
    if metric == "pagespeed":
        return diff >= 10
    return diff > 0


def compare(brand_profile: Dict[str, Any], comp_profile: Dict[str, Any], *, english: bool, comp_name: str, brand_name: str) -> List[Dict[str, Any]]:
    """Razones por las que el competidor aparece arriba, ordenadas por impacto. Cada una con texto + consejo."""
    bm, cm = brand_profile.get("metrics") or {}, comp_profile.get("metrics") or {}
    reasons: List[Dict[str, Any]] = []
    for metric, _hb, weight in METRICS:
        cv, bv = _num(cm.get(metric)), _num(bm.get(metric))
        if metric == "technical_ok":
            # Comparación por checks concretos: los que el competidor pasa y la marca no.
            wins = [cid for cid in comp_profile.get("technical_pass") or [] if cid in set(brand_profile.get("technical_fail") or [])]
            if not wins:
                continue
            reasons.append(
                {
                    "metric": metric,
                    "weight": weight + min(len(wins), 4),
                    "competitor_value": format_metric(metric, cv, english=english, total=cm.get("technical_total")),
                    "brand_value": format_metric(metric, bv, english=english, total=bm.get("technical_total")),
                    "checks": wins[:5],
                }
            )
            continue
        if not _beats(metric, cv, bv):
            continue
        r: Dict[str, Any] = {
            "metric": metric,
            "weight": weight,
            "competitor_value": format_metric(metric, cv, english=english),
            "brand_value": format_metric(metric, bv, english=english),
        }
        if metric == "domain_rating" and (cm.get("dr_source") == "dataforseo" or bm.get("dr_source") == "dataforseo"):
            r["estimated"] = True
        if metric == "social_platforms":
            r["platforms"] = [p for p in (comp_profile.get("social") or []) if p not in set(brand_profile.get("social") or [])][:5]
        reasons.append(r)
    reasons.sort(key=lambda r: -int(r["weight"]))
    for r in reasons:
        r["text"], r["tip"] = reason_copy(r, english=english, comp_name=comp_name, brand_name=brand_name)
    return reasons


def reason_copy(r: Dict[str, Any], *, english: bool, comp_name: str, brand_name: str) -> Tuple[str, str]:
    m, cv, bv = r["metric"], r.get("competitor_value"), r.get("brand_value")
    est = " (est.)" if r.get("estimated") else ""
    if english:
        texts = {
            "domain_rating": (f"Domain authority{est}: {comp_name} has DR {cv} vs your {bv}.", "Authority comes from links: earn mentions from media, directories and partners in your niche."),
            "referring_domains": (f"{cv} domains link to {comp_name}; {bv} link to {brand_name}.", "Aim for 5–10 new quality referring domains a month: guest posts, directories, partners, PR."),
            "backlinks": (f"{comp_name} has {cv} backlinks vs your {bv}.", "Fewer but better links beat volume: focus on relevant sites with real traffic."),
            "organic_traffic": (f"Google sends {comp_name} ~{cv} visits/month vs ~{bv} to you.", "Google traffic feeds AI answers: publish the content gaps from your content digest first."),
            "organic_keywords": (f"{comp_name} ranks for {cv} keywords in Google; you rank for {bv}.", "Each page that ranks is one more chance to be cited: cover your setup keywords with a dedicated page."),
            "pages": (f"{comp_name} has {cv} pages in its sitemap vs your {bv}.", "More useful pages = more entry points for AI. Publish 2–4 in-depth articles a month."),
            "technical_ok": (f"{comp_name} passes {len(r.get('checks') or [])} technical check(s) you fail ({cv} vs {bv}).", "Fix the pending items in your technical digest: without access, nothing else counts."),
            "social_platforms": (f"{comp_name} links to {cv} social profiles from its home; you link to {bv}." + (" Missing: " + ", ".join(r.get("platforms") or []) + "." if r.get("platforms") else ""), "AI checks whether people talk about you: keep active profiles and link them from your site."),
            "pagespeed": (f"PageSpeed (mobile): {comp_name} scores {cv} vs your {bv}.", "Compress images, defer scripts and use caching: fast sites get crawled and cited more."),
        }
    else:
        texts = {
            "domain_rating": (f"Autoridad de dominio{est}: {comp_name} tiene DR {cv} y tú {bv}.", "La autoridad viene de los enlaces: consigue menciones de medios, directorios y partners de tu rubro."),
            "referring_domains": (f"A {comp_name} lo enlazan {cv} dominios; a {brand_name}, {bv}.", "Apunta a 5–10 dominios nuevos de calidad por mes: artículos invitados, directorios, partners, prensa."),
            "backlinks": (f"{comp_name} tiene {cv} backlinks y tú {bv}.", "Pocos enlaces buenos valen más que muchos: prioriza sitios relevantes con tráfico real."),
            "organic_traffic": (f"Google le manda a {comp_name} ~{cv} visitas/mes; a ti ~{bv}.", "El tráfico de Google alimenta las respuestas de la IA: publica primero los content gaps de tu digest de contenido."),
            "organic_keywords": (f"{comp_name} rankea para {cv} keywords en Google; tú para {bv}.", "Cada página que rankea es una chance más de ser citado: cubre tus keywords del setup con una página propia."),
            "pages": (f"{comp_name} tiene {cv} páginas en su sitemap; tú {bv}.", "Más páginas útiles = más puertas de entrada para la IA. Publica 2–4 artículos profundos por mes."),
            "technical_ok": (f"{comp_name} pasa {len(r.get('checks') or [])} check(s) técnico(s) que tú no ({cv} vs {bv}).", "Resuelve los pendientes de tu digest técnico: sin acceso, el resto no cuenta."),
            "social_platforms": (f"{comp_name} enlaza {cv} perfiles sociales desde su home; tú {bv}." + (" Te faltan: " + ", ".join(r.get("platforms") or []) + "." if r.get("platforms") else ""), "La IA mira si la gente habla de ti: mantén perfiles activos y enlázalos desde tu sitio."),
            "pagespeed": (f"PageSpeed (móvil): {comp_name} saca {cv} y tú {bv}.", "Comprime imágenes, difiere scripts y usa caché: los sitios rápidos se rastrean y citan más."),
        }
    return texts.get(m, ("", ""))


# ---------------------------------------------------------------------------
# Orquestación
# ---------------------------------------------------------------------------


def _same_competitor(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    ad, bd_ = _host(str(a.get("domain") or "")), _host(str(b.get("domain") or ""))
    if ad and bd_ and ad == bd_:
        return True
    an, bn = str(a.get("name") or "").strip().lower(), str(b.get("name") or "").strip().lower()
    return bool(an and bn and an == bn)


def prompt_wins_for_competitor(
    competitor: Dict[str, Any],
    *,
    competitors_by_prompt: Optional[Dict[str, Any]] = None,
    brand_visibility_by_prompt: Optional[Dict[str, Any]] = None,
    prompt_labels: Optional[Dict[str, str]] = None,
    limit: int = MAX_PROMPT_WINS,
) -> List[Dict[str, Any]]:
    """Prompts donde este competidor aparece más que la marca, aunque en el total vaya detrás."""
    brand_vis = brand_visibility_by_prompt or {}
    labels = prompt_labels or {}
    wins: List[Dict[str, Any]] = []
    for pid, rows in (competitors_by_prompt or {}).items():
        if not isinstance(rows, list):
            continue
        match = next((r for r in rows if isinstance(r, dict) and not r.get("is_own_brand") and _same_competitor(competitor, r)), None)
        if not match:
            continue
        cv = _num(match.get("visibility_pct")) or 0.0
        bv = _num(brand_vis.get(str(pid))) or 0.0
        if cv <= bv:
            continue
        label = str(labels.get(str(pid)) or "").strip()
        wins.append(
            {
                "prompt_id": str(pid),
                "prompt": label[:140],
                "competitor_visibility_pct": cv,
                "brand_visibility_pct": bv,
            }
        )
    wins.sort(key=lambda w: (-(w["competitor_visibility_pct"] - w["brand_visibility_pct"]), -w["competitor_visibility_pct"]))
    return wins[: max(0, int(limit))]


def prompt_win_reason(win: Dict[str, Any], *, english: bool, comp_name: str, brand_name: str) -> Dict[str, Any]:
    excerpt = str(win.get("prompt") or "").strip()
    cv = win.get("competitor_visibility_pct")
    bv = win.get("brand_visibility_pct")
    cv_s = f"{float(cv):.0f}" if cv is not None else "—"
    bv_s = f"{float(bv):.0f}" if bv is not None else "—"
    quoted = f"“{excerpt}”" if excerpt else ("this prompt" if english else "este prompt")
    if english:
        text = f"On {quoted}, AI names {comp_name} in {cv_s}% of answers vs {bv_s}% for {brand_name}."
        tip = "Publish a page that answers that prompt with facts, an FAQ and your brand name in the H1."
    else:
        text = f"En {quoted}, la IA nombra a {comp_name} en el {cv_s}% de las respuestas; a {brand_name}, en el {bv_s}%."
        tip = "Publica una página que responda ese prompt con datos, FAQ y tu marca en el H1."
    return {
        "metric": "ai_prompts",
        "weight": 110,
        "prompt": excerpt,
        "competitor_value": f"{cv_s}%",
        "brand_value": f"{bv_s}%",
        "text": text,
        "tip": tip,
    }


def pick_competitors(
    competitors: Sequence[Dict[str, Any]],
    *,
    brand_visibility: Optional[float],
    brand_domain: str,
    limit: int = MAX_COMPETITORS,
    competitors_by_prompt: Optional[Dict[str, Any]] = None,
    brand_visibility_by_prompt: Optional[Dict[str, Any]] = None,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """
    Si hay rivales con más visibilidad IA que la marca (y dominio), esos primero.
    Si la marca va 1ª en el total, igual elige hasta `limit` rivales: primero los que ganan
    en prompts sueltos, luego los más visibles. Devuelve (elegidos, nombres_sin_dominio).
    """
    bv = _num(brand_visibility) or 0.0
    bd = _host(brand_domain)
    above: List[Dict[str, Any]] = []
    eligible: List[Dict[str, Any]] = []
    skipped: List[str] = []
    for c in competitors or []:
        if not isinstance(c, dict) or c.get("is_own_brand"):
            continue
        vis = _num(c.get("visibility_pct"))
        if vis is None:
            continue
        dom = _host(str(c.get("domain") or ""))
        if not dom or dom == bd:
            if not dom:
                skipped.append(str(c.get("name") or ""))
            continue
        row = {**c, "domain": dom, "visibility_pct": vis}
        eligible.append(row)
        if vis > bv:
            above.append(row)
    skipped = [s for s in skipped if s]
    above.sort(key=lambda c: (-float(c["visibility_pct"]), _num(c.get("avg_position")) or 99.0))
    if above:
        return above[:limit], skipped

    def _win_n(row: Dict[str, Any]) -> int:
        return len(
            prompt_wins_for_competitor(
                row,
                competitors_by_prompt=competitors_by_prompt,
                brand_visibility_by_prompt=brand_visibility_by_prompt,
                limit=50,
            )
        )

    eligible.sort(
        key=lambda c: (-_win_n(c), -float(c["visibility_pct"]), _num(c.get("avg_position")) or 99.0)
    )
    return eligible[:limit], skipped


def build_competitor_comparison(
    *,
    brand_name: str,
    brand_domain: str,
    brand_url: str,
    brand_visibility: Optional[float],
    brand_avg_position: Optional[float],
    brand_dr: Optional[float],
    brand_tech: Dict[str, Any],
    brand_sitemap_count: Optional[int],
    competitors: Sequence[Dict[str, Any]],
    country_iso: str,
    english: bool,
    progress: Optional[Callable[[str, Dict[str, Any]], None]] = None,
    profile: Callable[..., Dict[str, Any]] = profile_domain,
    competitors_by_prompt: Optional[Dict[str, Any]] = None,
    brand_visibility_by_prompt: Optional[Dict[str, Any]] = None,
    prompt_labels: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """
    {items: [...], brand: {...}, meta: {...}, cost: {dfseo_usd, ahrefs_units}, warnings: [...]}.
    Cada item: {name, domain, url, visibility_pct, avg_position, metrics, social, technical_pass, reasons, reasons_count}.
    """
    cost = {"dfseo_usd": 0.0, "ahrefs_units": 0.0}
    warnings: List[str] = []
    chosen, skipped = pick_competitors(
        competitors,
        brand_visibility=brand_visibility,
        brand_domain=brand_domain,
        competitors_by_prompt=competitors_by_prompt,
        brand_visibility_by_prompt=brand_visibility_by_prompt,
    )
    meta: Dict[str, Any] = {
        "candidates_above": len([c for c in competitors or [] if isinstance(c, dict) and not c.get("is_own_brand") and (_num(c.get("visibility_pct")) or 0) > (_num(brand_visibility) or 0)]),
        "skipped_no_domain": skipped[:5],
        "brand_visibility_pct": brand_visibility,
    }
    if skipped:
        warnings.append(
            ("Competitors without a known domain were skipped: " if english else "Se saltaron competidores sin dominio conocido: ") + ", ".join(skipped[:5])
        )
    if not chosen:
        return {"items": [], "brand": {}, "meta": meta, "cost": cost, "warnings": warnings}

    def _p(step: str, **info: Any) -> None:
        if progress:
            try:
                progress(step, info)
            except Exception:
                pass

    _p("brand")
    brand_profile = profile(
        brand_domain or brand_url,
        country_iso=country_iso,
        known_dr=brand_dr,
        tech=brand_tech,
        sitemap_count=brand_sitemap_count,
    )
    brand_profile["name"] = brand_name
    brand_profile["visibility_pct"] = brand_visibility
    brand_profile["avg_position"] = brand_avg_position
    cost["dfseo_usd"] += float(brand_profile["cost"].get("dfseo_usd") or 0)
    cost["ahrefs_units"] += float(brand_profile["cost"].get("ahrefs_units") or 0)

    items: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=MAX_COMPETITORS) as ex:
        futs = {ex.submit(profile, c["domain"], country_iso=country_iso, known_dr=_num(c.get("domain_rating"))): c for c in chosen}
        for f in as_completed(futs):
            c = futs[f]
            try:
                prof = f.result()
            except Exception as e:  # pragma: no cover - red
                logger.warning("competitor %s profile failed: %s", c.get("domain"), e)
                warnings.append(f"{c.get('name')}: {e}")
                continue
            cost["dfseo_usd"] += float(prof["cost"].get("dfseo_usd") or 0)
            cost["ahrefs_units"] += float(prof["cost"].get("ahrefs_units") or 0)
            name = str(c.get("name") or c["domain"])
            site_reasons = compare(brand_profile, prof, english=english, comp_name=name, brand_name=brand_name)
            wins = prompt_wins_for_competitor(
                c,
                competitors_by_prompt=competitors_by_prompt,
                brand_visibility_by_prompt=brand_visibility_by_prompt,
                prompt_labels=prompt_labels,
            )
            prompt_reasons = [prompt_win_reason(w, english=english, comp_name=name, brand_name=brand_name) for w in wins]
            reasons = (prompt_reasons + site_reasons)[:MAX_REASONS]
            ranks_above = (_num(c.get("visibility_pct")) or 0) > (_num(brand_visibility) or 0)
            items.append(
                {
                    "name": name,
                    "domain": prof["domain"],
                    "url": prof["url"],
                    "visibility_pct": c.get("visibility_pct"),
                    "avg_position": c.get("avg_position"),
                    "metrics": prof["metrics"],
                    "social": prof["social"],
                    "technical_pass": prof["technical_pass"],
                    "reasons": reasons,
                    "reasons_count": len(prompt_reasons) + len(site_reasons),
                    "prompt_wins": wins,
                    "ranks_above": ranks_above,
                    "errors": prof.get("errors") or [],
                }
            )
            _p("competitor", domain=prof["domain"])
    # Más visibles primero (mismo orden que el scan).
    items.sort(key=lambda i: (-(_num(i.get("visibility_pct")) or 0), _num(i.get("avg_position")) or 99.0))
    meta["brand_leads"] = bool(items) and not any(i.get("ranks_above") for i in items)
    meta["pagespeed_enabled"] = os.getenv("GEO_DIGEST_LIGHTHOUSE", "1").strip() not in ("0", "false", "no")
    meta["dfs_price_ref"] = pricing_config().get("dataforseo_other_usd_per_request")
    return {
        "items": items,
        "brand": {k: brand_profile.get(k) for k in ("name", "domain", "url", "visibility_pct", "avg_position", "metrics", "social", "technical_pass", "technical_fail")},
        "meta": meta,
        "cost": cost,
        "warnings": warnings,
    }
