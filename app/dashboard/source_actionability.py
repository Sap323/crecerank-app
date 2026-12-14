"""
Clasificación OpenAI de fuentes citadas en respuestas LLM: si la marca puede actuar (prensa, listados, etc.)
y fusión en geo_recommendations_cache del scan con relevancia 100.
"""
from __future__ import annotations

import json
import logging
import os
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from app.dashboard.ahrefs_client import domain_from_brand_url
from app.dashboard.analytics import openai_chat_sampling_kwargs
from app.dashboard.citation_analysis import citation_stable_key
from app.dashboard.geo_recommendations import geo_source_url_dedup_key
from app.dashboard.models import RawResponse, ScanResult
from app.dashboard.scan_api_costs import record_openai_chat_response
from app.setup.models import Brand

logger = logging.getLogger(__name__)

# Máximo de ítems GEO “desde fuentes citadas” (inclusión / ficha / prensa / foro) por análisis
try:
    _GEO_MAX_ACTIONABLE_SOURCE_CHECKS = max(1, min(50, int(os.getenv("GEO_MAX_ACTIONABLE_SOURCE_CHECKS", "10") or "10")))
except (TypeError, ValueError):
    _GEO_MAX_ACTIONABLE_SOURCE_CHECKS = 10

# Prioridad GEO (relevancia 100): donde conviene outreach / visibilidad
_HIGH_PRIORITY = frozenset({"news_press", "blog_listicle", "directory_marketplace", "social_community"})

# No mostrar en “top 3 acción” ni priorizar
_EXCLUDED_TOP_ACTION = frozenset(
    {
        "competitor_site",
        "brand_own",
        "educational_wiki",
        "generic_unknown",
        "geo_mismatch",
        "error",
    }
)

# Orden para rankear fuentes accionables (menor = mejor)
_CATEGORY_SORT = {
    "news_press": 0,
    "blog_listicle": 1,
    "directory_marketplace": 2,
    "social_community": 3,
}


