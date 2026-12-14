"""
Resumen cliente del análisis en CreceRank (admin testing): qué muestra el dashboard + CTA Accionables GEO.
"""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.dashboard.analytics import (
    OPENAI_ANALYTICS_MODEL,
    infer_brand_display_name_openai,
    openai_chat_output_limit_kwargs,
    openai_chat_sampling_kwargs,
)
from app.dashboard.ahrefs_client import domain_from_brand_url
from app.dashboard.dataforseo_client import read_dataforseo_panel_cache_for_display
from app.dashboard.geo_audit_summary import build_audit_summary_from_checks
from app.dashboard.geo_recommendations import _primary_brand_name
from app.dashboard.models import Scan
from app.dashboard.scan_api_costs import record_openai_chat_response
from app.setup.models import Brand

logger = logging.getLogger(__name__)

_SUMMARY_KEY = "ai_visibility_lead_paragraph"
_SUMMARY_BLOCK_KEY = "ai_visibility_lead_block"
_SUMMARY_BLOCK_VERSION = 3  # v3: resumen cacheado por idioma (es/en/pt)


def _normalize_ui_lang(lang: Optional[str]) -> str:
    raw = (lang or "es").strip().lower()
    if raw.startswith("en"):
        return "en"
    if raw.startswith("pt"):
        return "pt"
    return "es"


def _analyzed_brand_display_name(brand: Brand, scan: Scan) -> str:
    """Igual que el dashboard: nombre oficial (perfil) > inferencia del scan > heurística."""
    off = getattr(brand, "official_name", None)
    if isinstance(off, str) and off.strip():
        return off.strip()[:200]
    sm = scan.summary if isinstance(scan.summary, dict) else {}
    ai = sm.get("brand_display_name_ai")
    if isinstance(ai, str) and ai.strip():
        return ai.strip()[:200]
    return _primary_brand_name(brand)


_GEO_ACCIONABLES_CTA_ES = (
    "Para ver pasos concretos de cómo mejorar y liderar en las respuestas de la IA, "
    "entra a Accionables GEO en CreceRank."
)
_GEO_ACCIONABLES_CTA_EN = (
    "To see concrete steps to improve and lead in AI answers, "
    "open GEO Action Plan in CreceRank."
)
_GEO_ACCIONABLES_CTA_PT = (
    "Para ver passos concretos de como melhorar e liderar nas respostas da IA, "
    "abra Ações GEO no CreceRank."
)


def _format_rank_phrase(rank: int, total: int) -> str:
    return f"puesto {rank} de {total} marcas"


def _geo_readiness_plain(score: int) -> str:
    return (
        f"Preparación del sitio para IA: {score} sobre 100. "
        "Resume qué tan listo está tu web para que las IA la citen y la entiendan "
        "(contenido, estructura y señales técnicas del sitio)."
    )


def _sanitize_client_prose(text: str) -> str:
    """Quita # delante de puestos numéricos (p. ej. «puesto #9 de 11» → «puesto 9 de 11»)."""
    if not text:
        return text
    out = re.sub(r"\bpuesto\s*#\s*(\d+)", r"puesto \1", text, flags=re.IGNORECASE)
    out = re.sub(r"#\s*(\d+)\s+de\s+(\d+)", r"\1 de \2", out)
    out = re.sub(r"\bpuesto\s*#(\d+)", r"puesto \1", out, flags=re.IGNORECASE)
    return out


def _normalize_reader_address(text: str) -> str:
    """Tuteo con tú/tu (no voseo rioplatense)."""
    if not text:
        return text
    fixes = (
        ("mirá", "mira"),
        ("Mirá", "Mira"),
        ("vos", "tú"),
        ("Vos", "Tú"),
        ("entrá", "entra"),
        ("Entrá", "Entra"),
        ("usá", "usa"),
        ("Usá", "Usa"),
        ("agregá", "agrega"),
        ("Agregá", "Agrega"),
        ("tenés", "tienes"),
        ("Tenés", "Tienes"),
    )
    out = text
    for old, new in fixes:
        out = out.replace(old, new)
    return out


def _finalize_client_text(text: str, lang: str = "es") -> str:
    lang = _normalize_ui_lang(lang)
    out = _sanitize_client_prose(_ensure_dashboard_geo_cta(text, lang=lang))
    if lang == "es":
        out = _normalize_reader_address(out)
    return out


def _normalize_paragraph_output(text: str, *, max_paragraphs: int = 3) -> str:
    """Conserva párrafos separados por línea en blanco; normaliza espacios dentro de cada uno."""
    raw = (text or "").strip()
    if not raw:
        return ""
    parts = re.split(r"\n\s*\n", raw)
    paras: List[str] = []
    for p in parts:
        line = " ".join(p.split())
        if line:
            paras.append(line)
    if not paras:
        paras = [" ".join(raw.split())]
    return "\n\n".join(paras[: max(1, max_paragraphs)])


