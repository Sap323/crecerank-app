"""Detección de brechas (reglas, sin LLM) con priority_rank 1–11."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from app.dashboard.autopilot.config import (
    AUTHORITY_CHECK_IDS,
    TECHNICAL_FIX_CHECK_IDS,
    noise_floor_visibility_pp,
    priority_rank_for,
)
from app.dashboard.autopilot.fingerprint import project_fingerprint
from app.dashboard.autopilot.scoring import (
    confidence_factor,
    gap_factor,
    intention_factor,
    reach_factor,
    score_project,
)
from app.dashboard.geo_digest_competitors import prompt_wins_for_competitor


def _checks_from_geo_cache(cache: Any) -> List[Dict[str, Any]]:
    if not isinstance(cache, dict):
        return []
    raw = cache.get("checks")
    if not isinstance(raw, list):
        return []
    return [c for c in raw if isinstance(c, dict)]


def _with_priority(cand: Dict[str, Any]) -> Dict[str, Any]:
    ptype = str(cand.get("type") or "")
    rank = priority_rank_for(ptype)
    cand["priority_rank"] = rank
    breakdown = dict(cand.get("score_breakdown") or {})
    breakdown["priority_rank"] = rank
    cand["score_breakdown"] = breakdown
    return cand


def detect_technical_candidates(
    *,
    brand_url: str,
    geo_cache: Any,
    brand_names: Sequence[str] = (),
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for check in _checks_from_geo_cache(geo_cache):
        cid = str(check.get("id") or "").strip()
        if cid not in TECHNICAL_FIX_CHECK_IDS:
            continue
        status = str(check.get("status") or "").strip().lower()
        if status not in ("fail", "warn"):
            continue
        title = str(check.get("title") or cid).strip()[:280]
        summary = str(check.get("summary") or check.get("detail") or "").strip()
        scored = score_project(
            project_type="technical_fix",
            intention=2.0,
            gap=0.8 if status == "fail" else 0.5,
            reach=1.0,
            confidence=confidence_factor(2),
        )
        out.append(
            _with_priority(
                {
                    "type": "technical_fix",
                    "title": title,
                    "why_now": summary[:500] or f"Check técnico {cid} en estado {status}.",
                    "fingerprint": project_fingerprint("technical_fix", target=brand_url, check_id=cid),
                    "source_check_id": cid,
                    "evidence": {
                        "check_id": cid,
                        "status": status,
                        "summary": summary[:800],
                        "brand_url": brand_url,
                    },
                    "score": scored["score"],
                    "score_breakdown": scored["score_breakdown"],
                }
            )
        )
    return out


def detect_authority_candidates(
    *,
    brand_url: str,
    credibility_items: Sequence[Dict[str, Any]] = (),
    geo_cache: Any = None,
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    seen: set[str] = set()

    def _add(cid: str, title: str, why: str, status: str = "fail") -> None:
        key = cid.lower()
        if key in seen:
            return
        seen.add(key)
        scored = score_project(
            project_type="authority_fix",
            intention=2.0,
            gap=0.7 if status == "fail" else 0.4,
            reach=0.9,
            confidence=confidence_factor(2),
        )
        out.append(
            _with_priority(
                {
                    "type": "authority_fix",
                    "title": title[:280],
                    "why_now": why[:500],
                    "fingerprint": project_fingerprint("authority_fix", target=brand_url, check_id=cid),
                    "source_check_id": cid,
                    "evidence": {"check_id": cid, "status": status, "brand_url": brand_url},
                    "score": scored["score"],
                    "score_breakdown": scored["score_breakdown"],
                }
            )
        )

    for item in credibility_items or []:
        if not isinstance(item, dict):
            continue
        # Solo si realmente falta (ok/done falsos).
        if item.get("ok") or item.get("done") or item.get("present"):
            continue
        cid = str(item.get("id") or item.get("check_id") or item.get("title") or "credibility").strip()
        title = str(item.get("title") or item.get("label") or cid).strip()
        why = str(item.get("summary") or item.get("detail") or item.get("why") or "Falta señal de autoridad en el sitio.").strip()
        _add(cid, title, why)

    for check in _checks_from_geo_cache(geo_cache):
        cid = str(check.get("id") or "").strip().lower()
        if cid not in AUTHORITY_CHECK_IDS and "about" not in cid and "author" not in cid:
            continue
        status = str(check.get("status") or "").strip().lower()
        if status not in ("fail", "warn"):
            continue
        _add(
            cid,
            str(check.get("title") or cid),
            str(check.get("summary") or check.get("detail") or ""),
            status,
        )
    return out


def detect_entity_fix_candidates(
    *,
    brand_url: str,
    brand_names: Sequence[str],
    country: str = "",
    competitors: Sequence[Dict[str, Any]] = (),
) -> List[Dict[str, Any]]:
    """Señal ligera: si hay competidores fuertes y poco nombre oficial, proponer ficha de entidad."""
    official = next((str(n).strip() for n in brand_names if n), "")
    if not official:
        return []
    # Heurística: muchos competidores en summary y sin official_name fuerte → entity hygiene.
    if len([c for c in (competitors or []) if isinstance(c, dict)]) < 2:
        return []
    scored = score_project(
        project_type="entity_fix",
        intention=3.0,
        gap=0.6,
        reach=1.0,
        confidence=confidence_factor(1),
    )
    return [
        _with_priority(
            {
                "type": "entity_fix",
                "title": f"Alinear cómo las IA nombran a {official}",
                "why_now": (
                    f"Hay varios competidores en las respuestas. Conviene fijar nombre, país"
                    f"{f' ({country})' if country else ''} y hechos de {official} para que no los confundan."
                ),
                "fingerprint": project_fingerprint("entity_fix", target=brand_url, check_id="entity_card"),
                "evidence": {
                    "brand_name": official,
                    "country": country,
                    "competitor_count": len(competitors or []),
                },
                "score": scored["score"],
                "score_breakdown": scored["score_breakdown"],
            }
        )
    ]


def detect_external_content_candidates(
    *,
    brand_name: str,
    country: str = "",
) -> List[Dict[str, Any]]:
    scored = score_project(
        project_type="external_content",
        intention=2.0,
        gap=0.5,
        reach=0.6,
        confidence=confidence_factor(1),
    )
    label = f"Guion corto para redes de {brand_name}" if brand_name else "Guion corto para redes"
    return [
        _with_priority(
            {
                "type": "external_content",
                "title": label[:280],
                "why_now": (
                    f"Contenido fuera del sitio{f' ({country})' if country else ''} "
                    "para reforzar menciones sin publicar en el dominio todavía."
                ),
                "fingerprint": project_fingerprint(
                    "external_content", target=brand_name or "brand", check_id="video_script"
                ),
                "evidence": {"channel": "social_video", "country": country},
                "score": scored["score"],
                "score_breakdown": scored["score_breakdown"],
            }
        )
    ]


def detect_faq_candidates(
    *,
    brand_url: str,
    prompt_labels: Dict[str, str],
    brand_visibility_by_prompt: Dict[str, float],
    brand_names: Sequence[str] = (),
) -> List[Dict[str, Any]]:
    """Prompts con baja visibilidad → bloque FAQ + schema."""
    out: List[Dict[str, Any]] = []
    ranked = sorted(
        ((pid, float(v)) for pid, v in (brand_visibility_by_prompt or {}).items()),
        key=lambda x: x[1],
    )
    for pid, vis in ranked[:3]:
        if vis >= 40:
            continue
        text = str(prompt_labels.get(pid) or "").strip()
        if len(text) < 12:
            continue
        intention = intention_factor(text, brand_names)
        scored = score_project(
            project_type="faq_block",
            intention=intention,
            gap=max(0.2, (40.0 - vis) / 100.0),
            reach=0.8,
            confidence=confidence_factor(2),
        )
        out.append(
            _with_priority(
                {
                    "type": "faq_block",
                    "title": f"FAQ para: {text[:80]}",
                    "why_now": f"Visibilidad {vis:.0f}% en este prompt. Un FAQ con schema ayuda a que te citen.",
                    "fingerprint": project_fingerprint("faq_block", target=brand_url, prompt_ids=[pid]),
                    "evidence": {"prompt_ids": [pid], "prompt_text": text[:300], "visibility_pct": vis},
                    "score": scored["score"],
                    "score_breakdown": scored["score_breakdown"],
                }
            )
        )
    return out


def detect_content_refresh_candidates(
    *,
    brand_url: str,
    own_cited_pages: Sequence[Dict[str, Any]] = (),
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for page in own_cited_pages or []:
        if not isinstance(page, dict):
            continue
        url = str(page.get("url") or page.get("target_url") or "").strip()
        if not url:
            continue
        stale = page.get("stale") or page.get("outdated") or page.get("lost_citations")
        if not stale and not page.get("force"):
            # Sin señal explícita de vejez, solo si cite_count bajó
            if not page.get("citation_drop"):
                continue
        title = str(page.get("title") or url).strip()[:280]
        scored = score_project(
            project_type="content_refresh",
            intention=2.0,
            gap=0.55,
            reach=0.85,
            confidence=confidence_factor(2),
        )
        out.append(
            _with_priority(
                {
                    "type": "content_refresh",
                    "title": f"Actualizar: {title}",
                    "why_now": str(page.get("why") or "Página propia citada que conviene refrescar.").strip()[:500],
                    "fingerprint": project_fingerprint("content_refresh", target=url),
                    "listado_url": url[:1024],
                    "evidence": {"url": url, "page": page},
                    "score": scored["score"],
                    "score_breakdown": scored["score_breakdown"],
                }
            )
        )
    return out


def _content_priority_rank(row: Dict[str, Any]) -> int:
    try:
        return int(row.get("content_priority") or 99)
    except (TypeError, ValueError):
        return 99


def detect_new_page_candidates(
    *,
    brand_url: str,
    ideas: Sequence[Dict[str, Any]] = (),
    brand_names: Sequence[str] = (),
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    ranked_ideas = sorted(
        [idea for idea in (ideas or []) if isinstance(idea, dict)],
        key=lambda idea: (
            0 if str(idea.get("type") or "") != "Ya cubierto" else 1,
            _content_priority_rank(idea),
            str(idea.get("title") or "").lower(),
        ),
    )
    for idea in ranked_ideas[:6]:
        if str(idea.get("type") or "") == "Ya cubierto":
            continue
        title = str(idea.get("title") or idea.get("headline") or idea.get("keyword") or "").strip()
        if not title:
            continue
        keyword = str(idea.get("keyword") or title).strip()
        cprio = _content_priority_rank(idea)
        intention = intention_factor(keyword, brand_names)
        # Prioridad de contenido: mediciones propias primero, rankings al final.
        gap = max(0.35, 0.9 - (min(cprio, 8) - 1) * 0.07)
        scored = score_project(
            project_type="new_page",
            intention=intention,
            gap=gap,
            reach=0.9,
            confidence=confidence_factor(1),
        )
        why = str(
            idea.get("why")
            or idea.get("content_priority_label")
            or idea.get("page_type")
            or "Hueco de contenido frente a lo que mides."
        ).strip()
        out.append(
            _with_priority(
                {
                    "type": "new_page",
                    "title": title[:280],
                    "why_now": why[:500],
                    "fingerprint": project_fingerprint("new_page", target=brand_url, check_id=keyword.lower()[:80]),
                    "evidence": {
                        "keyword": keyword,
                        "content_priority": cprio,
                        "content_kind": idea.get("content_kind"),
                        "content_priority_label": idea.get("content_priority_label"),
                        "idea": {
                            k: idea.get(k)
                            for k in (
                                "title",
                                "keyword",
                                "page_type",
                                "type",
                                "content_kind",
                                "content_priority",
                                "content_priority_label",
                            )
                        },
                    },
                    "score": scored["score"],
                    "score_breakdown": scored["score_breakdown"],
                }
            )
        )
    return out


def detect_own_data_candidates(
    *,
    brand_url: str,
    own_data_rows: Sequence[Dict[str, Any]] = (),
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    ranked = sorted(
        [row for row in (own_data_rows or []) if isinstance(row, dict)],
        key=lambda row: (_content_priority_rank(row), str(row.get("title") or "").lower()),
    )
    for row in ranked[:5]:
        title = str(row.get("title") or "").strip()
        if not title:
            continue
        rid = str(row.get("id") or title).strip()
        cprio = _content_priority_rank(row)
        gap = max(0.4, 0.95 - (min(cprio, 8) - 1) * 0.08)
        scored = score_project(
            project_type="own_data",
            intention=3.0,
            gap=gap,
            reach=0.8,
            confidence=confidence_factor(1),
        )
        label = str(row.get("content_priority_label") or "")
        why = str(row.get("why") or "Necesita cifras que solo la marca tiene.").strip()
        if label:
            why = f"{label}. {why}"
        out.append(
            _with_priority(
                {
                    "type": "own_data",
                    "title": title[:280],
                    "why_now": why[:500],
                    "fingerprint": project_fingerprint("own_data", target=brand_url, check_id=rid.lower()[:80]),
                    "evidence": {
                        "own_data": row,
                        "needs": row.get("needs") or [],
                        "content_priority": cprio,
                        "content_kind": row.get("content_kind"),
                    },
                    "score": scored["score"],
                    "score_breakdown": scored["score_breakdown"],
                }
            )
        )
    return out


def detect_ugc_comment_candidates(
    *,
    brand_url: str,
    ugc_rows: Sequence[Dict[str, Any]] = (),
) -> List[Dict[str, Any]]:
    """Comentar en RRSS/UGC que ya citan las IA (Reddit, LinkedIn, etc.)."""
    out: List[Dict[str, Any]] = []
    for row in (ugc_rows or [])[:6]:
        if not isinstance(row, dict):
            continue
        url = str(row.get("url") or "").strip()
        if not url:
            continue
        channel = str(row.get("channel") or "red").strip().lower() or "red"
        title = str(row.get("title") or url).strip()[:200]
        scored = score_project(
            project_type="ugc_comment",
            intention=2.5,
            gap=0.7,
            reach=0.85,
            confidence=confidence_factor(2 if row.get("comment") else 1),
        )
        out.append(
            _with_priority(
                {
                    "type": "ugc_comment",
                    "title": f"Comentar en {channel}: {title}"[:280],
                    "why_now": str(
                        row.get("why")
                        or f"Fuente {channel} citada por IA. Un comentario útil refuerza entidad."
                    ).strip()[:500],
                    "fingerprint": project_fingerprint(
                        "ugc_comment", target=brand_url, check_id=url.lower()[:120]
                    ),
                    "listado_url": url[:1024],
                    "evidence": {
                        "ugc": row,
                        "channel": channel,
                        "url": url,
                        "suggested_comment": row.get("comment") or "",
                    },
                    "score": scored["score"],
                    "score_breakdown": scored["score_breakdown"],
                }
            )
        )
    return out


def detect_social_text_candidates(
    *,
    brand_url: str,
    brand_name: str,
    social_rows: Sequence[Dict[str, Any]] = (),
) -> List[Dict[str, Any]]:
    """Contenido de texto para LinkedIn/Reddit (no el sitio)."""
    out: List[Dict[str, Any]] = []
    for row in (social_rows or [])[:4]:
        if not isinstance(row, dict):
            continue
        title = str(row.get("title") or "").strip()
        if not title:
            continue
        channel = str(row.get("channel") or "redes").strip().lower()
        rid = str(row.get("id") or title).strip()
        scored = score_project(
            project_type="social_text",
            intention=2.2,
            gap=0.55,
            reach=0.75,
            confidence=confidence_factor(1),
        )
        out.append(
            _with_priority(
                {
                    "type": "social_text",
                    "title": title[:280],
                    "why_now": str(
                        row.get("why")
                        or f"Texto para {channel} de {brand_name or 'la marca'}."
                    ).strip()[:500],
                    "fingerprint": project_fingerprint(
                        "social_text", target=brand_url or brand_name or "brand", check_id=rid.lower()[:80]
                    ),
                    "evidence": {
                        "social": row,
                        "channel": channel,
                        "angle": row.get("angle") or "",
                    },
                    "score": scored["score"],
                    "score_breakdown": scored["score_breakdown"],
                }
            )
        )
    return out


def detect_directory_candidates(
    *,
    directory_items: Sequence[Dict[str, Any]],
    brand_names: Sequence[str] = (),
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for item in directory_items or []:
        if not isinstance(item, dict):
            continue
        payload = item.get("payload") if isinstance(item.get("payload"), dict) else item
        listed = payload.get("listed")
        # listados citados del camino: sin campo listed → tratar como oportunidad
        if listed is True:
            continue
        if listed is None and not (payload.get("url") or payload.get("host") or item.get("url") or item.get("host")):
            continue
        host = str(
            payload.get("host") or payload.get("domain") or item.get("host") or ""
        ).strip().lower()
        url = str(payload.get("url") or item.get("url") or payload.get("signup_url") or "").strip()
        if not host and url:
            try:
                from urllib.parse import urlparse

                host = (urlparse(url).netloc or "").lower().split(":")[0]
                if host.startswith("www."):
                    host = host[4:]
            except Exception:
                host = ""
        if not host:
            continue
        name = str(payload.get("name") or item.get("label") or item.get("title") or host).strip()
        cites = int(payload.get("citation_count") or payload.get("cites") or item.get("cites") or 0)
        gap = min(1.0, 0.4 + 0.1 * min(cites, 6))
        scored = score_project(
            project_type="third_party_listing",
            intention=2.0,
            gap=gap,
            reach=0.7,
            confidence=confidence_factor(2 if cites >= 2 else 1),
        )
        target_url = url or f"https://{host}"
        out.append(
            _with_priority(
                {
                    "type": "third_party_listing",
                    "title": f"Aparecer en {name}",
                    "why_now": (
                        f"Las IAs citan {host} en tus prompts y tu marca no figura ahí."
                        if cites
                        else f"Listado {name} relevante donde aún no estás."
                    ),
                    "fingerprint": project_fingerprint("third_party_listing", target=host),
                    "listado_url": target_url[:1024],
                    "evidence": {
                        "host": host,
                        "name": name,
                        "url": target_url,
                        "citation_count": cites,
                        "listed": False,
                    },
                    "score": scored["score"],
                    "score_breakdown": scored["score_breakdown"],
                }
            )
        )
    return out


def detect_competitor_gap_as_faq_or_insight(
    *,
    competitors: Sequence[Dict[str, Any]],
    competitors_by_prompt: Dict[str, Any],
    brand_visibility_by_prompt: Dict[str, float],
    prompt_labels: Dict[str, str],
    brand_names: Sequence[str] = (),
    providers: Sequence[str] = (),
    scan_count: int = 1,
) -> List[Dict[str, Any]]:
    """Brechas de competidor → faq_block en lugar de insight suelto."""
    out: List[Dict[str, Any]] = []
    conf = confidence_factor(scan_count)
    reach = reach_factor(providers)
    for comp in competitors or []:
        if not isinstance(comp, dict) or comp.get("is_own_brand"):
            continue
        name = str(comp.get("name") or comp.get("brand") or "").strip()
        if not name:
            continue
        wins = prompt_wins_for_competitor(
            comp,
            competitors_by_prompt=competitors_by_prompt,
            brand_visibility_by_prompt=brand_visibility_by_prompt,
            prompt_labels=prompt_labels,
            limit=3,
        )
        for win in wins:
            pid = str(win.get("prompt_id") or "")
            if not pid:
                continue
            prompt_text = str(win.get("prompt") or prompt_labels.get(pid) or "")
            bv = win.get("brand_visibility_pct")
            cv = win.get("competitor_visibility_pct")
            gap = gap_factor(brand_visibility=bv, competitor_visibility=cv)
            if gap <= 0:
                continue
            scored = score_project(
                project_type="faq_block",
                intention=intention_factor(prompt_text, brand_names),
                gap=gap,
                reach=reach,
                confidence=conf,
            )
            out.append(
                _with_priority(
                    {
                        "type": "faq_block",
                        "title": f"Responder mejor que {name}",
                        "why_now": (
                            f"En «{prompt_text[:120]}», la IA nombra a {name} "
                            f"({float(cv or 0):.0f}%) más que a tu marca ({float(bv or 0):.0f}%)."
                        ),
                        "fingerprint": project_fingerprint("faq_block", target=name.lower(), prompt_ids=[pid]),
                        "evidence": {
                            "prompt_ids": [pid],
                            "prompt_text": prompt_text[:300],
                            "competitor": name,
                            "brand_visibility_pct": bv,
                            "competitor_visibility_pct": cv,
                            "providers": list(providers or []),
                        },
                        "score": scored["score"],
                        "score_breakdown": scored["score_breakdown"],
                    }
                )
            )
    return out


def detect_visibility_drop_candidate(
    *,
    visibility_history: Sequence[Optional[float]],
    brand_url: str,
) -> Optional[Dict[str, Any]]:
    vals = [float(v) for v in visibility_history if v is not None]
    if len(vals) < 3:
        return None
    older, mid, newer = vals[-3], vals[-2], vals[-1]
    floor = noise_floor_visibility_pp()
    drop1, drop2, total = older - mid, mid - newer, older - newer
    if drop1 < floor * 0.5 or drop2 < floor * 0.5 or total < floor:
        return None
    scored = score_project(
        project_type="content_refresh",
        intention=2.0,
        gap=min(1.0, total / 100.0),
        reach=0.8,
        confidence=confidence_factor(3),
    )
    return _with_priority(
        {
            "type": "content_refresh",
            "title": "Recuperar visibilidad perdida",
            "why_now": (
                f"La visibilidad bajó de {older:.1f}% a {newer:.1f}% en los últimos análisis "
                f"(piso de ruido {floor:.1f} pp)."
            ),
            "fingerprint": project_fingerprint("content_refresh", target=brand_url, check_id="visibility_drop"),
            "evidence": {
                "visibility_history": vals[-5:],
                "drop_pp": round(total, 2),
                "noise_floor_pp": floor,
            },
            "score": scored["score"],
            "score_breakdown": scored["score_breakdown"],
        }
    )


def collect_raw_candidates(
    *,
    brand_url: str,
    brand_names: Sequence[str],
    geo_cache: Any,
    competitors: Sequence[Dict[str, Any]],
    competitors_by_prompt: Dict[str, Any],
    brand_visibility_by_prompt: Dict[str, float],
    prompt_labels: Dict[str, str],
    providers: Sequence[str],
    directory_items: Sequence[Dict[str, Any]],
    visibility_history: Sequence[Optional[float]],
    scan_count: int = 1,
    credibility_items: Sequence[Dict[str, Any]] = (),
    ideas: Sequence[Dict[str, Any]] = (),
    own_data_rows: Sequence[Dict[str, Any]] = (),
    ugc_rows: Sequence[Dict[str, Any]] = (),
    social_rows: Sequence[Dict[str, Any]] = (),
    own_cited_pages: Sequence[Dict[str, Any]] = (),
    country: str = "",
    include_external_content: bool = True,
) -> List[Dict[str, Any]]:
    brand_name = next((str(n) for n in brand_names if n), "")
    raw: List[Dict[str, Any]] = []
    raw.extend(detect_directory_candidates(directory_items=directory_items, brand_names=brand_names))
    raw.extend(
        detect_authority_candidates(
            brand_url=brand_url, credibility_items=credibility_items, geo_cache=geo_cache
        )
    )
    raw.extend(
        detect_entity_fix_candidates(
            brand_url=brand_url,
            brand_names=brand_names,
            country=country,
            competitors=competitors,
        )
    )
    if include_external_content and brand_name:
        raw.extend(detect_external_content_candidates(brand_name=brand_name, country=country))
    raw.extend(detect_ugc_comment_candidates(brand_url=brand_url, ugc_rows=ugc_rows))
    raw.extend(
        detect_social_text_candidates(
            brand_url=brand_url, brand_name=brand_name, social_rows=social_rows
        )
    )
    raw.extend(
        detect_technical_candidates(brand_url=brand_url, geo_cache=geo_cache, brand_names=brand_names)
    )
    raw.extend(
        detect_faq_candidates(
            brand_url=brand_url,
            prompt_labels=prompt_labels,
            brand_visibility_by_prompt=brand_visibility_by_prompt,
            brand_names=brand_names,
        )
    )
    raw.extend(
        detect_competitor_gap_as_faq_or_insight(
            competitors=competitors,
            competitors_by_prompt=competitors_by_prompt,
            brand_visibility_by_prompt=brand_visibility_by_prompt,
            prompt_labels=prompt_labels,
            brand_names=brand_names,
            providers=providers,
            scan_count=scan_count,
        )
    )
    raw.extend(
        detect_content_refresh_candidates(brand_url=brand_url, own_cited_pages=own_cited_pages)
    )
    drop = detect_visibility_drop_candidate(
        visibility_history=visibility_history, brand_url=brand_url
    )
    if drop:
        raw.append(drop)
    raw.extend(detect_new_page_candidates(brand_url=brand_url, ideas=ideas, brand_names=brand_names))
    raw.extend(detect_own_data_candidates(brand_url=brand_url, own_data_rows=own_data_rows))
    return raw


def sort_candidates(cands: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """priority_rank ASC, luego score DESC."""
    return sorted(
        list(cands),
        key=lambda c: (
            int(c.get("priority_rank") or priority_rank_for(str(c.get("type") or ""))),
            -float(c.get("score") or 0),
        ),
    )