def _sort_geo_checks(checks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    def sk(item: Dict[str, Any]):
        rel = -int(item.get("relevance") or 0)
        pr = {"fail": 0, "warn": 1, "unknown": 2, "pass": 3}.get(item.get("status"), 4)
        return (rel, pr)

    return sorted(checks, key=sk)


def _collect_sources_for_scan(db: Session, scan_id: str) -> List[Dict[str, Any]]:
    rows = (
        db.query(RawResponse)
        .join(ScanResult, RawResponse.scan_result_id == ScanResult.id)
        .filter(ScanResult.scan_id == scan_id)
        .all()
    )
    seen: set = set()
    out: List[Dict[str, Any]] = []
    for r in rows:
        src = r.sources
        if not isinstance(src, list):
            continue
        for s in src:
            if not isinstance(s, dict):
                continue
            url = (s.get("url") or "").strip()
            label = (s.get("label") or "").strip()
            desc = (s.get("description") or "").strip()
            k = citation_stable_key(url or None, label or None)
            if not k or k in seen:
                continue
            seen.add(k)
            out.append(
                {
                    "stable_key": k,
                    "url": url[:800],
                    "label": label[:400],
                    "description": desc[:500],
                }
            )
    return out


def _citation_counts_by_stable_key(db: Session, scan_id: str) -> Dict[str, int]:
    """Veces que cada fuente (url|label) aparece en las respuestas del scan (para rankear importancia)."""
    rows = (
        db.query(RawResponse)
        .join(ScanResult, RawResponse.scan_result_id == ScanResult.id)
        .filter(ScanResult.scan_id == scan_id)
        .all()
    )
    counts: Dict[str, int] = defaultdict(int)
    for r in rows:
        src = r.sources
        if not isinstance(src, list):
            continue
        for s in src:
            if not isinstance(s, dict):
                continue
            url = (s.get("url") or "").strip()
            label = (s.get("label") or "").strip()
            k = citation_stable_key(url or None, label or None)
            if k and k != "|":
                counts[k] += 1
    return dict(counts)


def _host_from_url(url: str) -> str:
    u = (url or "").strip()
    if not u:
        return ""
    try:
        if "://" not in u:
            u = "https://" + u
        h = urlparse(u).hostname or ""
        return h.lower().lstrip("www.").split(":")[0]
    except Exception:
        return ""


def is_url_on_competitor_domain(url: str, competitor_domains: List[str]) -> bool:
    """True si el host de la URL coincide con un dominio de competidor conocido."""
    h = _host_from_url(url)
    if not h or not competitor_domains:
        return False
    for raw in competitor_domains:
        d = (raw or "").strip().lower().lstrip("www.").split("/")[0]
        if not d:
            continue
        if h == d or h.endswith("." + d):
            return True
    return False


def competitor_domains_from_scan_summary(summary: Any) -> List[str]:
    out: List[str] = []
    if not isinstance(summary, dict):
        return out
    rows = summary.get("competitors")
    if not isinstance(rows, list):
        return out
    for row in rows:
        if not isinstance(row, dict):
            continue
        d = (row.get("domain") or "").strip().lower().replace("www.", "").split("/")[0]
        if d and d not in out:
            out.append(d)
    return out


def _batch_classify_sources(
    brand_domain: str,
    batch: List[Tuple[str, str, str, str]],
    *,
    market_country_iso: str = "",
    market_country_name: str = "",
    competitor_domains: Optional[List[str]] = None,
) -> Dict[str, Dict[str, Any]]:
    """
    batch: (key, url, label, description)
    Returns key -> {actionable, category, reason}
    """
    from app.setup.ai_logic import _client

    lines = []
    for i, (key, url, label, desc) in enumerate(batch, start=1):
        lines.append(f'[{i}] key="{key}"\nURL: {url}\nTítulo: {label}\nDescripción: {desc}\n')
    body = "\n".join(lines)

    comp_block = ""
    cds = [d for d in (competitor_domains or []) if d][:14]
    if cds:
        comp_block = (
            "\n**Dominios de competidores** detectados en este mismo análisis. Si la URL pertenece a uno de estos hosts "
            "(incluido blog o “listado” en su sitio), **siempre** actionable false y category **competitor_site**:\n"
            + "\n".join(f"- {d}" for d in cds)
        )

    geo_block = ""
    mc_iso = (market_country_iso or "").strip().upper()[:8]
    mc_name = (market_country_name or "").strip()
    if mc_name and mc_iso:
        geo_block = f"""
**Mercado del análisis:** {mc_name} (ISO {mc_iso}).
- Priorizá fuentes útiles para ese mercado (listados/prensa que apliquen a ese país, la región que corresponda, o medios globales sin sesgo local incorrecto).
- Si el título, la descripción o la URL dejan claro un listado **limitado a OTRO país** (ej. «mejores agencias en España», «UK agencies», «en Francia») y el mercado objetivo **no** es ese país, respondé actionable **false** y category **geo_mismatch**.
- Un artículo en español **sin** mencionar un país concreto puede ser relevante para LatAm; uno que dice explícitamente **otro** país que no coincide con el mercado → **geo_mismatch**.
"""

    prompt = f"""Sos consultor de GEO / PR digital. El dominio de la marca del usuario es: "{brand_domain}".
{geo_block}
{comp_block}

Para cada fuente [1], [2], ... decidí si la marca del usuario podría **actuar con sentido** para intentar aparecer o ser mencionada ahí (prensa, listado, foro, directorio). No recomiendes sitios donde no tenga sentido intentarlo.

**NUNCA actionable true si:**
- Es la web oficial, producto o documentación de un **competidor** (otra marca/herramienta del mismo rubro), **incluido** cualquier página de su propio dominio aunque parezca listado o blog.
- Es claramente el sitio **de otra empresa** donde solo ellos controlan el mensaje y no cabe outreach de terceros (landing de producto rival, help center del competidor, etc.).
- Es la **propia marca** del usuario (brand_own).
- La geografía del contenido **no coincide** con el mercado del análisis (**geo_mismatch**).

**Sí actionable true (con la categoría adecuada) si encaja en:**
- **news_press**: diario, revista online, nota de prensa, medio que acepta notas o comentarios de empresa.
- **blog_listicle**: blog o medio **independiente**, "top 10", comparativas, listados donde suelen incluirse varias marcas (no el blog corporativo de un competidor).
- **directory_marketplace**: G2, Capterra, directorios, páginas de "alternativas a X", agregadores de reseñas.
- **social_community**: Reddit, foro, Hacker News, comunidad donde usuarios recomiendan herramientas (participación honesta, no spam).

**actionable false** con **educational_wiki** (Wikipedia genérica salvo excepción clara), **geo_mismatch** (país/local equivocado), o **generic_unknown** si no estás seguro.

Respondé SOLO JSON válido sin markdown:
{{"1": {{"actionable": true, "category": "blog_listicle", "reason": "breve"}}, "2": {{"actionable": false, "category": "competitor_site", "reason": "..."}}, ...}}

Fuentes:

{body}"""

    out: Dict[str, Dict[str, Any]] = {}
    try:
        response = _client().chat.completions.create(
            model="gpt-6-luna",
            messages=[{"role": "user", "content": prompt}],
            **openai_chat_sampling_kwargs(0.2, model="gpt-6-luna"),
        )
        record_openai_chat_response(response)
        raw = (response.choices[0].message.content or "").strip()
        if raw.startswith("```"):
            lr = raw.split("\n")
            if lr[0].startswith("```"):
                lr = lr[1:]
            if lr and lr[-1].strip() == "```":
                lr = lr[:-1]
            raw = "\n".join(lr)
        data = json.loads(raw)
        if not isinstance(data, dict):
            data = {}
        for j, (key, _, _, _) in enumerate(batch):
            cell = data.get(str(j + 1), data.get(j + 1))
            if isinstance(cell, dict):
                cat = (cell.get("category") or "generic_unknown").strip()
                act = cell.get("actionable") in (True, "true", "yes", "sí", "si")
                out[key] = {
                    "actionable": act,
                    "category": cat,
                    "reason": (cell.get("reason") or "")[:400],
                }
            else:
                out[key] = {"actionable": False, "category": "generic_unknown", "reason": ""}
    except Exception as e:
        logger.warning("OpenAI source actionability failed: %s", e)
        for key, _, _, _ in batch:
            out[key] = {"actionable": False, "category": "error", "reason": str(e)[:200]}
    return out


def select_top_actionable_sources_for_prompt(
    brand_url: str,
    brand_variations: List[str],
    candidates: List[Dict[str, Any]],
    limit: int = 3,
    *,
    market_country_iso: str = "",
    market_country_name: str = "",
    competitor_domains: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """
    candidates: dicts con stable_key, url, label, description, _count (frecuencia en respuestas sin mención).
    Devuelve hasta `limit` fuentes donde la marca podría actuar (excluye competidores, propia marca, etc.).
    """
    if not candidates or limit <= 0:
        return []
    if not (os.getenv("OPENAI_API_KEY") or "").strip():
        logger.info("OPENAI_API_KEY ausente: sin ranking de fuentes accionables")
        return []

    domain = (domain_from_brand_url(brand_url or "") or "").lower().replace("www.", "")
    variations_lower = {v.strip().lower() for v in (brand_variations or []) if v and len(v) > 1}
    comp_hosts = [d.strip().lower().lstrip("www.").split("/")[0] for d in (competitor_domains or []) if d]

    filtered: List[Dict[str, Any]] = []
    for c in candidates:
        url = (c.get("url") or "").strip()
        label = (c.get("label") or "").strip()
        blob = f"{url} {label} {(c.get('description') or '')}".lower().replace("www.", "")
        if domain and domain in blob:
            continue
        if any(len(v) > 3 and v in blob for v in variations_lower):
            continue
        if comp_hosts and is_url_on_competitor_domain(url, comp_hosts):
            continue
        filtered.append(c)

    if not filtered:
        return []

    classified_all: Dict[str, Dict[str, Any]] = {}
    batch_size = 12
    for start in range(0, len(filtered), batch_size):
        chunk = filtered[start : start + batch_size]
        tup = [
            (
                it["stable_key"],
                (it.get("url") or "")[:800],
                (it.get("label") or "")[:400],
                (it.get("description") or "")[:500],
            )
            for it in chunk
        ]
        classified_all.update(
            _batch_classify_sources(
                domain or "unknown",
                tup,
                market_country_iso=market_country_iso,
                market_country_name=market_country_name,
                competitor_domains=comp_hosts or None,
            )
        )

    scored: List[Tuple[int, int, str, Dict[str, Any], Dict[str, Any]]] = []
    for it in filtered:
        sk = it.get("stable_key") or ""
        cl = classified_all.get(sk, {})
        if not cl.get("actionable"):
            continue
        cat = (cl.get("category") or "generic_unknown").strip()
        if cat in _EXCLUDED_TOP_ACTION or cat == "competitor_site":
            continue
        if comp_hosts and is_url_on_competitor_domain(it.get("url") or "", comp_hosts):
            continue
        pri = _CATEGORY_SORT.get(cat, 40)
        cnt = int(it.get("_count") or 0)
        scored.append((pri, -cnt, sk, it, cl))

    scored.sort(key=lambda x: (x[0], x[1], x[2]))
    out: List[Dict[str, Any]] = []
    seen: set = set()
    for _, _, sk, it, cl in scored:
        if not sk or sk in seen:
            continue
        seen.add(sk)
        cat = (cl.get("category") or "").strip()
        out.append(
            {
                "url": it.get("url"),
                "label": it.get("label"),
                "description": it.get("description"),
                "actionability_reason": (cl.get("reason") or "")[:400],
                "actionability_category": cat,
            }
        )
        if len(out) >= limit:
            break
    return out


def _geo_check_from_source(item: Dict[str, Any], classified: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not classified.get("actionable"):
        return None
    cat = (classified.get("category") or "").strip()
    if cat in ("competitor_site", "brand_own"):
        return None
    if cat not in _HIGH_PRIORITY:
        return None
    url = item.get("url") or ""
    label = item.get("label") or "Fuente"
    reason = classified.get("reason") or "Oportunidad de outreach / visibilidad."
    safe_id = re.sub(r"[^a-zA-Z0-9_]", "_", item.get("stable_key", "src"))[:48]
    title = (
        "Listado o blog · posible inclusión"
        if cat == "blog_listicle"
        else (
            "Prensa / noticia · posible acción"
            if cat == "news_press"
            else (
                "Foro / comunidad · participación"
                if cat == "social_community"
                else "Directorio / reseñas · posible ficha o reclamo"
            )
        )
    )
    return {
        "id": f"src_geo_{safe_id}",
        "title": title,
        "relevance": 100,
        "status": "warn",
        "summary": reason[:500],
        "detail": f"{label}\n{url}"[:1500],
        "primary_url": (url or "").strip() or None,
        "sources": ["openai", "citations", cat],
        "category": "off_page",
    }


def merge_actionable_source_checks_into_scan_geo(
    db: Session,
    scan: Any,
    brand: Brand,
    brand_variations: List[str],
) -> None:
    """Añade hasta N checks GEO (relevancia 100) por fuentes accionables: prensa, listados, directorios, foros.

    N = GEO_MAX_ACTIONABLE_SOURCE_CHECKS (default 10). Se prioriza categoría y luego frecuencia de citación en el scan.
    """
    geo = scan.geo_recommendations_cache
    if not isinstance(geo, dict):
        return
    items = _collect_sources_for_scan(db, scan.id)
    if not items:
        return

    domain = domain_from_brand_url(brand.url or "")
    variations_lower = {v.strip().lower() for v in (brand_variations or []) if v and len(v) > 1}

    # Filtrar fuentes que claramente son la propia marca (heurística)
    filtered: List[Dict[str, Any]] = []
    for it in items:
        blob = f"{it.get('url', '')} {it.get('label', '')}".lower()
        if domain and domain in blob.replace("www.", ""):
            continue
        if any(v in blob for v in variations_lower if len(v) > 3):
            continue
        filtered.append(it)

    sm = scan.summary if isinstance(scan.summary, dict) else {}
    comp_rows = [dict(x) for x in (sm.get("competitors") or []) if isinstance(x, dict)]
    if comp_rows:
        from app.dashboard.analytics import _enrich_competitor_domains

        _enrich_competitor_domains(db, scan.id, comp_rows, brand.url or "")
    comp_hosts: List[str] = []
    for r in comp_rows:
        d = (r.get("domain") or "").strip().lower().replace("www.", "").split("/")[0]
        if d and d not in comp_hosts:
            comp_hosts.append(d)
    if comp_hosts:
        filtered = [it for it in filtered if not is_url_on_competitor_domain(it.get("url") or "", comp_hosts)]

    if not filtered:
        return

    checks = [c for c in (geo.get("checks") or []) if not (isinstance(c, dict) and str(c.get("id", "")).startswith("src_geo_"))]

    from app.setup.ai_logic import get_country_name

    iso = (brand.country_iso or "").strip()
    cname = get_country_name(iso) if iso else ""

    citation_counts = _citation_counts_by_stable_key(db, scan.id)
    # (check, category, veces citada en el scan, stable_key) — luego top N por categoría + frecuencia
    src_geo_buffer: List[Tuple[Dict[str, Any], str, int, str]] = []

    batch_size = 12
    for start in range(0, len(filtered), batch_size):
        chunk = filtered[start : start + batch_size]
        tup = [(it["stable_key"], it["url"], it["label"], it["description"]) for it in chunk]
        classified_map = _batch_classify_sources(
            domain or "unknown",
            tup,
            market_country_iso=iso,
            market_country_name=cname,
            competitor_domains=comp_hosts or None,
        )
        for it in chunk:
            cl = classified_map.get(it["stable_key"], {})
            new_chk = _geo_check_from_source(it, cl)
            if new_chk:
                cat = (cl.get("category") or "").strip()
                cnt = int(citation_counts.get(it["stable_key"], 0))
                sk = (it.get("stable_key") or "").strip()
                src_geo_buffer.append((new_chk, cat, cnt, sk))

    src_geo_buffer.sort(key=lambda t: (_CATEGORY_SORT.get(t[1], 99), -t[2], t[3]))
    seen_url: set = set()
    src_geo_deduped: List[Tuple[Dict[str, Any], str, int, str]] = []
    for t in src_geo_buffer:
        chk = t[0]
        pu = ((chk.get("primary_url") or "").strip())
        k = geo_source_url_dedup_key(pu) if pu else ""
        if not k:
            k = f"__id__{chk.get('id', '')}"
        if k in seen_url:
            continue
        seen_url.add(k)
        src_geo_deduped.append(t)
    checks.extend([t[0] for t in src_geo_deduped[:_GEO_MAX_ACTIONABLE_SOURCE_CHECKS]])

    geo = dict(geo)
    geo["checks"] = _sort_geo_checks(checks)
    scan.geo_recommendations_cache = geo