def _geo_accionables_cta(lang: str = "es") -> str:
    code = _normalize_ui_lang(lang)
    if code == "en":
        return _GEO_ACCIONABLES_CTA_EN
    if code == "pt":
        return _GEO_ACCIONABLES_CTA_PT
    return _GEO_ACCIONABLES_CTA_ES


def _ensure_dashboard_geo_cta(text: str, lang: str = "es") -> str:
    """Cierra el resumen dashboard con la recomendación a Accionables GEO / GEO Action Plan."""
    lang = _normalize_ui_lang(lang)
    cta = _geo_accionables_cta(lang)
    body = _normalize_paragraph_output(_sanitize_client_prose(text), max_paragraphs=4)
    if not body:
        return cta
    low = body.lower()
    if lang == "en":
        if "geo action plan" in low:
            return body
        paras = body.split("\n\n")
        if paras and paras[-1].lower().startswith("to see concrete"):
            return body
    elif lang == "pt":
        if "ações geo" in low or "acoes geo" in low:
            return body
        paras = body.split("\n\n")
        if paras and paras[-1].lower().startswith("para ver passos"):
            return body
    else:
        if "accionables geo" in low:
            return body
        paras = body.split("\n\n")
        if paras and paras[-1].lower().startswith("para ver pasos"):
            return body
    paras = body.split("\n\n")
    paras.append(cta)
    return "\n\n".join(paras[:4])


def build_dashboard_mini_summary(ctx: Dict[str, Any]) -> List[str]:
    """Bullets en lenguaje llano: qué muestra el dashboard en este análisis."""
    leadership = ctx.get("leadership") if isinstance(ctx.get("leadership"), dict) else {}
    analyzed_name = (
        (leadership.get("analyzed_brand_name") or ctx.get("analyzed_brand_name") or "").strip()
    )
    leader_name = (leadership.get("leader_name") or ctx.get("brand_name") or "").strip()
    analyzed_row = ctx.get("analyzed_brand") if isinstance(ctx.get("analyzed_brand"), dict) else {}
    leader_row = ctx.get("leader") if isinstance(ctx.get("leader"), dict) else {}
    vis_analyzed = _pct_int(analyzed_row.get("visibility_pct"))
    vis_leader = _pct_int(leader_row.get("visibility_pct"))
    n_ranked = int(leadership.get("ranked_count") or len(ctx.get("competitors") or []) or 0)
    sources = ctx.get("sources_panel") if isinstance(ctx.get("sources_panel"), dict) else {}
    n_sources = int(sources.get("total_sources_panel") or 0)
    total_prompts = ctx.get("total_prompts")
    prompts_mention = ctx.get("prompts_with_mention")

    lines: List[str] = []
    if analyzed_name:
        if vis_analyzed is not None:
            lines.append(f"Tu marca ({analyzed_name}): ~{vis_analyzed}% de las respuestas de la IA.")
        else:
            lines.append(f"Marca que analizaste: {analyzed_name}.")

    if leader_name:
        if leadership.get("analyzed_is_leader") is True:
            if vis_leader is not None:
                lines.append(f"Va primera entre competidores (~{vis_leader}% de presencia).")
        elif vis_leader is not None:
            lines.append(
                f"Va primera {leader_name} (~{vis_leader}%); no es la marca que escaneaste."
            )

    rank = leadership.get("analyzed_rank")
    if analyzed_name and isinstance(rank, int) and n_ranked > 0 and leadership.get("analyzed_is_leader") is not True:
        lines.append(f"{analyzed_name} queda en {_format_rank_phrase(rank, n_ranked)}.")

    geo = ctx.get("geo") if isinstance(ctx.get("geo"), dict) else {}
    geo_score = geo.get("geo_overall_score")
    if geo_score is not None:
        try:
            lines.append(_geo_readiness_plain(int(round(float(geo_score)))))
        except (TypeError, ValueError):
            pass

    if n_sources > 0:
        lines.append(f"Hay {n_sources} páginas que la IA citó como fuente.")

    if total_prompts is not None:
        try:
            tp = int(total_prompts)
            pm = int(prompts_mention) if prompts_mention is not None else 0
            if tp > 0:
                lines.append(f"Tu marca salió en {pm} de {tp} preguntas del análisis.")
        except (TypeError, ValueError):
            pass

    return lines[:4]


def _paragraph_from_cache_block(block: dict, lang: str = "es") -> str:
    lang = _normalize_ui_lang(lang)
    by_lang = block.get("by_lang")
    if isinstance(by_lang, dict):
        val = str(by_lang.get(lang) or "").strip()
        if val:
            return val
    # Legacy: un solo párrafo (siempre español) — no servir en EN
    if lang == "es":
        paragraph = str(block.get("paragraph") or "").strip()
        if paragraph:
            return paragraph
        variants = block.get("variants")
        if isinstance(variants, dict):
            return str(variants.get("dashboard") or variants.get("combined") or "").strip()
    return ""


