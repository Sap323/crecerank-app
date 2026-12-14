"""
Playbook GEO adaptativo — Fase 1.

Resuelve el programa 6 meses × 2 quincenas desde plantillas, checks GEO del scan
y plan de contenido cacheado.
"""
from __future__ import annotations

import json
import logging
import re
from copy import deepcopy
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from app.dashboard.geo_recommendations import enrich_stored_geo_cache
from app.dashboard.geo_playbook_adaptation import (
    BrandPlaybookContext,
    adapted_category_targets,
    build_brand_playbook_context,
    sort_checks_for_brand,
)

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[2]
_TEMPLATES_PATH = _REPO_ROOT / "playbooks" / "geo_playbook_templates.json"

_MENTION_CHECK_IDS = frozenset(
    {
        "reddit_brand_serp",
        "backlink_reddit",
        "linkedin_brand_serp",
        "wikipedia_brand_serp",
        "youtube_brand_serp",
        "clutch_brand_serp",
        "g2_brand_serp",
        "facebook_brand_serp",
        "instagram_brand_serp",
        "tiktok_brand_serp",
        "x_brand_serp",
    }
)

_STATUS_ORDER = {"fail": 0, "warn": 1, "pass": 2, "unknown": 3}

# Backlinks / SERP poco realistas para recomendar en el playbook.
_PLAYBOOK_EXCLUDED_CHECK_IDS = frozenset(
    {
        "backlink_wikipedia",
        "backlink_reddit",
        "wikipedia_brand_serp",
        "reddit_brand_serp",
        "youtube_fresh",
        # llms.txt aporta poco frente a acciones UGC; no priorizar en el programa.
        "llms_txt",
    }
)

_PLAYBOOK_ACTION_TITLES: Dict[str, str] = {
    "site_speed": "Mejorar velocidad del sitio",
    "robots_txt": "Configurar robots.txt",
    "sitemap_xml": "Publicar mapa del sitio (sitemap XML)",
    "llms_txt": "Publicar archivo llms.txt",
    "schema_markup": "Agregar schema markup (JSON-LD)",
    "faq_schema": "Agregar FAQs estructuradas (FAQPage)",
    "ga4": "Medir las visitas del sitio",
    "gsc": "Registrar el sitio en el buscador de Google",
    "bing_webmaster": "Registrar el sitio en el buscador de Microsoft",
    "h1_tag": "Corregir el H1 de la home",
    "ai_crawlers_access": "Desbloquear bots de IA en robots.txt",
    "vendor_directory_listings": "Aparecer en directorios del sector",
    "linkedin_brand_serp": "Mejorar presencia de marca en LinkedIn",
    "youtube_brand_serp": "Mejorar visibilidad en YouTube",
    "youtube_channel": "Vincular o optimizar canal de YouTube",
    "youtube_fresh": "Publicar contenido reciente en YouTube",
    "clutch_brand_serp": "Completar perfil en Clutch",
    "g2_brand_serp": "Completar perfil en G2",
    "content_placeholder_stats": "Agregar datos creíbles en la home (E-E-A-T)",
    "pricing_consistency": "Unificar precios y límites entre la home y precios",
    "homepage_proof": "Poner nombre de cliente en los testimonios de la home",
    "homepage_direct_answer": "Decir en la home qué ofrece y para quién",
}

_REALISTIC_MENTION_IDS = frozenset(
    {
        "vendor_directory_listings",
        "linkedin_brand_serp",
        "youtube_brand_serp",
        "youtube_channel",
        "clutch_brand_serp",
        "g2_brand_serp",
        "facebook_brand_serp",
        "instagram_brand_serp",
    }
)

_PLAYBOOK_TEXT_STRIP_RES = (
    re.compile(r"\s*(?:SERP|Búsqueda|Manual|Search):\s*site:[^\n]+", re.I),
    re.compile(
        r"site:youtube\.com(?:/watch)?(?:\s+\"[^\"]*\")?(?:\s+after:\d{4}-\d{2}-\d{2})?",
        re.I,
    ),
    re.compile(r"site:reddit\.com(?:\s+\"[^\"]*\")?(?:\s+after:\d{4}-\d{2}-\d{2})?", re.I),
    re.compile(
        r"site:[a-z0-9][a-z0-9.-]*(?:/[^\s,\"]*)?(?:\s+\"[^\"]*\")?(?:\s+after:\d{4}-\d{2}-\d{2})?",
        re.I,
    ),
    re.compile(r"\.com(?:/watch)?(?:\s+\"[^\"]*\")?", re.I),
    re.compile(r"\"[a-z0-9][a-z0-9.-]*\.[a-z]{2,}\"", re.I),
    re.compile(r"Hilo Reddit verificado\s*\([^)]*\)\.?", re.I),
    re.compile(r"Verified Reddit thread\s*\([^)]*\)\.?", re.I),
    re.compile(r"Google SERP\s*\([^)]+\)", re.I),
    re.compile(r"\(DataForSEO[^)]*\)", re.I),
    re.compile(r"DataForSEO[^,\n.;]*", re.I),
    re.compile(r"\bafter:\d{4}-\d{2}-\d{2}\b", re.I),
    re.compile(r"\(google\s*serp\)", re.I),
    re.compile(r"Reddit JSON[^,\n.;]*", re.I),
    re.compile(r"serp/google/organic/live/advanced[^\n.]*", re.I),
)

_YOUTUBE_FORMAT_TITLE_RE = re.compile(
    r"^(?:video nuevo|new youtube video)\s*:\s*.+$",
    re.I,
)

_CHANNEL_SUFFIX_RE = re.compile(
    r"\s*[—–-]\s*(youtube|reddit|social_media|linkedin|owned_blog|gmb)\s*\([^)]+\)\s*$",
    re.I,
)

# Máximo de piezas publicables por canal en todo el programa (12 quincenas).
_PROGRAM_MAX_CONTENT_PER_CHANNEL = 2
_FORTNIGHT_MIN_CONTENT = 1
_FORTNIGHT_MAX_CONTENT = 2
_CONTENT_CHANNELS: Tuple[str, ...] = ("reddit", "youtube", "linkedin", "gmb", "social_media")

_CONTENT_SLOT_BY_CHANNEL: Dict[str, str] = {
    "reddit": "reddit_post",
    "youtube": "youtube",
    "linkedin": "linkedin_article",
    "gmb": "gmb_post",
    "social_media": "social_carousel",
}

_REDDIT_PLAYBOOK_SLOT = "reddit_post"

_SYNTHETIC_CONTENT_DEFAULTS: Dict[str, Dict[str, str]] = {
    "reddit": {
        "format": "Comentar en hilo relevante del nicho",
        "title": "Participar en Reddit con valor",
        "subtitle": "Comentario útil alineado a un prompt de la marca.",
    },
    "youtube": {
        "format": "Video nuevo: tutorial paso a paso",
        "title": "Crear video en YouTube",
        "subtitle": "Responde la intención del prompt con pasos accionables.",
    },
    "linkedin": {
        "format": "Artículo de opinión o caso de éxito",
        "title": "Publicar artículo en LinkedIn",
        "subtitle": "Refuerza autoridad de marca con insight práctico.",
    },
    "gmb": {
        "format": "Post local con titular + CTA",
        "title": "Post en Google Business Profile",
        "subtitle": "Mantén la ficha activa con novedad local.",
    },
    "social_media": {
        "format": "Carrusel 1:1 (4–6 slides)",
        "title": "Carrusel en redes sociales",
        "subtitle": "Serie visual con un insight por slide.",
    },
}


def _empty_content_integrated() -> Dict[str, List[Any]]:
    return {ch: [] for ch in _CONTENT_CHANNELS}


def _spread_fortnight_indices(n_items: int, n_fortnights: int) -> List[int]:
    if n_items <= 0 or n_fortnights <= 0:
        return []
    if n_items == 1:
        return [0]
    return [round(i * (n_fortnights - 1) / (n_items - 1)) for i in range(n_items)]


def _synthetic_content_idea(channel: str, ordinal: int) -> Dict[str, Any]:
    defaults = _SYNTHETIC_CONTENT_DEFAULTS.get(channel, {})
    return {
        "order": 9000 + ordinal,
        "idea_id": f"synthetic_{channel}_{ordinal}",
        "channel": channel,
        "title": defaults.get("title", "Contenido sugerido"),
        "subtitle": defaults.get("subtitle", ""),
        "format": defaults.get("format", ""),
        "objective": defaults.get("subtitle", ""),
        "synthetic": True,
    }


def _strip_content_channel_suffix(text: Any) -> str:
    return _CHANNEL_SUFFIX_RE.sub("", str(text or "").strip()).strip()


def _sanitize_playbook_text(text: Any) -> str:
    raw = str(text or "").strip()
    if not raw:
        return ""
    out = raw
    for pat in _PLAYBOOK_TEXT_STRIP_RES:
        out = pat.sub(" ", out)
    out = re.sub(r"\s{2,}", " ", out).strip(" ·;,")
    if re.fullmatch(r"(site:[^\s]+|after:\d{4}-\d{2}-\d{2})", out, re.I):
        return ""
    return out.strip()


def _reddit_thread_key(idea: Dict[str, Any]) -> str:
    url = str(idea.get("thread_url") or "").strip()
    if not url:
        ev = idea.get("evidence")
        if isinstance(ev, list):
            for row in ev:
                if isinstance(row, dict) and row.get("result_url"):
                    url = str(row["result_url"]).strip()
                    break
    if not url:
        return ""
    m = re.search(r"/r/[^/]+/comments/[^/?#]+", url, re.I)
    return m.group(0).lower() if m else url.lower().split("?")[0].split("#")[0]


