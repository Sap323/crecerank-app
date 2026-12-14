"""
Adaptación del playbook GEO por marca: prioridad, plataformas UGC y madurez.

Usa geo_cache (checks, auditoría, crawlers IA), panel de fuentes citadas (tipo UGC),
visibilidad en prompts y DR.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from app.dashboard.geo_audit_summary import build_audit_summary_from_checks
from app.dashboard.source_insights import heuristic_url_category

_STATUS_ORDER = {"fail": 0, "warn": 1, "pass": 2, "unknown": 3}

# Canales de contenido del playbook mapeados a plataformas UGC.
CONTENT_UGC_CHANNELS: Tuple[str, ...] = ("reddit", "youtube", "linkedin")

_UGC_PLATFORM_HOSTS: Dict[str, Tuple[str, ...]] = {
    "reddit": ("reddit.com",),
    "linkedin": ("linkedin.com",),
    "youtube": ("youtube.com", "youtu.be"),
}

# Checks técnicos urgentes (bloqueos de indexación / medición).
_URGENT_TECHNICAL_IDS: Dict[str, int] = {
    "ai_crawlers_access": 520,
    "gsc": 500,
    "robots_txt": 420,
    "h1_tag": 410,
    "llms_txt": 400,
    "ga4": 350,
    "sitemap_xml": 320,
    "bing_webmaster": 280,
    "site_speed": 200,
    "schema_markup": 150,
    "faq_schema": 120,
}

_HIGH_DR_THRESHOLD = 45.0
_BEGINNER_VISIBILITY_THRESHOLD = 5.0
_LOW_VISIBILITY_THRESHOLD = 15.0
_MID_VISIBILITY_THRESHOLD = 40.0

_PILLAR_LABELS: Dict[str, str] = {
    "ai_citability": "Citabilidad en IA",
    "brand_authority": "Autoridad de marca",
    "content_eeat": "Contenido y E-E-A-T",
    "technical_foundations": "Base técnica",
    "structured_data": "Datos estructurados",
    "platform_optimization": "Presencia en plataformas",
}

_CHECK_LABELS: Dict[str, str] = {
    "gsc": "Google Search Console",
    "robots_txt": "robots.txt",
    "ai_crawlers_access": "bots de IA en robots.txt",
    "h1_tag": "H1 de la home",
    "llms_txt": "llms.txt",
    "ga4": "Google Analytics 4",
    "sitemap_xml": "sitemap XML",
    "bing_webmaster": "Buscador de Microsoft",
    "site_speed": "velocidad del sitio",
    "schema_markup": "schema markup",
    "faq_schema": "FAQ estructurada",
    "youtube_channel": "canal de YouTube",
    "youtube_fresh": "contenido reciente en YouTube",
    "linkedin_brand_serp": "presencia en LinkedIn (Google)",
}

_SOURCE_CATEGORY_LABELS: Dict[str, str] = {
    "ugc": "UGC",
    "corporate": "corporativas",
    "reference": "referencia",
    "own_brand": "propias",
    "other": "otras",
}


@dataclass
class BrandPlaybookContext:
    visibility_pct: Optional[float] = None
    domain_rating: Optional[float] = None
    audit_overall: float = 0.0
    pillar_scores: Dict[str, int] = field(default_factory=dict)
    platform_relevance: Dict[str, int] = field(default_factory=dict)
    platform_weights: Dict[str, float] = field(default_factory=dict)
    ugc_citation_counts: Dict[str, int] = field(default_factory=dict)
    ugc_from_citations: bool = False
    blocked_llm_count: int = 0
    blocked_llm_names: List[str] = field(default_factory=list)
    urgent_check_ids: Set[str] = field(default_factory=set)
    is_beginner: bool = False
    high_authority: bool = False
    notes: List[str] = field(default_factory=list)


def _status_rank(status: str) -> int:
    return _STATUS_ORDER.get(str(status or "").lower(), 99)


def _host_from_url(url: str) -> str:
    u = (url or "").strip()
    if not u.startswith(("http://", "https://")):
        u = "https://" + u
    try:
        h = (urlparse(u).netloc or "").lower()
        return h[4:] if h.startswith("www.") else h
    except Exception:
        return ""


def ugc_platform_from_url(url: str) -> Optional[str]:
    host = _host_from_url(url)
    if not host:
        return None
    for platform, hints in _UGC_PLATFORM_HOSTS.items():
        if any(h in host for h in hints):
            return platform
    return None


def _is_ugc_citation_source(source: Dict[str, Any], *, brand_domain: str = "") -> bool:
    url = str(source.get("url") or "").strip()
    if not url:
        return False
    cat = str(source.get("url_category") or "").strip().lower()
    if cat == "ugc":
        return True
    if cat in ("own_brand", "corporate"):
        return False
    if cat:
        return False
    host = _host_from_url(url)
    if brand_domain and host and (host == brand_domain or host.endswith("." + brand_domain)):
        return False
    return heuristic_url_category(url, [], brand_domain=brand_domain) == "ugc"


def _source_ugc_signal(source: Dict[str, Any]) -> Tuple[Optional[str], float, int]:
    """Señal de relevancia de una fuente UGC citada (mayor = más importante en el análisis)."""
    platform = ugc_platform_from_url(str(source.get("url") or ""))
    if not platform:
        return None, 0.0, 0

    meta = source.get("relevance_meta") if isinstance(source.get("relevance_meta"), dict) else {}
    domain_cite_pct = float(meta.get("domain_citation_pct") or 0)
    domain_rel_pct = float(meta.get("domain_relevance_pct") or 0)
    domain_cites = int(meta.get("citations_domain_scan") or meta.get("citations_domain") or 0)
    page_rel = float(source.get("relevance_score") or 0)

    signal = domain_cite_pct * 2.5 + domain_rel_pct * 1.8 + domain_cites * 12.0 + page_rel * 0.35
    return platform, signal, max(0, domain_cites)


def build_ugc_channel_profile(
    citation_sources: Optional[List[Dict[str, Any]]],
    checks: Optional[List[Dict[str, Any]]] = None,
    *,
    brand_domain: str = "",
) -> Tuple[Dict[str, int], Dict[str, float], Dict[str, int], List[str], bool]:
    """
    Perfil UGC para decidir dónde crear más contenido (reddit / youtube / linkedin).

    Returns: (relevance 0-100, weights, citation_counts, notes, used_citation_panel)
    """
    raw_scores: Dict[str, float] = {p: 0.0 for p in CONTENT_UGC_CHANNELS}
    cite_counts: Dict[str, int] = {p: 0 for p in CONTENT_UGC_CHANNELS}
    notes: List[str] = []
    used_panel = False

    for source in citation_sources or []:
        if not isinstance(source, dict) or not _is_ugc_citation_source(source, brand_domain=brand_domain):
            continue
        platform, signal, cites = _source_ugc_signal(source)
        if not platform or platform not in CONTENT_UGC_CHANNELS:
            continue
        if signal <= 0 and cites <= 0:
            continue
        used_panel = True
        raw_scores[platform] += signal
        cite_counts[platform] += max(1, cites)

    for check in checks or []:
        if not isinstance(check, dict):
            continue
        cid = str(check.get("id") or "")
        if not cid.startswith("src_geo_"):
            continue
        src_tags = [str(x).lower() for x in (check.get("sources") or []) if x]
        if "social_community" not in src_tags:
            continue
        url = str(check.get("primary_url") or check.get("detail") or "")
        platform = ugc_platform_from_url(url)
        if platform not in CONTENT_UGC_CHANNELS:
            continue
        used_panel = True
        raw_scores[platform] += 28.0
        cite_counts[platform] += 1

    if not used_panel:
        return (
            {p: 33 for p in CONTENT_UGC_CHANNELS},
            {p: round(1 / len(CONTENT_UGC_CHANNELS), 3) for p in CONTENT_UGC_CHANNELS},
            cite_counts,
            notes,
            False,
        )

    max_sig = max(raw_scores.values()) if raw_scores else 0.0
    relevance: Dict[str, int] = {}
    for p in CONTENT_UGC_CHANNELS:
        if max_sig <= 0:
            relevance[p] = 0
        else:
            relevance[p] = int(round(min(100.0, (raw_scores[p] / max_sig) * 100.0)))

    weights = _compute_platform_weights(relevance)
    ranked = sorted(CONTENT_UGC_CHANNELS, key=lambda p: raw_scores[p], reverse=True)
    top = ranked[0]
    if raw_scores[top] > 0:
        label = {"reddit": "Reddit", "youtube": "YouTube", "linkedin": "LinkedIn"}.get(top, top)
        notes.append(
            f"Fuentes UGC citadas en el análisis: {label} lidera "
            f"({cite_counts[top]} citas, relevancia {relevance[top]}/100). Priorizamos contenido ahí."
        )
    if raw_scores["reddit"] < max_sig * 0.2 and cite_counts["reddit"] <= 1:
        notes.append("Reddit aparece poco como fuente citada: menos recomendaciones de contenido en Reddit.")
    if raw_scores["linkedin"] > raw_scores["youtube"] * 1.25 and raw_scores["linkedin"] > 0:
        notes.append("LinkedIn pesa más que YouTube como fuente UGC: más acciones en LinkedIn que en video.")
    elif raw_scores["youtube"] > raw_scores["linkedin"] * 1.25 and raw_scores["youtube"] > 0:
        notes.append("YouTube pesa más que LinkedIn como fuente UGC: más contenido en video.")

    return relevance, weights, cite_counts, notes, True


def _compute_platform_weights(relevance: Dict[str, int]) -> Dict[str, float]:
    floors = {k: max(6, int(relevance.get(k) or 0)) for k in CONTENT_UGC_CHANNELS}
    li, yt, rd = floors["linkedin"], floors["youtube"], floors["reddit"]

    if rd < 18:
        floors["reddit"] = max(3, rd // 2)
    if li > yt + 18:
        floors["linkedin"] = int(li * 1.2)
        floors["youtube"] = max(4, int(yt * 0.7))
    elif yt > li + 18:
        floors["youtube"] = int(yt * 1.2)
        floors["linkedin"] = max(4, int(li * 0.7))

    total = sum(floors.values()) or 1
    return {k: round(floors[k] / total, 3) for k in CONTENT_UGC_CHANNELS}


def _count_blocked_llms(geo_cache: Optional[Dict[str, Any]]) -> Tuple[int, List[str]]:
    rows = geo_cache.get("ai_crawler_access") if isinstance(geo_cache, dict) else None
    if not isinstance(rows, list):
        return 0, []
    blocked: List[str] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("status") or "").lower() == "blocked":
            name = str(row.get("crawler") or row.get("platform_key") or "crawler").strip()
            if name:
                blocked.append(name)
    return len(blocked), blocked


def _collect_urgent_check_ids(
    checks: List[Dict[str, Any]],
    *,
    blocked_llm_count: int,
) -> Set[str]:
    urgent: Set[str] = set()
    by_id = {str(c.get("id") or ""): c for c in checks if isinstance(c, dict) and c.get("id")}

    for cid in ("gsc", "robots_txt", "llms_txt", "ga4"):
        ch = by_id.get(cid)
        if ch and _status_rank(str(ch.get("status") or "")) <= 1:
            urgent.add(cid)

    if blocked_llm_count > 0:
        for cid in ("robots_txt", "llms_txt"):
            ch = by_id.get(cid)
            if ch and _status_rank(str(ch.get("status") or "")) <= 1:
                urgent.add(cid)

    return urgent


def _pillar_label(pillar_id: str) -> str:
    return _PILLAR_LABELS.get(pillar_id, pillar_id.replace("_", " "))


def _check_label(check_id: str) -> str:
    return _CHECK_LABELS.get(check_id, check_id.replace("_", " "))


def _append_unique(notes: List[str], text: str) -> None:
    s = str(text or "").strip()
    if s and s not in notes:
        notes.append(s)


def _count_citation_categories(
    citation_sources: Optional[List[Dict[str, Any]]],
    *,
    brand_domain: str = "",
) -> Dict[str, int]:
    counts: Dict[str, int] = defaultdict(int)
    for source in citation_sources or []:
        if not isinstance(source, dict):
            continue
        url = str(source.get("url") or "").strip()
        if not url:
            continue
        cat = str(source.get("url_category") or "").strip().lower()
        if not cat:
            host = _host_from_url(url)
            if brand_domain and host and (host == brand_domain or host.endswith("." + brand_domain)):
                cat = "own_brand"
            else:
                cat = heuristic_url_category(url, [], brand_domain=brand_domain)
        counts[str(cat or "other")] += 1
    return dict(counts)


def _visibility_adaptation_note(visibility_pct: Optional[float], *, is_beginner: bool) -> Optional[str]:
    if visibility_pct is None:
        return None
    vis = float(visibility_pct)
    if vis <= 0.5:
        return (
            f"Visibilidad {vis:.1f}% en prompts del análisis: casi sin menciones; "
            "priorizamos medición de visitas, registro en buscadores, rastreo y acciones técnicas antes de outreach."
        )
    if is_beginner:
        return (
            f"Visibilidad {vis:.1f}% en prompts: muy baja; "
            "empezamos con lo técnico y menciones sencillas antes de escalar contenido."
        )
    if vis <= _LOW_VISIBILITY_THRESHOLD:
        return (
            f"Visibilidad {vis:.1f}% en prompts: baja; "
            "combinamos base técnica con pocas menciones de alto impacto."
        )
    if vis <= _MID_VISIBILITY_THRESHOLD:
        return (
            f"Visibilidad {vis:.1f}% en prompts: media; "
            "equilibramos técnico, fuentes citadas y contenido en canales UGC relevantes."
        )
    return (
        f"Visibilidad {vis:.1f}% en prompts: sólida; "
        "damos más peso a contenido UGC y menciones en medios del sector."
    )


def _audit_adaptation_notes(audit_overall: float, pillar_scores: Dict[str, int]) -> List[str]:
    out: List[str] = []
    if audit_overall <= 0 and not pillar_scores:
        return out
    overall = int(round(audit_overall))
    if overall < 45:
        out.append(
            f"Auditoría GEO {overall}/100: margen amplio de mejora; "
            "el programa empieza por los bloqueos más urgentes."
        )
    elif overall < 65:
        out.append(
            f"Auditoría GEO {overall}/100: base mejorable; "
            "alternamos técnico, citabilidad y presencia off-site."
        )
    else:
        out.append(
            f"Auditoría GEO {overall}/100: base razonable; "
            "reforzamos citabilidad, fuentes citadas y contenido en plataformas clave."
        )

    if not pillar_scores:
        return out

    ranked = sorted(pillar_scores.items(), key=lambda kv: kv[1])
    weakest_id, weakest_score = ranked[0]
    if weakest_score < 45:
        out.append(
            f"Pilar más débil: {_pillar_label(weakest_id)} ({weakest_score}/100). "
            "Concentramos tareas de ese bloque en semanas tempranas."
        )

    strong = [(pid, sc) for pid, sc in pillar_scores.items() if sc >= 72]
    if strong:
        labels = ", ".join(f"{_pillar_label(pid)} ({sc}/100)" for pid, sc in sorted(strong, key=lambda x: -x[1])[:2])
        out.append(f"Fortalezas actuales: {labels}. Las usamos como base mientras cerramos brechas.")
    return out


def _citation_mix_note(
    citation_sources: Optional[List[Dict[str, Any]]],
    *,
    brand_domain: str = "",
) -> Optional[str]:
    counts = _count_citation_categories(citation_sources, brand_domain=brand_domain)
    total = sum(counts.values())
    if total < 3:
        return None
    parts: List[str] = []
    for cat in ("ugc", "corporate", "reference", "own_brand"):
        n = counts.get(cat, 0)
        if n <= 0:
            continue
        pct = int(round(n / total * 100))
        parts.append(f"{_SOURCE_CATEGORY_LABELS.get(cat, cat)} {pct}%")
    if not parts:
        return None
    mix = ", ".join(parts)
    lead = "corporativas" if counts.get("corporate", 0) >= counts.get("ugc", 0) else "UGC"
    return (
        f"Mix de fuentes citadas ({total} URLs): {mix}. "
        f"Las respuestas de IA apoyan más en fuentes {lead}; ajustamos outreach y contenido."
    )


def _src_geo_outreach_note(checks: List[Dict[str, Any]]) -> Optional[str]:
    open_src: List[Dict[str, Any]] = []
    for check in checks:
        if not isinstance(check, dict):
            continue
        cid = str(check.get("id") or "")
        if not cid.startswith("src_geo_"):
            continue
        if _status_rank(str(check.get("status") or "")) >= 2:
            continue
        open_src.append(check)
    if not open_src:
        return None
    n = len(open_src)
    sample = str(open_src[0].get("title") or "fuente citada").strip()[:60]
    if n == 1:
        return f"1 fuente citada pendiente de mención ({sample}): priorizamos outreach directo ahí."
    return (
        f"{n} fuentes citadas en respuestas de IA sin mención aún: "
        f"priorizamos outreach (ej. {sample})."
    )


def _platform_check_notes(checks: List[Dict[str, Any]]) -> List[str]:
    by_id = {str(c.get("id") or ""): c for c in checks if isinstance(c, dict) and c.get("id")}
    out: List[str] = []

    yt_ch = by_id.get("youtube_channel")
    yt_fr = by_id.get("youtube_fresh")
    if yt_ch and _status_rank(str(yt_ch.get("status") or "")) <= 1:
        if yt_fr and _status_rank(str(yt_fr.get("status") or "")) <= 1:
            out.append(
                "YouTube sin señal clara (canal o vídeos recientes): "
                "incluimos acciones de video cuando el canal UGC lo justifica."
            )
        else:
            out.append(
                "Canal de YouTube poco visible en Google: "
                "reforzamos enlace desde la web y contenido en video."
            )
    elif yt_fr and _status_rank(str(yt_fr.get("status") or "")) <= 1:
        out.append(
            "Poca actividad reciente en YouTube indexada: "
            "priorizamos publicar o refrescar videos si YouTube es fuente UGC relevante."
        )

    li = by_id.get("linkedin_brand_serp")
    if li and _status_rank(str(li.get("status") or "")) <= 1:
        out.append(
            "LinkedIn con poca visibilidad en Google: "
            "sumamos artículos o publicaciones además del outreach en fuentes citadas."
        )

    schema = by_id.get("schema_markup")
    faq = by_id.get("faq_schema")
    if schema and faq and all(_status_rank(str(c.get("status") or "")) <= 1 for c in (schema, faq)):
        out.append(
            "Schema y FAQs sin marcar OK: "
            "suben en el orden técnico porque mejoran cómo las IA leen tu sitio."
        )
    elif schema and _status_rank(str(schema.get("status") or "")) <= 1:
        out.append("Schema markup pendiente: lo adelantamos en semanas técnicas tempranas.")

    return out


def _technical_priority_note(urgent: Set[str]) -> Optional[str]:
    if not urgent:
        return None
    labels = ", ".join(_check_label(cid) for cid in sorted(urgent))
    return f"Prioridad técnica inmediata: {labels} (afectan medición, rastreo o acceso de crawlers IA)."


def _blocked_llm_note(blocked_count: int, blocked_names: List[str]) -> Optional[str]:
    if blocked_count <= 0:
        return None
    if blocked_count <= 3 and blocked_names:
        names = ", ".join(blocked_names[:3])
        return f"Crawlers de IA bloqueados ({names}): revisar robots.txt y llms.txt antes de escalar contenido."
    return (
        f"{blocked_count} crawlers de IA bloqueados: "
        "revisar robots.txt y llms.txt antes de escalar contenido."
    )


def _dr_adaptation_note(domain_rating: Optional[float], *, high_authority: bool) -> Optional[str]:
    if domain_rating is None:
        return None
    dr = float(domain_rating)
    if high_authority:
        return (
            f"DR {dr:.0f}: autoridad de dominio alta; "
            "reducimos outreach de backlinks y foco en citabilidad y contenido."
        )
    if dr < 20:
        return (
            f"DR {dr:.0f}: autoridad aún baja; "
            "priorizamos directorios, menciones en fuentes citadas y base técnica antes de link building masivo."
        )
    return None


def build_adaptation_notes(
    *,
    checks: List[Dict[str, Any]],
    audit_overall: float,
    pillar_scores: Dict[str, int],
    visibility_pct: Optional[float],
    domain_rating: Optional[float],
    is_beginner: bool,
    high_authority: bool,
    urgent_check_ids: Set[str],
    blocked_llm_count: int,
    blocked_llm_names: List[str],
    ugc_notes: List[str],
    ugc_from_citations: bool,
    citation_sources: Optional[List[Dict[str, Any]]],
    brand_domain: str = "",
) -> List[str]:
    """Notas cortas y fundamentadas que explican por qué el playbook se adaptó así."""
    notes: List[str] = []

    vis_note = _visibility_adaptation_note(visibility_pct, is_beginner=is_beginner)
    if vis_note:
        _append_unique(notes, vis_note)

    for note in _audit_adaptation_notes(audit_overall, pillar_scores):
        _append_unique(notes, note)

    for note in ugc_notes:
        _append_unique(notes, note)

    mix_note = _citation_mix_note(citation_sources, brand_domain=brand_domain)
    if mix_note:
        _append_unique(notes, mix_note)

    tech_note = _technical_priority_note(urgent_check_ids)
    if tech_note:
        _append_unique(notes, tech_note)

    llm_note = _blocked_llm_note(blocked_llm_count, blocked_llm_names)
    if llm_note:
        _append_unique(notes, llm_note)

    for note in _platform_check_notes(checks):
        _append_unique(notes, note)

    src_note = _src_geo_outreach_note(checks)
    if src_note:
        _append_unique(notes, src_note)

    dr_note = _dr_adaptation_note(domain_rating, high_authority=high_authority)
    if dr_note:
        _append_unique(notes, dr_note)

    if not ugc_from_citations:
        _append_unique(
            notes,
            "Sin panel de fuentes citadas en este scan: cupos de contenido UGC con pesos neutros.",
        )

    return notes[:14]


def build_brand_playbook_context(
    geo_cache: Optional[Dict[str, Any]],
    *,
    visibility_pct: Optional[float] = None,
    domain_rating: Optional[float] = None,
    citation_sources: Optional[List[Dict[str, Any]]] = None,
    brand_domain: str = "",
) -> BrandPlaybookContext:
    checks: List[Dict[str, Any]] = []
    if isinstance(geo_cache, dict):
        raw = geo_cache.get("checks")
        if isinstance(raw, list):
            checks = [c for c in raw if isinstance(c, dict)]

    audit = build_audit_summary_from_checks(checks)
    pillars = {
        str(p.get("id") or ""): int(p.get("score") or 0)
        for p in (audit.get("pillars") or [])
        if isinstance(p, dict)
    }

    platform_relevance, platform_weights, ugc_cites, ugc_notes, from_citations = build_ugc_channel_profile(
        citation_sources,
        checks,
        brand_domain=brand_domain,
    )

    blocked_count, blocked_names = _count_blocked_llms(geo_cache)
    urgent = _collect_urgent_check_ids(checks, blocked_llm_count=blocked_count)

    vis: Optional[float] = None
    if visibility_pct is not None:
        try:
            vis = float(visibility_pct)
        except (TypeError, ValueError):
            vis = None

    dr: Optional[float] = None
    if domain_rating is not None:
        try:
            dr = float(domain_rating)
        except (TypeError, ValueError):
            dr = None

    is_beginner = vis is not None and vis <= _BEGINNER_VISIBILITY_THRESHOLD
    high_authority = dr is not None and dr >= _HIGH_DR_THRESHOLD

    notes = build_adaptation_notes(
        checks=checks,
        audit_overall=float(audit.get("overall") or 0),
        pillar_scores=pillars,
        visibility_pct=vis,
        domain_rating=dr,
        is_beginner=is_beginner,
        high_authority=high_authority,
        urgent_check_ids=urgent,
        blocked_llm_count=blocked_count,
        blocked_llm_names=blocked_names,
        ugc_notes=ugc_notes,
        ugc_from_citations=from_citations,
        citation_sources=citation_sources,
        brand_domain=brand_domain,
    )

    return BrandPlaybookContext(
        visibility_pct=vis,
        domain_rating=dr,
        audit_overall=float(audit.get("overall") or 0),
        pillar_scores=pillars,
        platform_relevance=platform_relevance,
        platform_weights=platform_weights,
        ugc_citation_counts=ugc_cites,
        ugc_from_citations=from_citations,
        blocked_llm_count=blocked_count,
        blocked_llm_names=blocked_names,
        urgent_check_ids=urgent,
        is_beginner=is_beginner,
        high_authority=high_authority,
        notes=notes,
    )


def fortnight_global_index(fortnight_id: str) -> int:
    fid = str(fortnight_id or "")
    mm = re.match(r"^m(\d+)_q(\d+)$", fid, re.I)
    if mm:
        return (int(mm.group(1)) - 1) * 2 + int(mm.group(2))
    return 1


def adapted_category_targets(
    base_targets: Dict[str, int],
    context: BrandPlaybookContext,
    *,
    fortnight_id: str,
) -> Dict[str, int]:
    """Ajusta cupos por quincena según señales de la marca."""
    out = {k: max(0, int(v or 0)) for k, v in base_targets.items()}
    gi = fortnight_global_index(fortnight_id)
    pw = context.platform_weights or {"linkedin": 0.33, "youtube": 0.33, "reddit": 0.34}

    if context.is_beginner and gi <= 3:
        out["technical"] = min(2, out.get("technical", 0) + 1)
        out["custom_mentions"] = max(0, out.get("custom_mentions", 0) - 1)
        if gi <= 2:
            out["reddit"] = max(0, out.get("reddit", 0) - 1)

    tech_score = context.pillar_scores.get("technical_foundations", 100)
    if tech_score < 45 and gi <= 4:
        out["technical"] = min(2, out.get("technical", 0) + 1)

    if context.high_authority:
        out["custom_mentions"] = max(0, out.get("custom_mentions", 0) - 1)
        if gi <= 6:
            out["custom_mentions"] = max(0, out["custom_mentions"] - 1)

    reddit_w = pw.get("reddit", 0.33)
    if reddit_w < 0.15:
        out["reddit"] = 0 if gi <= 10 else max(0, out.get("reddit", 0) - 1)
    elif reddit_w < 0.22:
        out["reddit"] = max(0, min(out.get("reddit", 0), 1))

    yt_w, li_w = pw.get("youtube", 0.33), pw.get("linkedin", 0.33)
    if li_w > yt_w + 0.12:
        if out.get("linkedin", 0) == 0 and gi >= 2:
            out["linkedin"] = 1
        if gi <= 10 and out.get("youtube", 0) > 0 and yt_w < 0.2:
            out["youtube"] = max(0, out.get("youtube", 0) - 1)
    elif yt_w > li_w + 0.12 and out.get("youtube", 0) == 0 and gi >= 2:
        out["youtube"] = min(1, out.get("youtube", 0) + 1)

    if context.is_beginner and gi <= 2:
        out["relevant_mentions"] = max(0, min(out.get("relevant_mentions", 0), 1))

    return out


def check_urgency_score(
    check: Dict[str, Any],
    context: BrandPlaybookContext,
    section_key: str,
) -> float:
    """Mayor puntaje = más urgente (asignar antes)."""
    cid = str(check.get("id") or "")
    st = _status_rank(str(check.get("status") or ""))
    if st >= 2:
        return -1000.0 + int(check.get("relevance") or 0)

    score = 500.0 - st * 80.0
    score += float(_URGENT_TECHNICAL_IDS.get(cid, 0))
    score += int(check.get("relevance") or 0) * 0.35

    if cid in context.urgent_check_ids:
        score += 180.0

    if context.blocked_llm_count and cid in ("robots_txt", "llms_txt"):
        score += 120.0

    tech_pillar = context.pillar_scores.get("technical_foundations", 100)
    if section_key == "technical" and tech_pillar < 50:
        score += 90.0

    if section_key == "custom_mentions":
        if context.high_authority:
            score -= 220.0
        if context.is_beginner:
            score -= 120.0
        if cid.startswith("src_geo_"):
            url = str(check.get("primary_url") or check.get("detail") or "")
            platform = ugc_platform_from_url(url)
            if platform and context.platform_relevance.get(platform, 0) >= 50:
                score += 80.0
            elif platform and context.platform_relevance.get(platform, 0) < 25:
                score -= 60.0
            else:
                score += 40.0

    if section_key == "relevant_mentions":
        blob = f"{cid} {check.get('title') or ''}".lower()
        if "linkedin" in blob:
            score += context.platform_relevance.get("linkedin", 0) * 0.6
        if "youtube" in blob:
            score += context.platform_relevance.get("youtube", 0) * 0.6
            score -= max(0, context.platform_relevance.get("linkedin", 0) - context.platform_relevance.get("youtube", 0)) * 0.25
        if "reddit" in blob:
            score += context.platform_relevance.get("reddit", 0) * 0.5
            if context.platform_weights.get("reddit", 0.33) < 0.18:
                score -= 180.0

    structured = context.pillar_scores.get("structured_data", 100)
    if cid in ("schema_markup", "faq_schema") and structured < 50:
        score += 70.0

    content_eeat = context.pillar_scores.get("content_eeat", 100)
    if cid in (
        "content_placeholder_stats",
        "pricing_consistency",
        "homepage_proof",
        "homepage_direct_answer",
    ) and content_eeat < 50:
        score += 60.0

    return score


def sort_checks_for_brand(
    checks: List[Dict[str, Any]],
    context: BrandPlaybookContext,
    section_key: str,
) -> List[Dict[str, Any]]:
    return sorted(
        checks,
        key=lambda c: check_urgency_score(c, context, section_key),
        reverse=True,
    )