def _load_cached_lead_block(sm: dict, lang: str = "es") -> Optional[Dict[str, Any]]:
    lang = _normalize_ui_lang(lang)
    block = sm.get(_SUMMARY_BLOCK_KEY)
    if isinstance(block, dict):
        try:
            if int(block.get("version") or 0) < _SUMMARY_BLOCK_VERSION:
                # v2 sin by_lang: solo reutilizar si pedimos español
                if int(block.get("version") or 0) >= 2 and lang == "es":
                    raw = str(block.get("paragraph") or "").strip()
                    if not raw:
                        variants = block.get("variants")
                        if isinstance(variants, dict):
                            raw = str(variants.get("dashboard") or variants.get("combined") or "").strip()
                    if raw:
                        return {"paragraph": _finalize_client_text(raw, lang="es"), "lang": "es"}
                return None
        except (TypeError, ValueError):
            return None
        raw = _paragraph_from_cache_block(block, lang)
        if raw:
            return {"paragraph": _finalize_client_text(raw, lang=lang), "lang": lang}
    if lang == "es":
        legacy = sm.get(_SUMMARY_KEY)
        if isinstance(legacy, str) and legacy.strip():
            return {"paragraph": _finalize_client_text(legacy.strip(), lang="es"), "lang": "es"}
    return None


def _fnum(v: Any, digits: int = 1) -> Optional[float]:
    if v is None:
        return None
    try:
        return round(float(v), digits)
    except (TypeError, ValueError):
        return None


def _brand_dr(bundle: Any) -> Optional[float]:
    if not isinstance(bundle, dict):
        return None
    return _fnum(bundle.get("domain_rating"))


def _citation_stats(scan: Scan) -> Dict[str, Any]:
    raw = scan.citation_brand_map if isinstance(scan.citation_brand_map, dict) else {}
    m = raw.get("map") if isinstance(raw.get("map"), dict) else raw
    if not isinstance(m, dict):
        return {"total_sources": 0, "sources_mentioning_brand": 0}
    total = len(m)
    mentions = sum(1 for v in m.values() if v is True)
    return {"total_sources": total, "sources_mentioning_brand": mentions}


def _sources_stats(scan: Scan) -> Dict[str, Any]:
    sac = scan.sources_analysis_cache if isinstance(scan.sources_analysis_cache, dict) else {}
    sources = sac.get("sources") if isinstance(sac.get("sources"), list) else []
    if not sources:
        return {"total_sources_panel": 0, "sources_mentioning_brand": 0}
    mb = sum(1 for s in sources if isinstance(s, dict) and s.get("mentions_brand"))
    return {"total_sources_panel": len(sources), "sources_mentioning_brand": mb}


def _geo_audit_snapshot(scan: Scan) -> Dict[str, Any]:
    geo = scan.geo_recommendations_cache if isinstance(scan.geo_recommendations_cache, dict) else {}
    checks = geo.get("checks") if isinstance(geo.get("checks"), list) else []
    audit = build_audit_summary_from_checks(checks) if checks else {}
    pass_n = warn_n = fail_n = 0
    highlight_pass: List[str] = []
    highlight_warn: List[str] = []
    for c in checks:
        if not isinstance(c, dict):
            continue
        st = (c.get("status") or "").strip().lower()
        label = (c.get("title") or c.get("id") or "").strip()[:80]
        if st == "pass":
            pass_n += 1
            if len(highlight_pass) < 6 and label:
                highlight_pass.append(label)
        elif st == "warn":
            warn_n += 1
            if len(highlight_warn) < 4 and label:
                highlight_warn.append(label)
        elif st == "fail":
            fail_n += 1
    pillars = audit.get("pillars") if isinstance(audit.get("pillars"), list) else []
    top_pillars = [
        {"id": p.get("id"), "score": p.get("score"), "weight_pct": p.get("weight_pct")}
        for p in pillars[:6]
        if isinstance(p, dict)
    ]
    return {
        "geo_overall_score": audit.get("overall"),
        "geo_checks_pass": pass_n,
        "geo_checks_warn": warn_n,
        "geo_checks_fail": fail_n,
        "geo_pillars": top_pillars,
        "geo_strengths": highlight_pass,
        "geo_gaps": highlight_warn,
    }