@lru_cache(maxsize=1)
def load_templates() -> Dict[str, Any]:
    if not _TEMPLATES_PATH.is_file():
        raise FileNotFoundError(f"Plantillas playbook no encontradas: {_TEMPLATES_PATH}")
    with _TEMPLATES_PATH.open(encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError("geo_playbook_templates.json debe ser un objeto JSON")
    return data


def templates_path() -> Path:
    return _TEMPLATES_PATH


def _find_fortnight(templates: Dict[str, Any], fortnight_id: str) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
    fid = (fortnight_id or "").strip()
    for month in templates.get("months") or []:
        if not isinstance(month, dict):
            continue
        for fn in month.get("fortnights") or []:
            if isinstance(fn, dict) and str(fn.get("id") or "") == fid:
                return month, fn
    return None


_CATEGORY_ORDER = ("custom_mentions", "relevant_mentions", "technical", "other")


def action_category_v2(check: Dict[str, Any]) -> str:
    """Misma lógica que GeoAccionables.jsx → actionCategoryV2."""
    cid = str(check.get("id") or "").lower()
    title = str(check.get("title") or "").lower()
    detail = str(check.get("detail") or "").lower()
    url = str(check.get("primary_url") or "").lower()
    text = f"{cid} {title} {detail} {url}"
    if cid.startswith("src_geo_") or cid.startswith("content_gap:"):
        return "custom_mentions"
    if cid.startswith("directory:"):
        return "relevant_mentions"
    relevant_hints = (
        "wikipedia",
        "reddit",
        "linkedin",
        "g2",
        "clutch",
        "designrush",
        "agency spotter",
        "youtube",
    )
    if any(h in text for h in relevant_hints):
        return "relevant_mentions"
    if str(check.get("category") or "").lower() == "technical":
        return "technical"
    return "other"


def _is_youtube_geo_check(check: Dict[str, Any]) -> bool:
    cid = str(check.get("id") or "").lower()
    title = str(check.get("title") or check.get("playbook_title") or "").lower()
    return "youtube" in cid or "youtube" in title


def _fortnight_has_youtube_geo(checks: List[Dict[str, Any]]) -> bool:
    return any(_is_youtube_geo_check(c) for c in checks if isinstance(c, dict))


def _fortnight_assignments_have_youtube_geo(assignments: Dict[str, Dict[str, Any]], fid: str) -> bool:
    geo = assignments.get(fid, {}).get("geo") if isinstance(assignments.get(fid), dict) else {}
    if not isinstance(geo, dict):
        return False
    for checks in geo.values():
        if not isinstance(checks, list):
            continue
        for check in checks:
            if isinstance(check, dict) and _is_youtube_geo_check(check):
                return True
    return False


def _dedupe_youtube_fortnight(
    selected_geo_checks: List[Dict[str, Any]],
    selected_content: Dict[str, List[Dict[str, Any]]],
    tasks: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], Dict[str, List[Dict[str, Any]]], List[Dict[str, Any]]]:
    """Como máximo una acción YouTube por quincena (check GEO o recomendación de contenido)."""
    yt_content = selected_content.get("youtube") if isinstance(selected_content.get("youtube"), list) else []
    has_geo = _fortnight_has_youtube_geo(selected_geo_checks)
    has_content = len(yt_content) > 0

    if has_geo and has_content:
        drop_ids = {str(item.get("playbook_task_id") or "") for item in yt_content if isinstance(item, dict)}
        selected_content["youtube"] = []
        tasks = [
            t
            for t in tasks
            if str(t.get("task_type") or "") != "youtube" and str(t.get("id") or "") not in drop_ids
        ]
    elif has_content and len(yt_content) > 1:
        keep = [i for i in yt_content if isinstance(i, dict)][:1]
        keep_ids = {str(item.get("playbook_task_id") or "") for item in keep}
        selected_content["youtube"] = keep
        tasks = [
            t
            for t in tasks
            if str(t.get("task_type") or "") != "youtube" or str(t.get("id") or "") in keep_ids
        ]

    return selected_geo_checks, selected_content, tasks


def filter_accionables_checks(checks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Excluye checks poco accionables o poco realistas para el playbook."""
    out: List[Dict[str, Any]] = []
    for check in checks:
        cid = str(check.get("id") or "").lower()
        title = str(check.get("title") or "").lower()
        if cid in _PLAYBOOK_EXCLUDED_CHECK_IDS:
            continue
        if cid == "wikipedia_brand_serp":
            continue
        if "marca en wikipedia" in title or "brand on wikipedia" in title:
            continue
        if "backlink desde wikipedia" in title or "backlink from wikipedia" in title:
            continue
        if "backlink desde reddit" in title or "backlink from reddit" in title:
            continue
        out.append(check)
    return out


def _site_name_from_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    try:
        from urllib.parse import urlparse

        u = urlparse(raw if raw.startswith("http") else f"https://{raw}")
        host = (u.hostname or "").replace("www.", "").lower()
        if not host:
            return ""
        seg = [s for s in host.split(".") if s]
        if not seg:
            return host
        last = seg[-1]
        prev = seg[-2] if len(seg) >= 2 else ""
        second_level = {"com", "org", "net", "gov", "edu", "co"}
        use_third = len(last) == 2 and prev in second_level and len(seg) >= 3
        main = seg[-3] if use_third else (seg[-2] if len(seg) >= 2 else seg[0])
        return main[:1].upper() + main[1:] if main else host
    except Exception:
        return ""


def _custom_mention_playbook_title(check: Dict[str, Any]) -> str:
    site = _site_name_from_url(str(check.get("primary_url") or ""))
    if site:
        return f"Conseguir mención en {site}"
    detail = str(check.get("detail") or "").strip()
    if detail:
        first = detail.split("\n", 1)[0].strip()
        if first and "posible acci" not in first.lower():
            return f"Conseguir mención en {first}"
    return "Conseguir mención en fuente citada"


def _apply_playbook_display_title(check: Dict[str, Any]) -> Dict[str, Any]:
    out = deepcopy(check)
    cid = str(out.get("id") or "")
    if cid in _PLAYBOOK_ACTION_TITLES:
        out["playbook_title"] = _PLAYBOOK_ACTION_TITLES[cid]
    elif cid.startswith("src_geo_"):
        out["playbook_title"] = _custom_mention_playbook_title(out)
    for field in ("summary", "detail", "title"):
        if out.get(field):
            cleaned = _sanitize_playbook_text(out[field])
            if cleaned:
                out[field] = cleaned
            elif field != "title":
                out.pop(field, None)
    if out.get("playbook_title"):
        out["playbook_title"] = _sanitize_playbook_text(out["playbook_title"]) or out["playbook_title"]
    return out


def _realistic_mention_sort_key(check: Dict[str, Any]) -> Tuple[int, int, int]:
    """Prioriza fuentes citadas (src_geo) y directorios alcanzables."""
    cid = str(check.get("id") or "")
    rel = int(check.get("relevance") or 0)
    st = _status_rank(str(check.get("status") or ""))
    if cid.startswith("src_geo_"):
        return (0, rel, st)
    if cid in _REALISTIC_MENTION_IDS:
        return (1, st, -rel)
    return (2, st, -rel)


def _pick_section_checks(
    checks: List[Dict[str, Any]],
    section_key: str,
    count: int,
    exclude_ids: Set[str],
) -> List[Dict[str, Any]]:
    pool = [
        c
        for c in checks
        if action_category_v2(c) == section_key and str(c.get("id") or "") not in exclude_ids
    ]
    if section_key in ("custom_mentions", "relevant_mentions"):
        pool.sort(key=_realistic_mention_sort_key)
    else:
        pool = _sort_checks(pool)
    return [_apply_playbook_display_title(c) for c in pool[: max(0, count)]]


def _category_targets(fn: Dict[str, Any], tpl: Dict[str, Any]) -> Dict[str, int]:
    defaults = tpl.get("default_category_targets") if isinstance(tpl.get("default_category_targets"), dict) else {}
    overrides = fn.get("category_targets") if isinstance(fn.get("category_targets"), dict) else {}
    keys = (
        "custom_mentions",
        "relevant_mentions",
        "technical",
        "reddit",
        "youtube",
        "linkedin",
        "gmb",
        "social_media",
    )
    out: Dict[str, int] = {}
    for key in keys:
        raw = overrides.get(key, defaults.get(key, 1 if key in ("custom_mentions", "relevant_mentions", "technical") else 0))
        out[key] = max(0, int(raw or 0))
    return out


def build_geo_sections(selected_checks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    groups: Dict[str, List[Dict[str, Any]]] = {k: [] for k in _CATEGORY_ORDER}
    for check in selected_checks:
        groups[action_category_v2(check)].append(deepcopy(check))
    sections: List[Dict[str, Any]] = []
    for key in _CATEGORY_ORDER:
        items = groups[key]
        if not items:
            continue
        items.sort(key=lambda c: (-int(c.get("relevance") or 0), _status_rank(str(c.get("status") or ""))))
        sections.append({"key": key, "items": [_apply_playbook_display_title(i) if not i.get("playbook_title") else i for i in items]})
    return sections


def check_bucket(check: Dict[str, Any]) -> str:
    cid = str(check.get("id") or "")
    cat = str(check.get("category") or "")
    if cat == "technical" and not cid.startswith("src_geo_"):
        return "technical"
    if cid.startswith("src_geo_") or cid in _MENTION_CHECK_IDS or cat == "off_page":
        return "mention"
    return "other"


def _status_rank(status: str) -> int:
    return _STATUS_ORDER.get(str(status or "").lower(), 99)


def _sort_checks(checks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(
        checks,
        key=lambda c: (_status_rank(str(c.get("status") or "")), -int(c.get("relevance") or 0)),
    )


def _geo_checks_list(geo_cache: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not isinstance(geo_cache, dict):
        return []
    checks = geo_cache.get("checks")
    return [c for c in checks if isinstance(c, dict)] if isinstance(checks, list) else []


def _content_ideas(content_plan: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not isinstance(content_plan, dict):
        return []
    ideas = content_plan.get("ideas")
    return [i for i in ideas if isinstance(i, dict)] if isinstance(ideas, list) else []


def _learn_for_task_type(templates: Dict[str, Any], task_type: str) -> Optional[Dict[str, Any]]:
    learn = templates.get("learn_by_task_type")
    if not isinstance(learn, dict):
        return None
    row = learn.get(task_type)
    return dict(row) if isinstance(row, dict) else None


def _playbook_task_done(done_map: Dict[str, bool], task_id: str) -> bool:
    if task_id in done_map:
        return bool(done_map[task_id])
    return False


def _geo_check_done(done_map: Dict[str, bool], check_id: str, *, auto_done: bool = False) -> bool:
    if check_id in done_map:
        return bool(done_map[check_id])
    return auto_done


def _normalize_youtube_idea_title(raw: str) -> str:
    s = str(raw or "").strip()
    s = s.replace("Título recomendado:", "").replace("Recommended title:", "").strip()
    s = _strip_content_channel_suffix(s)
    s = _sanitize_playbook_text(s) or s
    if _YOUTUBE_FORMAT_TITLE_RE.match(s):
        return ""
    low = s.lower().rstrip(":")
    if low in ("crear video en youtube", "create youtube video"):
        return ""
    for prefix in ("crear video en youtube:", "create youtube video:"):
        if low.startswith(prefix):
            s = s[len(prefix) :].strip()
            break
    if s.lower().rstrip(":") in ("crear video en youtube", "create youtube video"):
        return ""
    return s


def _content_playbook_title(task_type: str, idea: Dict[str, Any]) -> str:
    slot = str(task_type or "").lower()
    if slot in ("reddit_comment", "reddit_thread", "reddit_post", "reddit"):
        return "Participar en Reddit"
    if task_type == "youtube":
        raw = _normalize_youtube_idea_title(str(idea.get("title") or ""))
        return f"Crear video en YouTube: {raw}" if raw else "Crear video en YouTube"
    raw = _sanitize_playbook_text(idea.get("title") or idea.get("format") or "")
    return raw or "Contenido sugerido"


def _learn_task_type_for_content_slot(slot: str) -> str:
    s = str(slot or "").lower()
    if s in ("reddit_comment", "reddit_thread", "reddit_post", "reddit"):
        return "reddit_comment"
    if s in ("youtube", "linkedin_article", "gmb_post", "social_carousel"):
        return s
    return s or "mention"


def _attach_learn_to_geo_sections(sections: List[Dict[str, Any]], templates: Dict[str, Any]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for section in sections:
        sec = deepcopy(section)
        key = str(sec.get("key") or "")
        task_type = "technical" if key == "technical" else "mention"
        learn = _learn_for_task_type(templates, task_type)
        items: List[Dict[str, Any]] = []
        for check in sec.get("items") or []:
            row = deepcopy(check) if isinstance(check, dict) else check
            if isinstance(row, dict) and learn:
                row["learn"] = learn
            items.append(row)
        sec["items"] = items
        out.append(sec)
    return out


def _geo_check_done_for_playbook(done_map: Dict[str, bool], check: Dict[str, Any], category_key: str) -> bool:
    cid = str(check.get("id") or "")
    if cid in done_map:
        return bool(done_map[cid])
    st = str(check.get("status") or "").lower()
    if category_key == "custom_mentions" and st != "pass":
        return False
    return st == "pass"


def _manual_task_done(done_map: Dict[str, bool], task_id: str) -> bool:
    if not task_id:
        return True
    if task_id in done_map:
        return bool(done_map[task_id])
    return False


def find_next_pending_task(
    months_ui: List[Dict[str, Any]],
    done_map: Optional[Dict[str, bool]],
    active_fortnight_id: str,
) -> Optional[Dict[str, Any]]:
    """Primera tarea pendiente en la quincena activa (o la primera desbloqueada)."""
    dm = done_map if isinstance(done_map, dict) else {}
    ordered_fns: List[Dict[str, Any]] = []
    for month in months_ui:
        for fn in month.get("fortnights") or []:
            if isinstance(fn, dict):
                ordered_fns.append(fn)

    target: Optional[Dict[str, Any]] = None
    for fn in ordered_fns:
        if str(fn.get("fortnight_id") or "") == str(active_fortnight_id or ""):
            target = fn
            break
    if target is None or target.get("locked") or target.get("blurred"):
        for fn in ordered_fns:
            if fn.get("locked") or fn.get("blurred"):
                continue
            target = fn
            break
    if not target or target.get("locked") or target.get("blurred"):
        return None

    fid = str(target.get("fortnight_id") or "")
    for section in target.get("geo_sections") or []:
        if not isinstance(section, dict):
            continue
        key = str(section.get("key") or "")
        for check in section.get("items") or []:
            if not isinstance(check, dict):
                continue
            if not _geo_check_done_for_playbook(dm, check, key):
                return {
                    "task_id": str(check.get("id") or ""),
                    "title": str(check.get("playbook_title") or check.get("title") or ""),
                    "fortnight_id": fid,
                    "kind": "geo_check",
                }

    content = target.get("content_integrated") if isinstance(target.get("content_integrated"), dict) else {}
    for item in content.get("reddit") or []:
        if not isinstance(item, dict):
            continue
        tid = str(item.get("playbook_task_id") or "")
        if tid and not _manual_task_done(dm, tid):
            slot = str(item.get("playbook_slot") or "reddit_comment")
            return {
                "task_id": tid,
                "title": str(item.get("playbook_title") or _content_playbook_title(slot, item)),
                "fortnight_id": fid,
                "kind": "content",
            }
    for item in content.get("youtube") or []:
        if not isinstance(item, dict):
            continue
        tid = str(item.get("playbook_task_id") or "")
        if tid and not _manual_task_done(dm, tid):
            return {
                "task_id": tid,
                "title": str(item.get("playbook_title") or _content_playbook_title("youtube", item)),
                "fortnight_id": fid,
                "kind": "content",
            }
    for channel in ("linkedin", "gmb", "social_media"):
        for item in content.get(channel) or []:
            if not isinstance(item, dict):
                continue
            tid = str(item.get("playbook_task_id") or "")
            if tid and not _manual_task_done(dm, tid):
                slot = str(item.get("playbook_slot") or _CONTENT_SLOT_BY_CHANNEL.get(channel, channel))
                return {
                    "task_id": tid,
                    "title": str(item.get("playbook_title") or _content_playbook_title(slot, item)),
                    "fortnight_id": fid,
                    "kind": "content",
                }
    for extra in content.get("extras") or []:
        if not isinstance(extra, dict):
            continue
        tid = str(extra.get("id") or "")
        if tid and not _manual_task_done(dm, tid):
            return {
                "task_id": tid,
                "title": str(extra.get("title") or ""),
                "fortnight_id": fid,
                "kind": "extra",
            }
    return None


def _enrich_content_idea_copy(
    idea: Dict[str, Any],
    *,
    playbook_task_id: str,
    playbook_slot: str = "",
    templates: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    idea_copy = deepcopy(idea)
    idea_copy["playbook_task_id"] = playbook_task_id
    if playbook_slot:
        idea_copy["playbook_slot"] = playbook_slot
    title = _content_playbook_title(playbook_slot or str(idea.get("channel") or ""), idea)
    idea_copy["playbook_title"] = _sanitize_playbook_text(title) or title
    for field in ("title", "format", "objective", "subtitle"):
        if idea_copy.get(field):
            cleaned = _sanitize_playbook_text(idea_copy[field])
            if field in ("title", "format", "subtitle"):
                cleaned = _strip_content_channel_suffix(cleaned)
            if cleaned:
                idea_copy[field] = cleaned
    tpl = templates or load_templates()
    learn = _learn_for_task_type(tpl, _learn_task_type_for_content_slot(playbook_slot))
    if learn:
        idea_copy["learn"] = learn
    return idea_copy


def _task_from_geo_check(
    *,
    templates: Dict[str, Any],
    fortnight_id: str,
    task_type: str,
    check: Dict[str, Any],
    ordinal: int,
    done_map: Dict[str, bool],
    selection_rule: str,
) -> Dict[str, Any]:
    check_id = str(check.get("id") or "")
    task_id = f"{fortnight_id}_{task_type}_{ordinal}_{check_id}"
    status_raw = str(check.get("status") or "").lower()
    auto_done = status_raw == "pass"
    if check_id in done_map:
        status = "done" if bool(done_map[check_id]) else "pending"
    elif auto_done:
        status = "done_auto"
    elif _playbook_task_done(done_map, task_id):
        status = "done"
    else:
        status = "pending"
    display_title = str(check.get("playbook_title") or check.get("title") or check_id)
    summary = _sanitize_playbook_text(check.get("summary") or "")
    detail = _sanitize_playbook_text(check.get("detail") or "")
    return {
        "id": task_id,
        "task_type": task_type,
        "title": display_title,
        "description": summary or detail,
        "status": status,
        "geo_status": status_raw or "unknown",
        "source": {"kind": "geo_check", "check_id": check_id, "category": check.get("category")},
        "learn": _learn_for_task_type(templates, task_type),
        "selection_rule": selection_rule,
    }


def _task_from_content_idea(
    *,
    templates: Dict[str, Any],
    fortnight_id: str,
    task_type: str,
    idea: Dict[str, Any],
    ordinal: int,
    done_map: Dict[str, bool],
    selection_rule: str,
) -> Dict[str, Any]:
    order = idea.get("order")
    task_id = f"{fortnight_id}_{task_type}_{ordinal}_content_{order}"
    manual_done = _playbook_task_done(done_map, task_id)
    status = "done" if manual_done else "pending"
    title = _content_playbook_title(task_type, idea)
    desc_parts: List[str] = []
    if idea.get("format") and task_type != "youtube":
        fmt = _sanitize_playbook_text(str(idea["format"]))
        if fmt:
            desc_parts.append(fmt)
    if task_type == "reddit_comment" and idea.get("suggested_comment"):
        desc_parts.append(str(idea["suggested_comment"])[:400])
    elif idea.get("thread_url"):
        desc_parts.append(str(idea["thread_url"]))
    return {
        "id": task_id,
        "task_type": task_type,
        "title": title,
        "description": " · ".join(desc_parts) if desc_parts else "",
        "status": status,
        "geo_status": None,
        "source": {
            "kind": "content",
            "idea_order": order,
            "channel": idea.get("channel"),
            "thread_url": idea.get("thread_url"),
        },
        "learn": _learn_for_task_type(templates, task_type),
        "selection_rule": selection_rule,
    }


def _task_from_template(
    *,
    templates: Dict[str, Any],
    fortnight_id: str,
    task_type: str,
    ordinal: int,
    done_map: Dict[str, bool],
    selection_rule: str,
) -> Dict[str, Any]:
    task_id = f"{fortnight_id}_{task_type}_{ordinal}_template"
    manual_done = _playbook_task_done(done_map, task_id)
    titles = {
        "linkedin_article": "Publicar artículo en LinkedIn",
    }
    descriptions = {
        "linkedin_article": (
            "Artículo de opinión o caso de éxito sobre tu nicho, enlazando a recursos clave de tu sitio."
        ),
    }
    return {
        "id": task_id,
        "task_type": task_type,
        "title": titles.get(task_type, task_type.replace("_", " ").title()),
        "description": descriptions.get(task_type, ""),
        "status": "done" if manual_done else "pending",
        "geo_status": None,
        "source": {"kind": "template", "template_key": task_type},
        "learn": _learn_for_task_type(templates, task_type),
        "selection_rule": selection_rule,
    }


def _pick_geo_checks(
    checks: List[Dict[str, Any]],
    bucket: str,
    count: int,
    *,
    include_pass: bool = True,
    exclude_ids: Optional[Set[str]] = None,
) -> List[Dict[str, Any]]:
    skip = exclude_ids or set()
    pool = [
        c
        for c in checks
        if check_bucket(c) == bucket and str(c.get("id") or "") not in skip
    ]
    if not include_pass:
        pool = [c for c in pool if str(c.get("status") or "").lower() != "pass"]
    pool = _sort_checks(pool)
    return pool[: max(0, count)]


def _reddit_ideas(ideas: List[Dict[str, Any]], *, require_thread: bool, require_comment: bool) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for idea in ideas:
        if str(idea.get("channel") or "") != "reddit":
            continue
        has_thread = bool(str(idea.get("thread_url") or "").strip())
        has_comment = bool(str(idea.get("suggested_comment") or "").strip())
        if require_thread and not has_thread:
            continue
        if require_comment and not has_comment:
            continue
        out.append(idea)
    out.sort(key=lambda i: int(i.get("order") or 0))
    return out


def _youtube_ideas(ideas: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = [i for i in ideas if str(i.get("channel") or "") == "youtube"]
    out.sort(key=lambda i: int(i.get("order") or 0))
    return out


def _channel_ideas(ideas: List[Dict[str, Any]], channel: str) -> List[Dict[str, Any]]:
    out = [i for i in ideas if str(i.get("channel") or "") == channel]
    out.sort(key=lambda i: int(i.get("order") or 0))
    return out


def _program_reddit_slots(ideas: List[Dict[str, Any]]) -> List[Tuple[str, Dict[str, Any]]]:
    pool = _unique_reddit_ideas(_channel_ideas(ideas, "reddit"))
    out: List[Tuple[str, Dict[str, Any]]] = [
        (_REDDIT_PLAYBOOK_SLOT, idea) for idea in pool[:_PROGRAM_MAX_CONTENT_PER_CHANNEL]
    ]
    while len(out) < _PROGRAM_MAX_CONTENT_PER_CHANNEL:
        stub = _synthetic_content_idea("reddit", len(out) + 1)
        out.append((_REDDIT_PLAYBOOK_SLOT, stub))
    return out[:_PROGRAM_MAX_CONTENT_PER_CHANNEL]


def _program_channel_ideas(channel: str, ideas: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if channel == "reddit":
        return []
    pool = _channel_ideas(ideas, channel)
    out = list(pool[:_PROGRAM_MAX_CONTENT_PER_CHANNEL])
    while len(out) < _PROGRAM_MAX_CONTENT_PER_CHANNEL:
        out.append(_synthetic_content_idea(channel, len(out) + 1))
    return out[:_PROGRAM_MAX_CONTENT_PER_CHANNEL]


def _place_youtube_assignment(
    assignments: Dict[str, Dict[str, Any]],
    ordered_fids: List[str],
    idea: Dict[str, Any],
    preferred_idx: int,
) -> None:
    n_fn = len(ordered_fids)
    candidates = [preferred_idx] + [i for i in range(n_fn) if i != preferred_idx]
    for idx in candidates:
        fid = ordered_fids[idx]
        if _fortnight_assignments_have_youtube_geo(assignments, fid):
            continue
        if assignments[fid].get("youtube"):
            continue
        assignments[fid]["youtube"].append(idea)
        return


def _build_program_content_pool(ideas: List[Dict[str, Any]]) -> List[Tuple[str, str, Dict[str, Any]]]:
    """Pool global intercalado (máx. 2/canal) para repartir entre quincenas."""
    reddit_slots = _program_reddit_slots(ideas)
    by_channel = {
        ch: _program_channel_ideas(ch, ideas)
        for ch in ("youtube", "linkedin", "gmb", "social_media")
    }
    max_rounds = max(
        len(reddit_slots),
        *[len(by_channel[ch]) for ch in by_channel],
    )
    entries: List[Tuple[str, str, Dict[str, Any]]] = []
    for i in range(max_rounds):
        if i < len(reddit_slots):
            slot, idea = reddit_slots[i]
            entries.append(("reddit", slot, idea))
        for ch in ("youtube", "linkedin", "gmb", "social_media"):
            if i < len(by_channel[ch]):
                entries.append((ch, _CONTENT_SLOT_BY_CHANNEL[ch], by_channel[ch][i]))
    return entries


def _pad_content_pool_to_fortnights(
    entries: List[Tuple[str, str, Dict[str, Any]]],
    n_fortnights: int,
) -> List[Tuple[str, str, Dict[str, Any]]]:
    """Completa el pool con stubs sintéticos respetando el tope por canal (máx. 10 piezas)."""
    max_items = len(_CONTENT_CHANNELS) * _PROGRAM_MAX_CONTENT_PER_CHANNEL
    target = min(max(n_fortnights, 0), max_items)
    out = list(entries)
    if not out and target <= 0:
        return out
    channel_counts: Dict[str, int] = {}
    for ch, _, _ in out:
        channel_counts[ch] = channel_counts.get(ch, 0) + 1
    cycle_i = 0
    while len(out) < target:
        ch = _CONTENT_CHANNELS[cycle_i % len(_CONTENT_CHANNELS)]
        cycle_i += 1
        if channel_counts.get(ch, 0) >= _PROGRAM_MAX_CONTENT_PER_CHANNEL:
            if all(channel_counts.get(c, 0) >= _PROGRAM_MAX_CONTENT_PER_CHANNEL for c in _CONTENT_CHANNELS):
                break
            continue
        if ch == "reddit":
            out.append((ch, _REDDIT_PLAYBOOK_SLOT, _synthetic_content_idea(ch, channel_counts.get(ch, 0) + 1)))
        else:
            out.append((ch, _CONTENT_SLOT_BY_CHANNEL[ch], _synthetic_content_idea(ch, channel_counts.get(ch, 0) + 1)))
        channel_counts[ch] = channel_counts.get(ch, 0) + 1
    return out


def _channel_assignment_counts(assignments: Dict[str, Dict[str, Any]]) -> Dict[str, int]:
    counts: Dict[str, int] = {ch: 0 for ch in _CONTENT_CHANNELS}
    for row in assignments.values():
        if not isinstance(row, dict):
            continue
        counts["reddit"] += len(row.get("reddit") or [])
        counts["youtube"] += len(row.get("youtube") or [])
        for ch in ("linkedin", "gmb", "social_media"):
            counts[ch] += len(row.get(ch) or [])
    return counts


def _append_content_entry(
    assignments: Dict[str, Dict[str, Any]],
    fid: str,
    channel: str,
    slot: str,
    idea: Dict[str, Any],
) -> bool:
    row = assignments.get(fid)
    if not isinstance(row, dict):
        return False
    if channel == "youtube":
        if _fortnight_assignments_have_youtube_geo(assignments, fid):
            return False
        if row.get("youtube"):
            return False
        row["youtube"].append(idea)
        return True
    if channel == "reddit":
        row["reddit"].append((slot, idea))
        return True
    if channel in row:
        row[channel].append(idea)
        return True
    return False


def _fortnight_content_count(assignments: Dict[str, Dict[str, Any]], fid: str) -> int:
    row = assignments.get(fid) if isinstance(assignments.get(fid), dict) else {}
    total = len(row.get("reddit") or []) + len(row.get("youtube") or [])
    for ch in ("linkedin", "gmb", "social_media"):
        total += len(row.get(ch) or [])
    return total


def _reddit_entry_thread_key(entry: Tuple[str, str, Dict[str, Any]]) -> str:
    channel, _slot, idea = entry
    if channel != "reddit":
        return ""
    return _reddit_thread_key(idea if isinstance(idea, dict) else {})


def _distribute_program_content_to_fortnights(
    *,
    entries: List[Tuple[str, str, Dict[str, Any]]],
    ordered_fids: List[str],
    assignments: Dict[str, Dict[str, Any]],
) -> None:
    """Reparte contenido: 0–2 piezas por quincena, sin amontonar en la primera."""
    n = len(ordered_fids)
    if n <= 0 or not entries:
        return
    pool = _pad_content_pool_to_fortnights(entries, n)
    channel_counts = _channel_assignment_counts(assignments)
    reddit_threads_used: Set[str] = set()

    # Fase 1: reparto lineal (pool[i] → quincena i) hasta agotar piezas del programa.
    overflow: List[Tuple[str, str, Dict[str, Any]]] = []
    for i, entry in enumerate(pool):
        if i >= n:
            overflow.append(entry)
            continue
        fid = ordered_fids[i]
        channel, slot, idea = entry
        thread_key = _reddit_entry_thread_key(entry)
        if channel == "reddit" and thread_key and thread_key in reddit_threads_used:
            overflow.append(entry)
            continue
        if channel_counts.get(channel, 0) >= _PROGRAM_MAX_CONTENT_PER_CHANNEL:
            overflow.append(entry)
            continue
        if not _append_content_entry(assignments, fid, channel, slot, idea):
            overflow.append(entry)
            continue
        channel_counts[channel] = channel_counts.get(channel, 0) + 1
        if thread_key:
            reddit_threads_used.add(thread_key)

    # Fase 2: overflow en quincenas con menos de 2 piezas (round-robin).
    extra = overflow + list(pool[n:])
    fi = 0
    for entry in extra:
        channel, slot, idea = entry
        thread_key = _reddit_entry_thread_key(entry)
        if channel == "reddit" and thread_key and thread_key in reddit_threads_used:
            continue
        if channel_counts.get(channel, 0) >= _PROGRAM_MAX_CONTENT_PER_CHANNEL:
            continue
        placed = False
        for _ in range(n):
            fid = ordered_fids[fi % n]
            fi += 1
            if _fortnight_content_count(assignments, fid) >= _FORTNIGHT_MAX_CONTENT:
                continue
            if not _append_content_entry(assignments, fid, channel, slot, idea):
                continue
            channel_counts[channel] = channel_counts.get(channel, 0) + 1
            if thread_key:
                reddit_threads_used.add(thread_key)
            placed = True
            break
        if not placed:
            continue


def _effective_selection_rules(fn: Dict[str, Any], tpl: Dict[str, Any]) -> Dict[str, str]:
    defaults = tpl.get("default_selection_rules") if isinstance(tpl.get("default_selection_rules"), dict) else {}
    overrides = fn.get("selection_rules") if isinstance(fn.get("selection_rules"), dict) else {}
    out = {str(k): str(v) for k, v in defaults.items() if v}
    for k, v in overrides.items():
        if k == "draft" or not v:
            continue
        out[str(k)] = str(v)
    return out


def list_fortnight_ids(templates: Optional[Dict[str, Any]] = None) -> List[str]:
    tpl = templates or load_templates()
    ids: List[str] = []
    for month in tpl.get("months") or []:
        if not isinstance(month, dict):
            continue
        for fn in month.get("fortnights") or []:
            if isinstance(fn, dict) and fn.get("id"):
                ids.append(str(fn["id"]))
    return ids


def is_fortnight_complete(resolved: Dict[str, Any]) -> bool:
    progress = resolved.get("progress") if isinstance(resolved.get("progress"), dict) else {}
    total = int(progress.get("total") or 0)
    done = int(progress.get("done") or 0)
    return total > 0 and done >= total


def _parse_iso_dt(raw: Any) -> Optional[datetime]:
    if not raw or not isinstance(raw, str):
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def get_playbook_state(brand: Any) -> Dict[str, Any]:
    raw = getattr(brand, "geo_playbook_state", None) if brand is not None else None
    if not isinstance(raw, dict):
        raw = {}
    active = str(raw.get("active_fortnight_id") or "m1_q1").strip() or "m1_q1"
    started = raw.get("fortnight_started_at")
    if not started:
        started = datetime.now(timezone.utc).isoformat()
    out = {
        "active_fortnight_id": active,
        "fortnight_started_at": started,
        "last_resolved_scan_id": raw.get("last_resolved_scan_id"),
    }
    if isinstance(raw.get("digest_source"), dict):
        out["digest_source"] = raw["digest_source"]
    return out


_DATED_PAYLOAD_SKIP = frozenset({"geo_actionables_done", "geo_actionables_notes", "warnings"})
DATED_PLAYBOOK_PROGRAM_VERSION = 2


def cached_dated_playbook(
    state: Dict[str, Any],
    *,
    done_map: Optional[Dict[str, Any]] = None,
    notes_map: Optional[Dict[str, Any]] = None,
    access: str = "paid",
) -> Optional[Dict[str, Any]]:
    """Devuelve el plan por fechas ya guardado, sin reconstruirlo."""
    src = state.get("digest_source") if isinstance(state, dict) else None
    cached = src.get("dated_payload") if isinstance(src, dict) else None
    if not isinstance(cached, dict) or not isinstance(cached.get("months"), list) or not cached.get("months"):
        return None
    if int(cached.get("program_version") or 0) != DATED_PLAYBOOK_PROGRAM_VERSION:
        return None
    out = dict(cached)
    out["geo_actionables_done"] = done_map if isinstance(done_map, dict) else {}
    out["geo_actionables_notes"] = notes_map if isinstance(notes_map, dict) else {}
    out["simulate_access"] = access
    out["needs_generate"] = False
    out["has_digest"] = True
    out["warnings"] = []
    return out


def slim_dated_playbook_for_storage(payload: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in (payload or {}).items() if k not in _DATED_PAYLOAD_SKIP}


def digest_run_to_playbook_inputs(payload: Optional[Dict[str, Any]]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Convierte un digest GEO en checks + ideas de contenido para el playbook por fechas."""
    payload = payload if isinstance(payload, dict) else {}
    items = payload.get("items") if isinstance(payload.get("items"), dict) else {}
    sections = payload.get("sections") if isinstance(payload.get("sections"), dict) else {}
    checks: List[Dict[str, Any]] = []
    ideas: List[Dict[str, Any]] = []

    for it in items.get("technical") or []:
        if not isinstance(it, dict):
            continue
        p = it.get("payload") if isinstance(it.get("payload"), dict) else {}
        st = str(p.get("status") or ("pass" if it.get("ok") or it.get("done") else "fail"))
        if it.get("ok") or it.get("done"):
            st = "pass"
        checks.append(
            {
                "id": str(p.get("check_id") or it.get("item_key") or it.get("id") or ""),
                "title": p.get("title") or it.get("title") or "",
                "status": st,
                "summary": p.get("summary") or "",
                "detail": p.get("detail") or p.get("summary") or "",
                "category": "technical",
                "relevance": 80 if st != "pass" else 25,
            }
        )

    for it in items.get("directory") or []:
        if not isinstance(it, dict):
            continue
        p = it.get("payload") if isinstance(it.get("payload"), dict) else {}
        host = str(p.get("host") or "")
        name = p.get("name") or host
        listed = p.get("listed") is True or bool(it.get("done"))
        checks.append(
            {
                "id": f"directory:{host}",
                "title": f"Ya estás en {name}" if listed else f"Listate en {name}",
                "playbook_title": f"Ya estás en {name}" if listed else f"Listate en {name}",
                "status": "pass" if listed else "fail",
                "summary": p.get("why") or "",
                "detail": p.get("signup_url") or p.get("contact_url") or "",
                "primary_url": p.get("signup_url") or p.get("url") or (f"https://{host}" if host else ""),
                "category": "mentions",
                "relevance": int(p.get("citation_count") or (20 if listed else 50)),
            }
        )

    for it in items.get("competitor") or []:
        if not isinstance(it, dict):
            continue
        p = it.get("payload") if isinstance(it.get("payload"), dict) else {}
        reasons = p.get("reasons") if isinstance(p.get("reasons"), list) else []
        texts = [str(r.get("text") or "") for r in reasons if isinstance(r, dict)]
        domain = p.get("domain") or it.get("id") or ""
        checks.append(
            {
                "id": f"src_geo_comp_{domain}",
                "title": f"Cerrar brecha con {p.get('name') or domain}",
                "status": "pass" if it.get("done") else "fail",
                "summary": texts[0] if texts else "",
                "detail": " ".join(texts[:4]),
                "primary_url": p.get("url") or "",
                "category": "mentions",
                "relevance": int(float(p.get("visibility_pct") or 60)),
            }
        )

    for it in items.get("content_gap") or []:
        if not isinstance(it, dict):
            continue
        p = it.get("payload") if isinstance(it.get("payload"), dict) else {}
        covered = p.get("status") == "covered" or bool(it.get("done"))
        kw = str(p.get("keyword") or it.get("title") or "").strip()
        headlines = p.get("headlines") if isinstance(p.get("headlines"), list) else []
        checks.append(
            {
                "id": f"content_gap:{kw}",
                "title": f"{'Reforzar' if covered else 'Crear'} contenido: {kw}",
                "status": "pass" if covered else "fail",
                "summary": p.get("action") or "",
                "detail": " · ".join(str(h) for h in headlines[:3] if h),
                "category": "mentions",
                "relevance": 40 if covered else 70,
            }
        )

    channel_map = {
        "reddit": "reddit",
        "youtube": "youtube",
        "linkedin": "linkedin",
        "instagram": "social_media",
    }
    for u in (sections.get("ugc") or {}).get("items") or []:
        if not isinstance(u, dict):
            continue
        ch = channel_map.get(str(u.get("channel") or ""), "social_media")
        url = str(u.get("url") or "")
        idea = {
            "channel": ch,
            "title": u.get("title") or url,
            "subtitle": u.get("why_it_matters") or "",
            "idea_id": u.get("ugc_item_id"),
            "url": url,
        }
        if ch == "reddit":
            idea["thread_url"] = url
        ideas.append(idea)

    return {"checks": checks}, {"ideas": ideas}


def compute_unlocked_fortnights(
    *,
    access: str,
    program_fortnights: List[Dict[str, Any]],
    playbook_state: Dict[str, Any],
    now: Optional[datetime] = None,
    admin_preview: bool = False,
    templates: Optional[Dict[str, Any]] = None,
) -> Set[str]:
    if admin_preview:
        return {str(f.get("fortnight_id") or "") for f in program_fortnights if f.get("fortnight_id")}

    tpl = templates or load_templates()
    access_cfg = tpl.get("access") if isinstance(tpl.get("access"), dict) else {}
    trial_unlocked = set(access_cfg.get("trial_fortnights_unlocked") or ["m1_q1"])
    unlock_rules = tpl.get("unlock_rules") if isinstance(tpl.get("unlock_rules"), dict) else {}
    fortnight_days = int(unlock_rules.get("fortnight_days") or 15)

    ordered = [str(f.get("fortnight_id") or "") for f in program_fortnights if f.get("fortnight_id")]
    if not ordered:
        return set()

    if str(access or "").lower() == "trial":
        return {fid for fid in ordered if fid in trial_unlocked}

    now_dt = now or datetime.now(timezone.utc)
    unlocked: Set[str] = set()
    started_at = _parse_iso_dt(playbook_state.get("fortnight_started_at")) or now_dt

    for idx, fid in enumerate(ordered):
        if idx == 0:
            unlocked.add(fid)
            continue
        prev_fid = ordered[idx - 1]
        if prev_fid not in unlocked:
            break
        prev_resolved = next((f for f in program_fortnights if f.get("fortnight_id") == prev_fid), None)
        prev_complete = is_fortnight_complete(prev_resolved) if isinstance(prev_resolved, dict) else False
        elapsed_days = (now_dt - started_at).days
        if prev_complete or elapsed_days >= fortnight_days:
            unlocked.add(fid)
            if prev_complete:
                started_at = now_dt
        else:
            break
    return unlocked


def maybe_advance_playbook_state(
    brand: Any,
    program_fortnights: List[Dict[str, Any]],
    scan_id: Optional[str],
) -> Dict[str, Any]:
    """Avanza quincena activa si la actual está completa."""
    state = get_playbook_state(brand)
    active = state["active_fortnight_id"]
    ordered = [str(f.get("fortnight_id") or "") for f in program_fortnights if f.get("fortnight_id")]
    if active not in ordered:
        active = ordered[0] if ordered else "m1_q1"

    active_resolved = next((f for f in program_fortnights if f.get("fortnight_id") == active), None)
    if not isinstance(active_resolved, dict) or not is_fortnight_complete(active_resolved):
        state["last_resolved_scan_id"] = scan_id
        return state

    idx = ordered.index(active)
    if idx + 1 < len(ordered):
        next_state = {
            "active_fortnight_id": ordered[idx + 1],
            "fortnight_started_at": datetime.now(timezone.utc).isoformat(),
            "last_resolved_scan_id": scan_id,
        }
        if isinstance(state.get("digest_source"), dict):
            next_state["digest_source"] = state["digest_source"]
        return next_state
    state["last_resolved_scan_id"] = scan_id
    return state


def _list_fortnight_specs(templates: Dict[str, Any]) -> List[Tuple[Dict[str, Any], Dict[str, Any], str]]:
    specs: List[Tuple[Dict[str, Any], Dict[str, Any], str]] = []
    for month in templates.get("months") or []:
        if not isinstance(month, dict):
            continue
        for fn in month.get("fortnights") or []:
            if isinstance(fn, dict) and fn.get("id"):
                specs.append((month, fn, str(fn["id"])))
    return specs


def _build_geo_pools(
    checks: List[Dict[str, Any]],
    context: Optional[BrandPlaybookContext] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    ctx = context or BrandPlaybookContext()
    pools: Dict[str, List[Dict[str, Any]]] = {}
    for key in ("custom_mentions", "relevant_mentions", "technical"):
        pool = [c for c in checks if action_category_v2(c) == key]
        pool = sort_checks_for_brand(pool, ctx, key)
        pools[key] = [_apply_playbook_display_title(c) for c in pool]
    return pools


def _reddit_slot_ideas(ideas: List[Dict[str, Any]]) -> List[Tuple[str, Dict[str, Any]]]:
    """Legacy helper: una sola pieza Reddit por idea (sin duplicar comment/thread)."""
    return [(_REDDIT_PLAYBOOK_SLOT, idea) for idea in _unique_reddit_ideas(_channel_ideas(ideas, "reddit"))]


def _build_round_robin_assignments(
    *,
    templates: Dict[str, Any],
    geo_cache: Optional[Dict[str, Any]],
    content_plan: Optional[Dict[str, Any]],
    brand_context: Optional[BrandPlaybookContext] = None,
) -> Dict[str, Dict[str, Any]]:
    """Reparte checks y contenido priorizando urgencia y señales de la marca."""
    specs = _list_fortnight_specs(templates)
    if not specs:
        return {}
    context = brand_context or build_brand_playbook_context(geo_cache)
    checks = filter_accionables_checks(
        _geo_checks_list(enrich_stored_geo_cache(geo_cache) if geo_cache else None)
    )
    ideas = _content_ideas(content_plan)
    geo_pools = _build_geo_pools(checks, context)

    ordered_fids = [fid for _, _, fid in specs]
    fn_by_id: Dict[str, Dict[str, Any]] = {}
    for month, fn, fid in specs:
        fn_by_id[fid] = fn

    assignments: Dict[str, Dict[str, Any]] = {
        fid: {
            "geo": {k: [] for k in geo_pools},
            "reddit": [],
            "youtube": [],
            "linkedin": [],
            "gmb": [],
            "social_media": [],
            "meta": {"notes": list(context.notes), "adapted_targets": {}},
        }
        for fid in ordered_fids
    }

    for section_key in ("technical", "custom_mentions", "relevant_mentions"):
        pool = geo_pools.get(section_key) or []
        pool_idx = 0
        for fid in ordered_fids:
            fn = fn_by_id.get(fid) or {}
            base_targets = _category_targets(fn, templates)
            targets = adapted_category_targets(base_targets, context, fortnight_id=fid)
            if targets != base_targets:
                assignments[fid]["meta"]["adapted_targets"] = {
                    **assignments[fid]["meta"].get("adapted_targets", {}),
                    **{k: v for k, v in targets.items() if v != base_targets.get(k)},
                }
            need = int(targets.get(section_key) or 0)
            have = len(assignments[fid]["geo"].get(section_key) or [])
            while have < need and pool_idx < len(pool):
                assignments[fid]["geo"][section_key].append(pool[pool_idx])
                pool_idx += 1
                have += 1

    n_fn = len(ordered_fids)

    content_pool = _build_program_content_pool(ideas)
    _distribute_program_content_to_fortnights(
        entries=content_pool,
        ordered_fids=ordered_fids,
        assignments=assignments,
    )
    _ensure_preferred_content(templates, assignments, ordered_fids)
    _ensure_every_fortnight_has_tasks(assignments, geo_pools, ordered_fids)

    return assignments


def _assignment_row_task_count(row: Optional[Dict[str, Any]]) -> int:
    if not isinstance(row, dict):
        return 0
    n = 0
    geo = row.get("geo") if isinstance(row.get("geo"), dict) else {}
    for items in geo.values():
        if isinstance(items, list):
            n += len(items)
    for key in ("reddit", "youtube", "linkedin", "gmb", "social_media"):
        items = row.get(key)
        if isinstance(items, list):
            n += len(items)
    return n


def _maintenance_geo_check(fid: str, ordinal: int) -> Dict[str, Any]:
    titles = {
        "m6_q1": "Escalar el contenido que ya te está funcionando",
        "m6_q2": "Hacer la revisión trimestral de visibilidad IA",
    }
    title = titles.get(fid, "Revisar visibilidad IA y actualizar prompts")
    return {
        "id": f"maintain:{fid}:{ordinal}",
        "title": title,
        "playbook_title": title,
        "status": "fail",
        "summary": "Revisá el último análisis, reforzá lo que ya funciona y ajustá prompts o contenido débil.",
        "detail": "",
        "category": "technical",
        "relevance": 35,
    }


def _ensure_every_fortnight_has_tasks(
    assignments: Dict[str, Dict[str, Any]],
    geo_pools: Dict[str, List[Dict[str, Any]]],
    ordered_fids: List[str],
) -> None:
    """Asigna leftovers del análisis (incl. ya hechos) y rellena quincenas vacías."""
    used_ids: Set[str] = set()
    for fid in ordered_fids:
        row = assignments.get(fid) or {}
        geo = row.get("geo") if isinstance(row.get("geo"), dict) else {}
        for items in geo.values():
            for check in items or []:
                if isinstance(check, dict) and check.get("id"):
                    used_ids.add(str(check["id"]))

    leftovers: List[Tuple[str, Dict[str, Any]]] = []
    for key in ("technical", "custom_mentions", "relevant_mentions"):
        for check in geo_pools.get(key) or []:
            cid = str(check.get("id") or "")
            if not cid or cid in used_ids:
                continue
            leftovers.append((key, check))
            used_ids.add(cid)
    leftovers.sort(key=lambda pair: 1 if str(pair[1].get("status") or "").lower() == "pass" else 0)

    empty_fids = [fid for fid in ordered_fids if _assignment_row_task_count(assignments.get(fid)) == 0]
    for fid in empty_fids:
        if leftovers:
            key, check = leftovers.pop(0)
            assignments[fid]["geo"][key].append(check)
        else:
            assignments[fid]["geo"]["technical"].append(_maintenance_geo_check(fid, 1))

    if leftovers and ordered_fids:
        for idx, (key, check) in enumerate(leftovers):
            fid = ordered_fids[idx % len(ordered_fids)]
            assignments[fid]["geo"][key].append(check)


def _ensure_preferred_content(
    templates: Dict[str, Any],
    assignments: Dict[str, Dict[str, Any]],
    ordered_fids: List[str],
) -> None:
    """Quincenas con preferred_content (p. ej. mes 4 → Reddit en lugar de llms.txt)."""
    for month in templates.get("months") or []:
        if not isinstance(month, dict):
            continue
        for fn in month.get("fortnights") or []:
            if not isinstance(fn, dict):
                continue
            fid = str(fn.get("id") or "").strip()
            preferred = fn.get("preferred_content")
            if not fid or not isinstance(preferred, list):
                continue
            row = assignments.get(fid)
            if not isinstance(row, dict):
                continue
            wants_reddit = any(str(ch or "").strip().lower() == "reddit" for ch in preferred)
            if not wants_reddit or row.get("reddit"):
                continue
            donor_fid: Optional[str] = None
            try:
                fid_idx = ordered_fids.index(fid)
            except ValueError:
                fid_idx = -1
            for candidate in reversed(ordered_fids[:fid_idx]):
                cand_row = assignments.get(candidate)
                if isinstance(cand_row, dict) and cand_row.get("reddit"):
                    donor_fid = candidate
                    break
            if donor_fid:
                donor = assignments[donor_fid]
                row["reddit"] = list(donor.get("reddit") or [])
                donor["reddit"] = []
            else:
                channel_counts = _channel_assignment_counts(assignments)
                if channel_counts.get("reddit", 0) < _PROGRAM_MAX_CONTENT_PER_CHANNEL:
                    stub = _synthetic_content_idea("reddit", channel_counts.get("reddit", 0) + 1)
                    row["reddit"].append((_REDDIT_PLAYBOOK_SLOT, stub))


def _unique_reddit_ideas(pool: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen_orders: Set[int] = set()
    seen_threads: Set[str] = set()
    out: List[Dict[str, Any]] = []
    for idea in pool:
        order = int(idea.get("order") or 0)
        if order in seen_orders:
            continue
        thread_key = _reddit_thread_key(idea)
        if thread_key and thread_key in seen_threads:
            continue
        seen_orders.add(order)
        if thread_key:
            seen_threads.add(thread_key)
        out.append(idea)
    return out


def resolve_fortnight(
    *,
    fortnight_id: str,
    geo_cache: Optional[Dict[str, Any]],
    content_plan: Optional[Dict[str, Any]],
    done_map: Optional[Dict[str, bool]] = None,
    templates: Optional[Dict[str, Any]] = None,
    used_geo_ids: Optional[Set[str]] = None,
    used_content_orders: Optional[Set[int]] = None,
    used_reddit_threads: Optional[Set[str]] = None,
    pre_assigned: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Resuelve tareas concretas para una quincena."""
    tpl = templates or load_templates()
    found = _find_fortnight(tpl, fortnight_id)
    if not found:
        raise ValueError(f"Quincena desconocida: {fortnight_id}")
    month, fn = found
    done = dict(done_map) if isinstance(done_map, dict) else {}
    rules = _effective_selection_rules(fn, tpl)
    geo_used = used_geo_ids if used_geo_ids is not None else set()
    content_used = used_content_orders if used_content_orders is not None else set()
    reddit_threads_used = used_reddit_threads if used_reddit_threads is not None else set()

    def _content_available(idea: Dict[str, Any]) -> bool:
        if int(idea.get("order") or 0) in content_used:
            return False
        thread_key = _reddit_thread_key(idea)
        if thread_key and thread_key in reddit_threads_used:
            return False
        return True

    def _mark_content_used(idea: Dict[str, Any]) -> None:
        content_used.add(int(idea.get("order") or 0))
        thread_key = _reddit_thread_key(idea)
        if thread_key:
            reddit_threads_used.add(thread_key)

    def rule_for(task_type: str) -> str:
        return str(rules.get(task_type) or "")

    checks = filter_accionables_checks(
        _geo_checks_list(enrich_stored_geo_cache(geo_cache) if geo_cache else None)
    )
    ideas = _content_ideas(content_plan)
    targets = _category_targets(fn, tpl)
    tasks: List[Dict[str, Any]] = []
    selected_geo_checks: List[Dict[str, Any]] = []
    selected_content: Dict[str, List[Dict[str, Any]]] = _empty_content_integrated()
    notes: List[str] = []
    debug: Dict[str, Any] = {"pools": {}, "category_targets": targets}

    if isinstance(pre_assigned, dict):
        meta = pre_assigned.get("meta") if isinstance(pre_assigned.get("meta"), dict) else {}
        for note in meta.get("notes") or []:
            s = str(note or "").strip()
            if s and s not in notes:
                notes.append(s)
        assigned_geo = pre_assigned.get("geo") if isinstance(pre_assigned.get("geo"), dict) else {}
        for section_key in ("custom_mentions", "relevant_mentions", "technical"):
            task_type = "technical" if section_key == "technical" else "mention"
            picked = assigned_geo.get(section_key) if isinstance(assigned_geo.get(section_key), list) else []
            debug["pools"][f"geo_{section_key}"] = len(picked)
            start = len([t for t in tasks if t.get("source", {}).get("section") == section_key]) + 1
            for i, check in enumerate(picked):
                if not isinstance(check, dict):
                    continue
                selected_geo_checks.append(deepcopy(check))
                task = _task_from_geo_check(
                    templates=tpl,
                    fortnight_id=fortnight_id,
                    task_type=task_type,
                    check=check,
                    ordinal=start + i,
                    done_map=done,
                    selection_rule=rule_for(task_type) or f"geo:section={section_key}",
                )
                task["source"] = {**task.get("source", {}), "section": section_key}
                tasks.append(task)
        assigned_reddit = pre_assigned.get("reddit") if isinstance(pre_assigned.get("reddit"), list) else []
        debug["pools"]["content_reddit"] = len(assigned_reddit)
        start = 0
        for i, row in enumerate(assigned_reddit):
            if not isinstance(row, (list, tuple)) or len(row) != 2:
                continue
            slot, idea = row[0], row[1]
            if not isinstance(idea, dict):
                continue
            task = _task_from_content_idea(
                templates=tpl,
                fortnight_id=fortnight_id,
                task_type=str(slot),
                idea=idea,
                ordinal=start + i + 1,
                done_map=done,
                selection_rule=rule_for(str(slot)) or f"content:reddit,{slot}",
            )
            selected_content["reddit"].append(
                _enrich_content_idea_copy(
                    idea, playbook_task_id=task["id"], playbook_slot=str(slot), templates=tpl
                )
            )
            tasks.append(task)
        assigned_youtube = pre_assigned.get("youtube") if isinstance(pre_assigned.get("youtube"), list) else []
        debug["pools"]["content_youtube"] = len(assigned_youtube)
        for i, idea in enumerate(assigned_youtube):
            if not isinstance(idea, dict):
                continue
            task = _task_from_content_idea(
                templates=tpl,
                fortnight_id=fortnight_id,
                task_type="youtube",
                idea=idea,
                ordinal=i + 1,
                done_map=done,
                selection_rule=rule_for("youtube"),
            )
            selected_content["youtube"].append(
                _enrich_content_idea_copy(
                    idea, playbook_task_id=task["id"], playbook_slot="youtube", templates=tpl
                )
            )
            tasks.append(task)
        for channel in ("linkedin", "gmb", "social_media"):
            assigned = pre_assigned.get(channel) if isinstance(pre_assigned.get(channel), list) else []
            debug["pools"][f"content_{channel}"] = len(assigned)
            slot = _CONTENT_SLOT_BY_CHANNEL.get(channel, channel)
            for i, idea in enumerate(assigned):
                if not isinstance(idea, dict):
                    continue
                task = _task_from_content_idea(
                    templates=tpl,
                    fortnight_id=fortnight_id,
                    task_type=slot,
                    idea=idea,
                    ordinal=i + 1,
                    done_map=done,
                    selection_rule=rule_for(slot) or f"content:channel={channel}",
                )
                selected_content[channel].append(
                    _enrich_content_idea_copy(
                        idea, playbook_task_id=task["id"], playbook_slot=slot, templates=tpl
                    )
                )
                tasks.append(task)
    else:

        def append_geo_section(section_key: str, n: int) -> None:
            task_type = "technical" if section_key == "technical" else "mention"
            picked = _pick_section_checks(checks, section_key, n, geo_used)
            debug["pools"][f"geo_{section_key}"] = len(picked)
            start = len([t for t in tasks if t.get("source", {}).get("section") == section_key]) + 1
            for i, check in enumerate(picked):
                cid = str(check.get("id") or "")
                geo_used.add(cid)
                selected_geo_checks.append(deepcopy(check))
                task = _task_from_geo_check(
                    templates=tpl,
                    fortnight_id=fortnight_id,
                    task_type=task_type,
                    check=check,
                    ordinal=start + i,
                    done_map=done,
                    selection_rule=rule_for(task_type) or f"geo:section={section_key}",
                )
                task["source"] = {**task.get("source", {}), "section": section_key}
                tasks.append(task)
            if len(picked) < n:
                notes.append(
                    f"Solo {len(picked)}/{n} tareas en {section_key} "
                    f"(faltan checks en categoría o ya usados en quincenas anteriores)."
                )

        def append_youtube(n: int) -> None:
            pool = [i for i in _youtube_ideas(ideas) if _content_available(i)]
            debug["pools"]["content_youtube"] = len(pool)
            picked = pool[:n]
            start = len([t for t in tasks if t["task_type"] == "youtube"]) + 1
            for i, idea in enumerate(picked):
                _mark_content_used(idea)
                task = _task_from_content_idea(
                    templates=tpl,
                    fortnight_id=fortnight_id,
                    task_type="youtube",
                    idea=idea,
                    ordinal=start + i,
                    done_map=done,
                    selection_rule=rule_for("youtube"),
                )
                selected_content["youtube"].append(
                    _enrich_content_idea_copy(
                    idea, playbook_task_id=task["id"], playbook_slot="youtube", templates=tpl
                )
                )
                tasks.append(task)
            if len(picked) < n:
                notes.append(f"Solo {len(picked)}/{n} tareas YouTube desde plan de contenido.")

        def append_reddit(n: int) -> None:
            reddit_pool = _unique_reddit_ideas(
                [i for i in _channel_ideas(ideas, "reddit") if _content_available(i)]
            )
            debug["pools"]["content_reddit"] = len(reddit_pool)
            picked: List[Tuple[str, Dict[str, Any]]] = []
            for candidate in reddit_pool:
                if len(picked) >= n:
                    break
                thread_key = _reddit_thread_key(candidate)
                if thread_key and thread_key in reddit_threads_used:
                    continue
                order = int(candidate.get("order") or 0)
                if order in content_used:
                    continue
                picked.append((_REDDIT_PLAYBOOK_SLOT, candidate))
            start = len([t for t in tasks if str(t.get("task_type") or "").startswith("reddit")]) + 1
            for i, (slot, idea) in enumerate(picked):
                _mark_content_used(idea)
                task = _task_from_content_idea(
                    templates=tpl,
                    fortnight_id=fortnight_id,
                    task_type=slot,
                    idea=idea,
                    ordinal=start + i,
                    done_map=done,
                    selection_rule=rule_for(slot) or f"content:reddit,{slot}",
                )
                selected_content["reddit"].append(
                    _enrich_content_idea_copy(
                        idea, playbook_task_id=task["id"], playbook_slot=slot, templates=tpl
                    )
                )
                tasks.append(task)
            if len(picked) < n:
                notes.append(f"Solo {len(picked)}/{n} tareas Reddit desde plan de contenido.")

        for section_key in ("custom_mentions", "relevant_mentions", "technical"):
            n = targets.get(section_key, 0)
            if n > 0:
                append_geo_section(section_key, n)

        reddit_n = targets.get("reddit", 0)
        if reddit_n > 0:
            append_reddit(reddit_n)

        youtube_n = targets.get("youtube", 0)
        if youtube_n > 0 and not _fortnight_has_youtube_geo(selected_geo_checks):
            append_youtube(youtube_n)

    selected_geo_checks, selected_content, tasks = _dedupe_youtube_fortnight(
        selected_geo_checks, selected_content, tasks
    )

    done_count = sum(1 for t in tasks if t.get("status") in ("done", "done_auto"))
    pending = sum(1 for t in tasks if t.get("status") == "pending")
    auto = sum(1 for t in tasks if t.get("status") == "done_auto")

    return {
        "fortnight_id": fortnight_id,
        "index": fn.get("index"),
        "month": month.get("month"),
        "month_title": month.get("title"),
        "title": fn.get("title"),
        "focus": month.get("focus"),
        "draft": False,
        "tasks": tasks,
        "geo_sections": _attach_learn_to_geo_sections(build_geo_sections(selected_geo_checks), tpl),
        "content_integrated": {
            **selected_content,
            "extras": [],
        },
        "adaptation_notes": notes,
        "progress": {
            "done": done_count,
            "total": len(tasks),
            "pending": pending,
            "done_auto": auto,
        },
        "selection_debug": debug,
    }


def resolve_program(
    *,
    geo_cache: Optional[Dict[str, Any]],
    content_plan: Optional[Dict[str, Any]],
    done_map: Optional[Dict[str, bool]] = None,
    templates: Optional[Dict[str, Any]] = None,
    brand_context: Optional[BrandPlaybookContext] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Resuelve las 12 quincenas con reparto adaptado a la marca."""
    tpl = templates or load_templates()
    ctx = brand_context or build_brand_playbook_context(geo_cache)
    assignments = _build_round_robin_assignments(
        templates=tpl,
        geo_cache=geo_cache,
        content_plan=content_plan,
        brand_context=ctx,
    )
    all_fortnights: List[Dict[str, Any]] = []
    months_out: List[Dict[str, Any]] = []

    for month in tpl.get("months") or []:
        if not isinstance(month, dict):
            continue
        fortnights_resolved: List[Dict[str, Any]] = []
        for fn in month.get("fortnights") or []:
            if not isinstance(fn, dict) or not fn.get("id"):
                continue
            fid = str(fn["id"])
            resolved = resolve_fortnight(
                fortnight_id=fid,
                geo_cache=geo_cache,
                content_plan=content_plan,
                done_map=done_map,
                templates=tpl,
                pre_assigned=assignments.get(fid),
            )
            fortnights_resolved.append(resolved)
            all_fortnights.append(resolved)

        months_out.append(
            {
                "month": month.get("month"),
                "id": month.get("id"),
                "title": month.get("title"),
                "focus": month.get("focus"),
                "fortnights": fortnights_resolved,
            }
        )
    return months_out, all_fortnights


def _month_progress(fortnights: List[Dict[str, Any]]) -> Dict[str, int]:
    done = sum(int((f.get("progress") or {}).get("done") or 0) for f in fortnights)
    total = sum(int((f.get("progress") or {}).get("total") or 0) for f in fortnights)
    return {"done": done, "total": total}


def _program_progress(months_ui: List[Dict[str, Any]], unlocked: Set[str]) -> Dict[str, Any]:
    total = done = 0
    unlocked_total = unlocked_done = 0
    for month in months_ui:
        for fn in month.get("fortnights") or []:
            if not isinstance(fn, dict):
                continue
            p = fn.get("progress") if isinstance(fn.get("progress"), dict) else {}
            t = int(p.get("total") or 0)
            d = int(p.get("done") or 0)
            total += t
            done += d
            fid = str(fn.get("fortnight_id") or "")
            if fid in unlocked and not fn.get("blurred"):
                unlocked_total += t
                unlocked_done += d
    pct = round((done / total) * 100) if total else 0
    unlocked_pct = round((unlocked_done / unlocked_total) * 100) if unlocked_total else 0
    return {
        "done": done,
        "total": total,
        "pending": max(0, total - done),
        "percent": pct,
        "unlocked_done": unlocked_done,
        "unlocked_total": unlocked_total,
        "unlocked_pending": max(0, unlocked_total - unlocked_done),
        "unlocked_percent": unlocked_pct,
    }


def _citation_sources_from_scan(scan: Any) -> List[Dict[str, Any]]:
    if scan is None:
        return []
    sac = getattr(scan, "sources_analysis_cache", None)
    if not isinstance(sac, dict):
        return []
    raw = sac.get("sources")
    if not isinstance(raw, list):
        return []
    return [s for s in raw if isinstance(s, dict)]


def _scan_finished_without_error(scan: Any) -> bool:
    if scan is None or not getattr(scan, "finished_at", None):
        return False
    if str(getattr(scan, "execution_status", "") or "").lower() == "failed":
        return False
    sm = getattr(scan, "summary", None)
    return not (isinstance(sm, dict) and sm.get("error"))


def _citation_sources_from_raw(db: Any, scan: Any) -> List[Dict[str, Any]]:
    if db is None or scan is None:
        return []
    from app.dashboard.models import RawResponse, ScanResult

    rows = (
        db.query(RawResponse)
        .join(ScanResult, RawResponse.scan_result_id == ScanResult.id)
        .filter(ScanResult.scan_id == scan.id)
        .all()
    )
    out: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        for src in row.sources if isinstance(row.sources, list) else []:
            if not isinstance(src, dict):
                continue
            url = str(src.get("url") or "").strip()
            label = str(src.get("label") or "").strip()
            key = url or label
            if not key:
                continue
            prev = out.get(key)
            if not prev:
                providers = [row.provider] if getattr(row, "provider", None) else []
                out[key] = {
                    "url": url,
                    "label": label,
                    "title": label,
                    "description": str(src.get("description") or ""),
                    "citation_count": 1,
                    "relevance_score": 0.0,
                    "providers": providers,
                }
            else:
                prev["citation_count"] = int(prev.get("citation_count") or 0) + 1
    return list(out.values())


def _sources_for_scan(db: Any, scan: Any) -> List[Dict[str, Any]]:
    cached = _citation_sources_from_scan(scan)
    if cached:
        return cached
    return _citation_sources_from_raw(db, scan)


def merge_citation_sources(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Dedup by URL; keep the highest relevance and add citation counts across scans."""
    by_key: Dict[str, Dict[str, Any]] = {}
    for src in rows:
        if not isinstance(src, dict):
            continue
        url = str(src.get("url") or "").strip()
        key = url.casefold() or str(src.get("label") or "").strip().casefold()
        if not key:
            continue
        prev = by_key.get(key)
        if not prev:
            row = dict(src)
            try:
                row["citation_count"] = int(src.get("citation_count") or 0)
            except (TypeError, ValueError):
                row["citation_count"] = 0
            by_key[key] = row
            continue
        try:
            prev_rel = float(prev.get("relevance_score") or 0)
        except (TypeError, ValueError):
            prev_rel = 0.0
        try:
            new_rel = float(src.get("relevance_score") or 0)
        except (TypeError, ValueError):
            new_rel = 0.0
        if new_rel > prev_rel:
            keep = {**prev, **src}
        else:
            keep = dict(prev)
            if not (keep.get("label") or keep.get("title")):
                keep["label"] = src.get("label") or keep.get("label")
                keep["title"] = src.get("title") or keep.get("title")
        try:
            keep["citation_count"] = int(prev.get("citation_count") or 0) + int(src.get("citation_count") or 0)
        except (TypeError, ValueError):
            keep["citation_count"] = int(prev.get("citation_count") or 0)
        keep["relevance_score"] = max(prev_rel, new_rel)
        prev_prov = prev.get("providers") if isinstance(prev.get("providers"), list) else []
        src_prov = src.get("providers") if isinstance(src.get("providers"), list) else []
        merged_prov = []
        for p in list(prev_prov) + list(src_prov):
            if p and p not in merged_prov:
                merged_prov.append(p)
        if merged_prov:
            keep["providers"] = merged_prov[:8]
        by_key[key] = keep
    return list(by_key.values())


def citation_sources_for_brand(
    db: Any,
    brand_id: str,
    scan_id: Optional[str] = None,
    *,
    max_scans: int = 1,
) -> List[Dict[str, Any]]:
    """Fuentes citadas de hasta `max_scans` análisis con citas (salta fallidos/vacíos)."""
    if db is None or not brand_id:
        return []
    from app.dashboard.models import Scan

    sid = (scan_id or "").strip()
    if sid:
        scan = (
            db.query(Scan)
            .filter(Scan.id == sid, Scan.brand_id == brand_id, Scan.finished_at.isnot(None))
            .first()
        )
        return _sources_for_scan(db, scan)

    limit = max(1, int(max_scans or 1))
    candidates = (
        db.query(Scan)
        .filter(Scan.brand_id == brand_id, Scan.finished_at.isnot(None))
        .order_by(Scan.started_at.desc())
        .all()
    )
    collected: List[Dict[str, Any]] = []
    used = 0
    for cand in candidates:
        if not _scan_finished_without_error(cand):
            continue
        sources = _sources_for_scan(db, cand)
        if not sources:
            continue
        collected.extend(sources)
        used += 1
        if used >= limit:
            break
    if collected:
        return merge_citation_sources(collected)
    for cand in candidates:
        sources = _sources_for_scan(db, cand)
        if sources:
            return sources
    return []


def resolve_program_anchor_at(db: Any, brand_id: str) -> Optional[str]:
    """Fecha del primer análisis completado (ancla del calendario de semanas del playbook)."""
    if db is None or not brand_id:
        return None
    from app.dashboard.models import Scan

    row = (
        db.query(Scan)
        .filter(Scan.brand_id == brand_id, Scan.finished_at.isnot(None))
        .order_by(Scan.finished_at.asc())
        .first()
    )
    if row and row.finished_at:
        dt = row.finished_at
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    return None


def build_playbook_payload(
    *,
    brand_id: str,
    scan_id: Optional[str],
    geo_cache: Optional[Dict[str, Any]],
    content_plan: Optional[Dict[str, Any]],
    done_map: Optional[Dict[str, bool]],
    access: str = "paid",
    playbook_state: Optional[Dict[str, Any]] = None,
    notes_map: Optional[Dict[str, str]] = None,
    admin_preview: bool = False,
    brand: Any = None,
    persist_state: bool = False,
    db: Any = None,
    program_anchor_at: Optional[str] = None,
    visibility_pct: Optional[float] = None,
    domain_rating: Optional[float] = None,
    citation_sources: Optional[List[Dict[str, Any]]] = None,
    brand_domain: str = "",
) -> Dict[str, Any]:
    tpl = load_templates()
    access_norm = str(access or "paid").lower()
    if access_norm not in ("trial", "paid"):
        access_norm = "paid"
    state = playbook_state or {"active_fortnight_id": "m1_q1", "fortnight_started_at": datetime.now(timezone.utc).isoformat()}
    brand_context = build_brand_playbook_context(
        geo_cache,
        visibility_pct=visibility_pct,
        domain_rating=domain_rating,
        citation_sources=citation_sources,
        brand_domain=brand_domain,
    )
    months_raw, all_fortnights = resolve_program(
        geo_cache=geo_cache,
        content_plan=content_plan,
        done_map=done_map,
        templates=tpl,
        brand_context=brand_context,
    )
    unlocked = compute_unlocked_fortnights(
        access=access_norm,
        program_fortnights=all_fortnights,
        playbook_state=state,
        admin_preview=admin_preview,
        templates=tpl,
    )
    active_fid = str(state.get("active_fortnight_id") or "m1_q1")
    access_cfg = tpl.get("access") if isinstance(tpl.get("access"), dict) else {}
    trial_unlocked = set(access_cfg.get("trial_fortnights_unlocked") or ["m1_q1"])

    months_ui: List[Dict[str, Any]] = []
    for month in months_raw:
        fortnights_ui: List[Dict[str, Any]] = []
        for fn in month.get("fortnights") or []:
            fid = str(fn.get("fortnight_id") or "")
            is_unlocked = fid in unlocked
            is_active = fid == active_fid
            trial_blurred = access_norm == "trial" and fid not in trial_unlocked and not admin_preview
            show_tasks = is_unlocked or admin_preview or trial_blurred or access_norm == "paid"
            row = {
                "fortnight_id": fid,
                "index": fn.get("index"),
                "title": fn.get("title"),
                "month": fn.get("month"),
                "state": "active" if is_active else ("unlocked" if is_unlocked else "locked"),
                "locked": not is_unlocked,
                "blurred": trial_blurred,
                "progress": fn.get("progress"),
            }
            if show_tasks:
                row["geo_sections"] = fn.get("geo_sections") or []
                row["content_integrated"] = fn.get("content_integrated") or {**_empty_content_integrated(), "extras": []}
                row["adaptation_notes"] = fn.get("adaptation_notes") or []
            else:
                row["geo_sections"] = []
                row["content_integrated"] = {**_empty_content_integrated(), "extras": []}
                row["adaptation_notes"] = []
            fortnights_ui.append(row)

        progress = _month_progress(month.get("fortnights") or [])
        month_unlocked = any(not f.get("locked") for f in fortnights_ui)
        month_blurred = access_norm == "trial" and int(month.get("month") or 0) > 1 and not admin_preview
        months_ui.append(
            {
                "month": month.get("month"),
                "id": month.get("id"),
                "title": month.get("title"),
                "focus": month.get("focus"),
                "progress": progress,
                "locked": not month_unlocked and not admin_preview,
                "blurred": month_blurred,
                "fortnights": fortnights_ui,
            }
        )

    matrix = tpl.get("check_priority_matrix")
    final_state = state
    playbook_refreshed = bool(
        scan_id and str(state.get("last_resolved_scan_id") or "") != str(scan_id)
    )
    if persist_state and brand is not None:
        final_state = maybe_advance_playbook_state(brand, all_fortnights, scan_id)
        if db is not None:
            from sqlalchemy.orm.attributes import flag_modified

            brand.geo_playbook_state = final_state
            flag_modified(brand, "geo_playbook_state")
            db.add(brand)
            db.commit()

    anchor = program_anchor_at
    if not anchor and db is not None and brand is not None:
        anchor = resolve_program_anchor_at(db, str(getattr(brand, "id", brand_id)))
    if not anchor and isinstance(state, dict):
        anchor = state.get("fortnight_started_at")

    _embed_playbook_briefs_and_reddit_threads(months_ui, brand, db=db, citation_sources=citation_sources)

    return {
        "phase": tpl.get("phase", 1),
        "template_version": tpl.get("version"),
        "program_version": DATED_PLAYBOOK_PROGRAM_VERSION,
        "brand_id": brand_id,
        "scan_id": scan_id,
        "simulate_access": access_norm,
        "access_note": (
            "Trial: solo la primera quincena desbloqueada. El resto visible con blur hasta upgrade."
            if access_norm == "trial"
            else "Plan pago: todas las quincenas visibles; desbloqueo progresivo para marcar tareas."
        ),
        "unlock_rules": deepcopy(tpl.get("unlock_rules") or {}),
        "playbook_state": final_state,
        "active_fortnight_id": str(final_state.get("active_fortnight_id") or active_fid),
        "unlocked_fortnight_ids": sorted(unlocked),
        "program_progress": _program_progress(months_ui, unlocked),
        "months": months_ui,
        "geo_actionables_done": deepcopy(done_map) if isinstance(done_map, dict) else {},
        "geo_actionables_notes": deepcopy(notes_map) if isinstance(notes_map, dict) else {},
        "check_priority_matrix": deepcopy(matrix) if isinstance(matrix, dict) else {},
        "learn_by_task_type": deepcopy(tpl.get("learn_by_task_type") or {}),
        "next_pending_task": find_next_pending_task(months_ui, done_map, str(final_state.get("active_fortnight_id") or active_fid)),
        "playbook_refreshed": playbook_refreshed,
        "program_anchor_at": anchor,
        "adaptation_summary": {
            "visibility_pct": brand_context.visibility_pct,
            "domain_rating": brand_context.domain_rating,
            "audit_overall": brand_context.audit_overall,
            "pillar_scores": brand_context.pillar_scores,
            "platform_relevance": brand_context.platform_relevance,
            "platform_weights": brand_context.platform_weights,
            "ugc_citation_counts": brand_context.ugc_citation_counts,
            "ugc_from_citations": brand_context.ugc_from_citations,
            "blocked_llm_count": brand_context.blocked_llm_count,
            "urgent_check_ids": sorted(brand_context.urgent_check_ids),
            "notes": brand_context.notes,
        },
    }


def apply_ios_companion_playbook(payload: Dict[str, Any]) -> Dict[str, Any]:
    """iOS companion: mes 1 sin blur ni CTA de upgrade. Un plan web no desbloquea el playbook pago."""
    months_out: List[Dict[str, Any]] = []
    unlocked_ids: List[str] = []
    for month in payload.get("months") or []:
        if int(month.get("month") or 0) != 1:
            continue
        fortnights = []
        for fn in month.get("fortnights") or []:
            if fn.get("blurred"):
                continue
            row = {**fn, "blurred": False}
            fortnights.append(row)
            fid = str(row.get("fortnight_id") or "")
            if fid and not row.get("locked"):
                unlocked_ids.append(fid)
        months_out.append({**month, "blurred": False, "locked": False, "fortnights": fortnights})
    payload["months"] = months_out
    payload["simulate_access"] = "trial"
    payload["ios_companion"] = True
    payload["access_note"] = "iOS companion: first month only. No in-app upgrades."
    if unlocked_ids:
        payload["unlocked_fortnight_ids"] = sorted(set(unlocked_ids))
    return payload


def _embed_playbook_briefs_in_ui(months_ui: List[Dict[str, Any]], brand: Any) -> None:
    """Adjunta briefs cacheados a ítems de contenido para que el cliente los muestre al volver."""
    if brand is None or not months_ui:
        return
    from app.dashboard.playbook_content_brief import _load_brief_cache, _sanitize_brief_for_client

    briefs = _load_brief_cache(brand)
    if not briefs:
        return
    for month in months_ui:
        if not isinstance(month, dict):
            continue
        for fn in month.get("fortnights") or []:
            if not isinstance(fn, dict):
                continue
            content = fn.get("content_integrated")
            if not isinstance(content, dict):
                continue
            for ch in ("reddit", "youtube", "linkedin", "gmb", "social_media"):
                for item in content.get(ch) or []:
                    if not isinstance(item, dict):
                        continue
                    tid = str(item.get("playbook_task_id") or "")
                    row = briefs.get(tid)
                    if not isinstance(row, dict):
                        continue
                    cached = row.get("brief")
                    if isinstance(cached, dict):
                        item["playbook_brief"] = _sanitize_brief_for_client(cached)
                        if ch == "reddit":
                            if cached.get("thread_url") and not item.get("thread_url"):
                                item["thread_url"] = cached["thread_url"]
                            if cached.get("thread_title") and not item.get("thread_title"):
                                item["thread_title"] = cached["thread_title"]


def _embed_playbook_briefs_and_reddit_threads(
    months_ui: List[Dict[str, Any]], brand: Any, db: Any = None, citation_sources: Optional[List[Dict[str, Any]]] = None
) -> None:
    _embed_playbook_briefs_in_ui(months_ui, brand)
    if brand is not None:
        from app.dashboard.playbook_content_brief import attach_reddit_threads_to_playbook_ui

        attach_reddit_threads_to_playbook_ui(months_ui, brand, db=db, citation_sources=citation_sources)


def preview_geo_playbook(
    *,
    brand_id: str,
    scan_id: Optional[str],
    fortnight_id: str = "",
    geo_cache: Optional[Dict[str, Any]],
    content_plan: Optional[Dict[str, Any]],
    done_map: Optional[Dict[str, bool]],
    simulate_access: str = "paid",
    admin_preview: bool = True,
    visibility_pct: Optional[float] = None,
    domain_rating: Optional[float] = None,
    citation_sources: Optional[List[Dict[str, Any]]] = None,
    brand_domain: str = "",
) -> Dict[str, Any]:
    """Preview admin / product del programa completo."""
    access = str(simulate_access or "paid").lower()
    if access not in ("trial", "paid"):
        access = "paid"
    payload = build_playbook_payload(
        brand_id=brand_id,
        scan_id=scan_id,
        geo_cache=geo_cache,
        content_plan=content_plan,
        done_map=done_map,
        access=access,
        admin_preview=admin_preview,
        visibility_pct=visibility_pct,
        domain_rating=domain_rating,
        citation_sources=citation_sources,
        brand_domain=brand_domain,
    )
    payload["admin_preview"] = admin_preview
    return payload


def geo_actionables_done_map(brand: Any) -> Dict[str, bool]:
    raw = getattr(brand, "geo_actionables_done", None) if brand is not None else None
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, bool] = {}
    for k, v in raw.items():
        if not k or not isinstance(k, str):
            continue
        if v is True or v == "true" or v == 1:
            out[str(k)[:220]] = True
        elif v is False or v == "false" or v == 0:
            out[str(k)[:220]] = False
    return out


def geo_actionables_notes_map(brand: Any) -> Dict[str, str]:
    raw = getattr(brand, "geo_actionables_notes", None) if brand is not None else None
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, str] = {}
    for k, v in raw.items():
        if not k or not isinstance(k, str):
            continue
        s = str(v or "").strip()
        if s:
            out[str(k)[:220]] = s[:2000]
    return out