def _competitor_rows_for_context(
    sm: dict,
    analyzed_brand_name: str,
    scan: Scan,
    *,
    brand_dr: Optional[float] = None,
    own_visibility_pct: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """Misma lista que el panel: tu marca primero + competidores del summary."""
    brand_avg_pos = _fnum(sm.get("avg_position"))
    own_vis = (
        _fnum(own_visibility_pct)
        if own_visibility_pct is not None
        else _fnum(scan.visibility_pct)
    )
    rows: List[Dict[str, Any]] = [
        {
            "name": analyzed_brand_name,
            "visibility_pct": own_vis,
            "avg_position": brand_avg_pos,
            "domain_rating": brand_dr,
            "is_own_brand": True,
        }
    ]
    for row in sm.get("competitors") or []:
        if not isinstance(row, dict):
            continue
        rows.append(
            {
                "name": (row.get("name") or "").strip()[:120],
                "visibility_pct": _fnum(row.get("visibility_pct")),
                "avg_position": _fnum(row.get("avg_position")),
                "domain_rating": _fnum(row.get("domain_rating")),
                "is_own_brand": False,
            }
        )
    return rows


def _dashboard_competitor_sort_key(row: Dict[str, Any]) -> Tuple[float, int, str]:
    """Igual que la tabla Competidores del dashboard: solo % visibilidad; empate → tu marca primero."""
    vis = row.get("visibility_pct")
    vis_key = -(float(vis) if vis is not None else -1.0)
    own_first = 0 if row.get("is_own_brand") else 1
    return (vis_key, own_first, (row.get("name") or "").lower())


def _rank_competitors_by_visibility(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    ranked = sorted(rows, key=_dashboard_competitor_sort_key)
    out: List[Dict[str, Any]] = []
    for i, row in enumerate(ranked, start=1):
        out.append({**row, "rank": i})
    return out


def _pick_visibility_leader(ranked: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    return ranked[0] if ranked else None


def _leadership_meta(
    ranked: List[Dict[str, Any]],
    leader: Optional[Dict[str, Any]],
    analyzed_brand_name: str,
) -> Dict[str, Any]:
    own = next((r for r in ranked if r.get("is_own_brand")), None)
    if not leader:
        return {
            "leader_name": None,
            "leader_visibility_pct": None,
            "analyzed_brand_name": analyzed_brand_name,
            "analyzed_is_leader": None,
            "analyzed_rank": own.get("rank") if own else None,
            "analyzed_visibility_pct": own.get("visibility_pct") if own else None,
            "note": "sin ranking de visibilidad",
        }
    return {
        "leader_name": leader.get("name"),
        "leader_visibility_pct": leader.get("visibility_pct"),
        "leader_is_analyzed_brand": bool(leader.get("is_own_brand")),
        "analyzed_brand_name": analyzed_brand_name,
        "analyzed_is_leader": bool(leader.get("is_own_brand")),
        "analyzed_rank": own.get("rank") if own else None,
        "analyzed_visibility_pct": own.get("visibility_pct") if own else None,
        "ranked_count": len(ranked),
    }


def gather_ai_visibility_lead_context(db: Session, brand: Brand, scan: Scan) -> Dict[str, Any]:
    sm = scan.summary if isinstance(scan.summary, dict) else {}
    ahrefs = brand.ahrefs_cache if isinstance(brand.ahrefs_cache, dict) else {}
    dfs = read_dataforseo_panel_cache_for_display(brand)
    analyzed_brand_name = _analyzed_brand_display_name(brand, scan)
    brand_dr = _brand_dr(ahrefs)

    from app.dashboard.routes import _panel_visibility_tuple

    vis_eff, _vis_scan, _vis_ov = _panel_visibility_tuple(db, brand, scan)
    competitors = _competitor_rows_for_context(
        sm,
        analyzed_brand_name,
        scan,
        brand_dr=brand_dr,
        own_visibility_pct=vis_eff,
    )
    ranked = _rank_competitors_by_visibility(competitors)
    leader = _pick_visibility_leader(ranked)
    leadership = _leadership_meta(ranked, leader, analyzed_brand_name)

    leader_name = (leader.get("name") if leader else None) or analyzed_brand_name

    referring_pages = None
    if isinstance(dfs, dict):
        rp = dfs.get("referring_pages")
        if isinstance(rp, (int, float)):
            referring_pages = int(rp)
        elif isinstance(rp, dict):
            referring_pages = rp.get("count") or rp.get("total")

    analyzed_row = next((r for r in ranked if r.get("is_own_brand")), None)

    return {
        "brand_name": leader_name,
        "analyzed_brand_name": analyzed_brand_name,
        "analyzed_brand_official_name": (
            (getattr(brand, "official_name", None) or "").strip()[:200] or None
        ),
        "leader": leader,
        "analyzed_brand": analyzed_row,
        "brand_url": (brand.url or "").strip(),
        "brand_domain": domain_from_brand_url(brand.url or ""),
        "country_iso": (brand.country_iso or "").strip() or None,
        "scan_id": scan.id,
        "scan_finished_at": scan.finished_at.isoformat() if scan.finished_at else None,
        "visibility_pct": leader.get("visibility_pct") if leader else _fnum(scan.visibility_pct),
        "avg_position": leader.get("avg_position") if leader else _fnum(sm.get("avg_position")),
        "total_prompts": sm.get("total_prompts"),
        "prompts_with_mention": sm.get("prompts_with_mention"),
        "domain_rating": leader.get("domain_rating") if leader else brand_dr,
        "referring_pages_count": referring_pages,
        "dataforseo_configured": bool(dfs.get("configured")) if isinstance(dfs, dict) else False,
        "citations": _citation_stats(scan),
        "sources_panel": _sources_stats(scan),
        "geo": _geo_audit_snapshot(scan),
        "competitors": ranked,
        "leadership": leadership,
        "analysis_prompt_preview": (getattr(scan, "analysis_prompt_text_at_scan", None) or "")[:400],
        "geo_and_citations_scope": (
            "marca_analizada"
            if leader and not leader.get("is_own_brand")
            else "marca_lider_y_analizada"
        ),
    }


def _dr_band(dr: Optional[float]) -> str:
    if dr is None:
        return "sin dato de autoridad del sitio"
    if dr >= 45:
        return "autoridad del sitio alta"
    if dr >= 25:
        return "autoridad del sitio media-alta"
    if dr >= 12:
        return "autoridad del sitio media"
    return "autoridad del sitio más baja que la del líder"


def _position_phrase(avg_pos: Optional[float]) -> str:
    if avg_pos is None:
        return "posición en las respuestas no disponible"
    if avg_pos <= 1.8:
        return "suele aparecer muy arriba en las respuestas de la IA"
    if avg_pos <= 3.0:
        return "suele aparecer en buena posición en las respuestas"
    return "aparece más abajo en las respuestas que el líder"


def _pct_int(v: Optional[float]) -> Optional[int]:
    n = _fnum(v, 0)
    return int(n) if n is not None else None


def _client_readable_snapshot(ctx: Dict[str, Any]) -> Dict[str, Any]:
    """Hechos en lenguaje cliente para que el modelo no copie claves técnicas del JSON."""
    leader = ctx.get("leader") if isinstance(ctx.get("leader"), dict) else {}
    analyzed = ctx.get("analyzed_brand") if isinstance(ctx.get("analyzed_brand"), dict) else {}
    ranked = ctx.get("competitors") if isinstance(ctx.get("competitors"), list) else []
    leadership = ctx.get("leadership") if isinstance(ctx.get("leadership"), dict) else {}

    others = [
        {
            "name": (r.get("name") or "").strip()[:80],
            "presence_pct": _pct_int(r.get("visibility_pct")),
            "rank": r.get("rank"),
        }
        for r in ranked
        if isinstance(r, dict) and not r.get("is_own_brand")
    ][:4]

    citations = ctx.get("citations") if isinstance(ctx.get("citations"), dict) else {}
    total_c = int(citations.get("total_sources") or 0)
    mention_c = int(citations.get("sources_mentioning_brand") or 0)
    cite_note = None
    if total_c > 0 and leadership.get("analyzed_is_leader") is not True:
        analyzed_name = (leadership.get("analyzed_brand_name") or "").strip()
        if analyzed_name and mention_c == 0:
            cite_note = f"En las fuentes del análisis, el sitio de {analyzed_name} casi no aparece citado por las IA."
        elif analyzed_name and total_c > 0:
            pct = round(100 * mention_c / total_c)
            cite_note = (
                f"En las fuentes del análisis, el sitio de {analyzed_name} aparece citado en "
                f"aprox. {pct}% de las referencias revisadas."
            )

    geo = ctx.get("geo") if isinstance(ctx.get("geo"), dict) else {}
    geo_score = geo.get("geo_overall_score")
    geo_note = None
    geo_readiness = None
    if geo_score is not None:
        try:
            gs = int(round(float(geo_score)))
            geo_readiness = {
                "score_out_of_100": gs,
                "plain_summary": _geo_readiness_plain(gs),
                "hint_for_writer": (
                    "Si mencionas este puntaje, agrega una frase muy breve: de 0 a 100, "
                    "qué tan preparado está el sitio para que las IA lo citen y lo entiendan."
                ),
            }
            if leadership.get("analyzed_is_leader") is not True:
                geo_note = _geo_readiness_plain(gs)
        except (TypeError, ValueError):
            pass

    n_ranked = int(leadership.get("ranked_count") or len(ranked) or 0)
    analyzed_rank = analyzed.get("rank") or leadership.get("analyzed_rank")
    rank_phrase = None
    if isinstance(analyzed_rank, int) and n_ranked > 0:
        rank_phrase = _format_rank_phrase(analyzed_rank, n_ranked)

    return {
        "leader": {
            "name": (leader.get("name") or ctx.get("brand_name") or "").strip(),
            "presence_in_ai_answers_pct": _pct_int(leader.get("visibility_pct")),
            "position_in_answers": _position_phrase(_fnum(leader.get("avg_position"))),
            "site_authority": _dr_band(_fnum(leader.get("domain_rating"))),
        },
        "analyzed_brand": {
            "name": (
                (ctx.get("analyzed_brand_official_name") or "").strip()
                or (analyzed.get("name") or leadership.get("analyzed_brand_name") or "").strip()
            ),
            "official_display_name": (ctx.get("analyzed_brand_official_name") or "").strip() or None,
            "presence_in_ai_answers_pct": _pct_int(analyzed.get("visibility_pct")),
            "rank_in_comparison": analyzed_rank,
            "rank_phrase_plain": rank_phrase,
            "site_authority": _dr_band(_fnum(analyzed.get("domain_rating"))),
        },
        "site_readiness_for_ai": geo_readiness,
        "other_brands_in_ranking": others,
        "analyzed_brand_is_leader": leadership.get("analyzed_is_leader") is True,
        "optional_context_for_contrast": [x for x in (cite_note, geo_note) if x],
    }


def _prompt_payload(ctx: Dict[str, Any]) -> Dict[str, Any]:
    ranked = ctx.get("competitors") if isinstance(ctx.get("competitors"), list) else []
    return {
        "client_snapshot": _client_readable_snapshot(ctx),
        "dashboard_facts_for_opening": build_dashboard_mini_summary(ctx),
        "leadership": ctx.get("leadership"),
        "leader": ctx.get("leader"),
        "analyzed_brand": ctx.get("analyzed_brand"),
        "competitors_ranked": ranked[:6],
        "country_iso": ctx.get("country_iso"),
    }


def _context_note(ctx: Dict[str, Any]) -> str:
    lead = ctx.get("leadership") or {}
    subject = (ctx.get("brand_name") or "").strip()
    snap = _client_readable_snapshot(ctx)
    analyzed_display = (snap.get("analyzed_brand") or {}).get("name") or (ctx.get("analyzed_brand_name") or "").strip()
    if subject and analyzed_display and subject.lower() != analyzed_display.lower():
        return (
            f"\nEn el análisis, quien va primero entre competidores es **{subject}**; "
            f"la marca que el cliente escaneó es **{analyzed_display}**. "
            "Menciona ambos con claridad si aplica; no digas que la marca escaneada lidera si no es así.\n"
        )
    return ""


def _build_openai_dashboard_prompt(ctx: Dict[str, Any], lang: str = "es") -> str:
    data_json = json.dumps(_prompt_payload(ctx), ensure_ascii=False, indent=2)
    context_note = _context_note(ctx)
    lang = _normalize_ui_lang(lang)

    if lang == "en":
        return f"""Write a **general summary** of the CreceRank analysis for a business owner with no technical background. Sources: ChatGPT, Google AI, Gemini, and Perplexity.
{context_note}
═══════════════════════════════════
CONTENT
═══════════════════════════════════
- Your brand (official name), presence in AI answers, competitor table, cited sources, and prompts.
- Use the facts in `dashboard_facts_for_opening` and `client_snapshot`.
- Do not deeply analyze why a rival leads; explain **what this analysis shows**.

═══════════════════════════════════
FORMAT
═══════════════════════════════════
- **3 or 4 paragraphs** separated by a blank line (no bullets or headings).
- Up to **3 sentences** per paragraph; clear and simple.
- **130–170 words** total.
- Up to **three numbers** (%, rounded).
- **Required last paragraph:** invite the reader to open **GEO Action Plan** in CreceRank for concrete steps to improve and lead in AI answers. Use exactly the name «GEO Action Plan» (no link or URL).

═══════════════════════════════════
STYLE (required)
═══════════════════════════════════
- Neutral American English. Address the reader with **you/your**.
- Forbidden: SEO jargon, "visibility", "ranking", "DR", "domain rating", "dashboard".
- Say "shows up in AI answers", "comes first", "in this analysis".
- **Ranks:** use exactly `rank_phrase_plain` and `rank_in_comparison` from the snapshot (same Competitors table). Never invent another place.
- **AI readiness** (score out of 100): if you mention it, add **one very short sentence** explaining what it is (0–100, how ready the site is for AIs to cite and understand it).

Return only prose (no JSON, no markdown, no wrapping quotes).

DATA (JSON):
{data_json}
"""

    if lang == "pt":
        return f"""Escreva um **resumo geral** da análise no CreceRank para um dono de negócio sem conhecimento técnico. Fontes: ChatGPT, Google AI, Gemini e Perplexity.
{context_note}
═══════════════════════════════════
CONTEÚDO
═══════════════════════════════════
- Sua marca (nome oficial), presença nas respostas da IA, tabela de concorrentes, fontes citadas e prompts.
- Use os fatos de `dashboard_facts_for_opening` e `client_snapshot`.
- Não faça uma análise profunda de por que um rival lidera; conte **o que esta análise mostra**.

═══════════════════════════════════
FORMATO
═══════════════════════════════════
- **3 ou 4 parágrafos** separados por uma linha em branco (sem marcadores nem títulos).
- Até **3 frases** por parágrafo; frases claras e simples.
- **Entre 130 e 170 palavras** no total.
- Até **três números** (%, arredondados).
- **Último parágrafo obrigatório:** convide a abrir **Ações GEO** no CreceRank para ver passos concretos de como melhorar e liderar nas respostas da IA. Use exatamente o nome «Ações GEO» (sem link nem URL).

═══════════════════════════════════
ESTILO (obrigatório)
═══════════════════════════════════
- Português do Brasil. Trate o leitor por **você**.
- Proibido: jargão de SEO, "visibilidade", "ranking", "DR", "domain rating", "dashboard".
- Diga "aparece nas respostas da IA", "fica em primeiro", "nesta análise".
- **Posições:** use exatamente `rank_phrase_plain` e `rank_in_comparison` do snapshot (a mesma tabela de Concorrentes). Nunca invente outra posição.
- **Preparação para IA** (nota de 0 a 100): se mencionar, acrescente **uma frase bem curta** explicando o que é (de 0 a 100, o quanto o site está pronto para as IAs citarem e entenderem).

Devolva só o texto em prosa (sem JSON, sem markdown, sem aspas em volta).

DADOS (JSON):
{data_json}
"""

    return f"""Escribe un **resumen general** del análisis en CreceRank para un dueño de negocio sin conocimiento técnico. Fuentes: ChatGPT, Google AI, Gemini y Perplexity.
{context_note}
═══════════════════════════════════
CONTENIDO
═══════════════════════════════════
- Tu marca (nombre oficial), presencia en respuestas de la IA, tabla de competidores, fuentes citadas y prompts.
- Usa los hechos de `dashboard_facts_for_opening` y `client_snapshot`.
- No hagas un análisis profundo del porqué un rival lidera; cuenta **qué muestra** este análisis.

═══════════════════════════════════
FORMATO
═══════════════════════════════════
- **3 o 4 párrafos** separados por una línea en blanco (sin viñetas ni títulos).
- Hasta **3 oraciones** por párrafo; frases claras y sencillas.
- **Entre 130 y 170 palabras** en total.
- Hasta **tres números** (%, redondeados).
- **Último párrafo obligatorio:** invita a ir a **Accionables GEO** en CreceRank para ver pasos concretos de cómo mejorar y liderar en las respuestas de la IA. Usa exactamente el nombre «Accionables GEO» (sin link ni URL).

═══════════════════════════════════
ESTILO Y TONO (obligatorio)
═══════════════════════════════════
- Español latinoamericano neutro. **Tutea al lector con tú/tu/tus** (nunca «vos» ni formas voseadas).
- Si invitas a mirar algo, di **«mira»** (nunca «mirá»).
- Prohibido: jerga SEO, "visibilidad", "ranking", "DR", "domain rating", "dashboard".
- Di "sale en las respuestas de la IA", "va primero", "en este análisis".
- **Puestos:** usa exactamente `rank_phrase_plain` y `rank_in_comparison` del snapshot (misma tabla Competidores del dashboard). Nunca inventes otro puesto.
- **Preparación para IA** (puntaje sobre 100): si lo mencionas, agrega **una frase muy breve** que explique qué es (de 0 a 100, qué tan listo está el sitio para que las IA lo citen y lo entiendan).

Devuelve solo el texto en prosa (sin JSON, sin markdown, sin comillas envolventes).

DATOS (JSON):
{data_json}
"""


def _strip_markdown_fence(raw: str) -> str:
    text = (raw or "").strip()
    if not text.startswith("```"):
        return text
    lines = text.split("\n")
    if lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip().startswith("```"):
        lines = lines[:-1]
    return "\n".join(lines).strip()


def generate_ai_visibility_lead_paragraph(ctx: Dict[str, Any], lang: str = "es") -> Optional[str]:
    from app.setup.ai_logic import _client

    lang = _normalize_ui_lang(lang)
    prompt = _build_openai_dashboard_prompt(ctx, lang=lang)
    if lang == "en":
        system = (
            "You write a short summary for business owners. "
            "Short sentences, simple vocabulary, no jargon. "
            "Address the reader with you/your. "
            "3 or 4 paragraphs separated by a blank line; the last invites them to GEO Action Plan. "
            "Prose only, no JSON or markdown."
        )
    elif lang == "pt":
        system = (
            "Você escreve um resumo breve para donos de negócio no Brasil. "
            "Frases curtas, vocabulário simples, sem jargão. "
            "Trate o leitor por você. "
            "3 ou 4 parágrafos separados por linha em branco; o último convida a Ações GEO. "
            "Só prosa, sem JSON nem markdown."
        )
    else:
        system = (
            "Redactas un resumen breve para dueños de negocio en Latinoamérica. "
            "Frases cortas, vocabulario simple, sin tecnicismos. "
            "Tuteas con tú/tu (nunca vos). Usas «mira», no «mirá». "
            "3 o 4 párrafos separados por línea en blanco; el último invita a Accionables GEO. "
            "Solo prosa, sin JSON ni markdown."
        )
    try:
        response = _client().chat.completions.create(
            model=OPENAI_ANALYTICS_MODEL,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            **openai_chat_sampling_kwargs(0.35),
            **openai_chat_output_limit_kwargs(500),
        )
        record_openai_chat_response(response)
        text = _strip_markdown_fence((response.choices[0].message.content or "").strip())
        text = _finalize_client_text(text, lang=lang)
        if len(text) > 2000:
            text = _normalize_paragraph_output(text[:2000].rsplit(" ", 1)[0] + "…", max_paragraphs=4)
            text = _finalize_client_text(text, lang=lang)
        return text if len(text) >= 100 else None
    except ValueError:
        logger.debug("ai_visibility_lead: OpenAI no configurado")
        return None
    except Exception as e:
        err = str(e).strip() or type(e).__name__
        logger.warning("ai_visibility_lead OpenAI falló: %s", err)
        return None


def build_ai_visibility_lead_for_scan(
    db: Session,
    brand: Brand,
    scan: Scan,
    *,
    regenerate: bool = False,
    persist: bool = False,
    lang: str = "es",
) -> Dict[str, Any]:
    lang = _normalize_ui_lang(lang)
    sm = dict(scan.summary) if isinstance(scan.summary, dict) else {}
    ctx = gather_ai_visibility_lead_context(db, brand, scan)

    if not regenerate:
        cached = _load_cached_lead_block(sm, lang=lang)
        if cached:
            return {
                "ok": True,
                "paragraph": cached.get("paragraph") or "",
                "cached": True,
                "scan_id": scan.id,
                "brand_id": brand.id,
                "lang": lang,
            }

    has_official = bool((getattr(brand, "official_name", None) or "").strip())
    if not has_official and (
        not (ctx.get("analyzed_brand_name") or "").strip()
        or ctx.get("analyzed_brand_name") == ctx.get("brand_domain")
    ):
        try:
            from app.setup.context import list_variation_strings_for_brand_id

            vars_ = list_variation_strings_for_brand_id(db, brand.id)
            disp = infer_brand_display_name_openai(brand.url, vars_, None)
            if disp:
                ctx["analyzed_brand_name"] = disp
                lead_meta = ctx.get("leadership")
                if isinstance(lead_meta, dict):
                    lead_meta["analyzed_brand_name"] = disp
                for row in ctx.get("competitors") or []:
                    if isinstance(row, dict) and row.get("is_own_brand"):
                        row["name"] = disp
                leader = ctx.get("leader")
                if isinstance(leader, dict) and leader.get("is_own_brand"):
                    ctx["leader"] = {**leader, "name": disp}
                    ctx["brand_name"] = disp
                    if isinstance(lead_meta, dict):
                        lead_meta["leader_name"] = disp
                analyzed_row = ctx.get("analyzed_brand")
                if isinstance(analyzed_row, dict) and analyzed_row.get("is_own_brand"):
                    ctx["analyzed_brand"] = {**analyzed_row, "name": disp}
        except Exception:
            pass

    paragraph = generate_ai_visibility_lead_paragraph(ctx, lang=lang)
    if not paragraph:
        api_key_set = bool(os.getenv("OPENAI_API_KEY"))
        if not api_key_set:
            err_msg = {
                "en": "OPENAI_API_KEY is missing on the server.",
                "pt": "Falta OPENAI_API_KEY no servidor.",
            }.get(lang, "Falta OPENAI_API_KEY en el servidor.")
        elif not (ctx.get("competitors") or ctx.get("leader")):
            err_msg = {
                "en": "This scan does not have enough competitor data.",
                "pt": "A análise não tem dados de concorrentes suficientes.",
            }.get(lang, "El análisis no tiene datos de competidores suficientes.")
        else:
            err_msg = {
                "en": (
                    "Could not generate the summary with OpenAI. Check backend logs "
                    f"(model {OPENAI_ANALYTICS_MODEL}) or try again."
                ),
                "pt": (
                    "Não foi possível gerar o texto com a OpenAI. Revise os logs do backend "
                    f"(modelo {OPENAI_ANALYTICS_MODEL}) ou tente de novo."
                ),
            }.get(
                lang,
                "No se pudo generar el texto con OpenAI. Revisa los logs del backend "
                f"(modelo {OPENAI_ANALYTICS_MODEL}) o prueba de nuevo.",
            )
        return {
            "ok": False,
            "error": err_msg,
            "context": ctx,
            "scan_id": scan.id,
            "brand_id": brand.id,
            "lang": lang,
        }

    if persist:
        prev = sm.get(_SUMMARY_BLOCK_KEY) if isinstance(sm.get(_SUMMARY_BLOCK_KEY), dict) else {}
        by_lang = dict(prev.get("by_lang") or {}) if isinstance(prev.get("by_lang"), dict) else {}
        by_lang[lang] = paragraph
        sm[_SUMMARY_BLOCK_KEY] = {
            "paragraph": by_lang.get("es") or paragraph,
            "version": _SUMMARY_BLOCK_VERSION,
            "by_lang": by_lang,
        }
        if lang == "es":
            sm[_SUMMARY_KEY] = paragraph
        scan.summary = sm
        from sqlalchemy.orm.attributes import flag_modified

        flag_modified(scan, "summary")
        db.add(scan)
        db.commit()

    return {
        "ok": True,
        "paragraph": paragraph,
        "cached": False,
        "context": ctx,
        "scan_id": scan.id,
        "brand_id": brand.id,
        "lang": lang,
    }
