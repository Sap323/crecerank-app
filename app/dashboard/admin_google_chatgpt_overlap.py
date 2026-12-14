"""
Admin testing: Experimento 5 — overlap Google orgánico vs citas ChatGPT (ES).

Panel aditivo (no toca ES/EN). Una job = una oleada. Cloro fuerza web search;
no hay condición search_off.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import math
import os
import re
import threading
import time
import traceback
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from app.dashboard.admin_bulk_prompt_test import (
    _iter_normalized_sources,
    build_admin_testing_async_payload,
)
from app.dashboard.analytics import extract_recommended_brands_openai
from app.dashboard.cloro_api import CloroPoolTimeout, run_queries_concurrent
from app.dashboard.cloro_async import is_cloro_concurrency_or_rate_limit
from app.dashboard import dataforseo_client as dfs
from app.dashboard.experiment_url_norm import (
    domains_match,
    hostname_from_url,
    normalize_url,
    split_raw_normalized,
    url_match_key,
)
from app.dashboard.scan_api_costs import pricing_config
from app.dashboard.source_insights import heuristic_url_category
from app.prompt_limits import clamp_analysis_prompt_text, prompt_text_validation_error

logger = logging.getLogger(__name__)

JOB_TYPE = "google_chatgpt_overlap"
MAX_INTENTIONS = 150
CLORO_LOCATION = "ES"
DFS_LOCATION_CODE = 2724  # Spain (DataForSEO)
DFS_LANGUAGE = "es"
SERP_DEPTH = 100
SERP_MIN_ORGANIC = 20
SERP_MAX_ATTEMPTS = 3
SERP_BACKOFF_BASE_SEC = 2.0
# Máx. corridas Cloro en vuelo (bajo el plan 20). La cola procesa toda la wave.
_CLORO_INFLIGHT = 15
_CHUNK_SIZE = _CLORO_INFLIGHT  # alias para estimaciones / compat
_CLORO_RATE_LIMIT_ATTEMPTS = 3
_PAGE_FETCH_WORKERS = 12
_PAGE_FETCH_TIMEOUT_SEC = 15.0
SERP_MENTIONS_TOP_N = 10
# Soft deadline: 24h desde la 1.ª captura. No aborta; marca deadline_exceeded.
_WAVE_DEADLINE_SEC = float(os.getenv("ADMIN_GCO_WAVE_DEADLINE_SEC", str(24 * 3600)))
_JOB_TTL_SEC = 7200
_JOBS_MAX_STORED = 60
_HEARTBEAT_INTERVAL_SEC = 30.0
_HEARTBEAT_STALE_SEC = float(os.getenv("ADMIN_GCO_JOB_HEARTBEAT_STALE_SEC", "300"))
_ORPHAN_JOB_ERROR = (
    "El experimento se interrumpió (reinicio o reciclado del servidor). "
    "Podés reanudarlo: se saltan las corridas ya completadas."
)
_DISCARDABLE_STATUSES = frozenset({"interrupted", "failed", "incomplete", "completed"})
_RESUMABLE_STATUSES = frozenset({"interrupted", "failed", "incomplete"})
_TERMINAL_CAPTURE_STATUSES = frozenset(
    {"completed", "incomplete", "interrupted", "failed", "discarded"}
)
_LISTICLE_RE = re.compile(
    r"(mejor(?:es)?|best|top[\s\-_]?\d*|vs\.?|comparativa|alternativas|ranking)",
    re.I,
)
# Filas separadoras de tablas markdown (|---|:---:|)
_MD_TABLE_SEP_ROW = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$")


def normalize_response_text_tables(text: str) -> str:
    """
    Evita celdas pegadas al aplanar tablas ChatGPT.
    - Si hay pipes: reescribe filas como ``| celda | celda |``.
    - Si ya vino aplanado (sin pipes): inserta `` | `` en colisiones CamelCase
      típicas de tablas (p.ej. ``AIPeec`` → ``AI | Peec``, ``marketingRastrea``).
    """
    if not text:
        return ""
    lines = str(text).splitlines()
    out_lines: List[str] = []
    for line in lines:
        if line.count("|") >= 2:
            stripped = line.strip()
            if _MD_TABLE_SEP_ROW.match(stripped):
                out_lines.append(line)
                continue
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            out_lines.append("| " + " | ".join(cells) + " |")
        else:
            out_lines.append(line)
    s = "\n".join(out_lines)
    if "|" not in s:
        s = re.sub(r"(AI)([A-ZÁÉÍÓÚÑ][a-záéíóúñ])", r"\1 | \2", s)
        s = re.sub(r"([a-záéíóúñ0-9])([A-ZÁÉÍÓÚÑ])", r"\1 | \2", s)
    return s

_jobs_lock = threading.Lock()
_jobs: Dict[str, Dict[str, Any]] = {}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_iso_dt(value: Any):
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def _public_job_view(job: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in job.items() if not k.startswith("_")}


def _purge_old_jobs() -> None:
    now = time.time()
    stale = [jid for jid, j in _jobs.items() if now - float(j.get("_ts", now)) > _JOB_TTL_SEC]
    for jid in stale:
        _jobs.pop(jid, None)


def _jobs_dir() -> Path:
    raw = (os.getenv("ADMIN_GCO_EXPERIMENT_JOBS_DIR") or "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    return Path(__file__).resolve().parents[2] / "data" / "admin_google_chatgpt_overlap_jobs"


def _truthy_piloto(val: Any) -> bool:
    s = str(val or "").strip().lower()
    return s in ("1", "true", "yes", "y", "si", "sí", "piloto", "pilot")


def parse_intentions_csv(csv_text: str) -> List[Dict[str, Any]]:
    text = (csv_text or "").strip()
    if not text:
        raise ValueError("Pegá el CSV de intenciones (pair_id,categoria,tipo,prompt_es).")
    # Detect delimiter
    sample = text[:2048]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        delim = dialect.delimiter
    except csv.Error:
        delim = ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    if not reader.fieldnames:
        raise ValueError("CSV sin cabecera.")
    fields = { (f or "").strip().lower(): f for f in reader.fieldnames if f }
    required = ("pair_id", "categoria", "tipo", "prompt_es")
    for req in required:
        if req not in fields:
            raise ValueError(
                f"Falta columna {req!r}. Esperado: pair_id,categoria,tipo,prompt_es[,piloto]."
            )
    out: List[Dict[str, Any]] = []
    seen: Set[int] = set()
    for i, row in enumerate(reader, start=2):
        if not row or not any((v or "").strip() for v in row.values()):
            continue
        try:
            pair_id = int(str(row[fields["pair_id"]]).strip())
        except (TypeError, ValueError) as e:
            raise ValueError(f"Línea {i}: pair_id inválido.") from e
        if pair_id in seen:
            raise ValueError(f"Línea {i}: pair_id duplicado ({pair_id}).")
        seen.add(pair_id)
        prompt = clamp_analysis_prompt_text(str(row[fields["prompt_es"]] or ""))
        if not prompt:
            raise ValueError(f"Línea {i}: prompt_es vacío.")
        err = prompt_text_validation_error(prompt, line_index_1based=i)
        if err:
            raise ValueError(f"Línea {i}: {err}")
        piloto_col = fields.get("piloto")
        piloto = _truthy_piloto(row.get(piloto_col)) if piloto_col else False
        out.append(
            {
                "pair_id": pair_id,
                "categoria": str(row[fields["categoria"]] or "").strip(),
                "tipo": str(row[fields["tipo"]] or "").strip(),
                "prompt_es": prompt,
                "piloto": piloto,
            }
        )
    if not out:
        raise ValueError("El CSV no tiene filas de intenciones.")
    if len(out) > MAX_INTENTIONS:
        raise ValueError(f"Máximo {MAX_INTENTIONS} intenciones.")
    out.sort(key=lambda x: int(x["pair_id"]))
    return out


def hash_intentions(intentions: List[Dict[str, Any]]) -> str:
    canonical = [
        {
            "pair_id": int(it["pair_id"]),
            "categoria": it.get("categoria") or "",
            "tipo": it.get("tipo") or "",
            "prompt_es": it.get("prompt_es") or "",
            "piloto": bool(it.get("piloto")),
        }
        for it in sorted(intentions, key=lambda x: int(x["pair_id"]))
    ]
    blob = json.dumps(canonical, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def estimate_run_cost(*, chatgpt_tasks: int, serp_tasks: int) -> Dict[str, Any]:
    pc = pricing_config()
    n = max(0, int(chatgpt_tasks))
    s = max(0, int(serp_tasks))
    credits_avg = float(pc.get("cloro_credits_avg_per_request") or 5.0)
    usd_per_1k = float(pc.get("cloro_usd_per_1000_credits") or 0.40)
    credits = n * credits_avg
    usd = (credits / 1000.0) * usd_per_1k if n else 0.0
    try:
        sec_per_chunk = float(os.getenv("ADMIN_GCO_SEC_PER_CHUNK_ESTIMATE", "75") or 75)
    except (TypeError, ValueError):
        sec_per_chunk = 75.0
    chunks = math.ceil(n / _CHUNK_SIZE) if n else 0
    # ~2.5s por SERP orientativo
    eta_sec = int(math.ceil(chunks * sec_per_chunk + s * 2.5)) if (n or s) else 0
    return {
        "chatgpt_tasks": n,
        "serp_tasks": s,
        "task_count": n + s,
        "credits_estimate": round(credits, 2),
        "usd_estimate": round(usd, 4),
        "eta_sec_estimate": eta_sec,
        "eta_sec_estimate_high": int(math.ceil(eta_sec * 1.6)) if eta_sec else 0,
        "pricing": {
            "cloro_credits_avg_per_request": credits_avg,
            "cloro_usd_per_1000_credits": usd_per_1k,
            "chunk_size": _CHUNK_SIZE,
            "cloro_inflight_max": _CLORO_INFLIGHT,
            "note": "SERP vía DataForSEO (costo aparte de créditos Cloro).",
        },
    }


def _normalize_official_domain(domain: Any) -> str:
    raw = str(domain or "").strip()
    if not raw:
        return ""
    if "://" in raw or "/" in raw:
        return hostname_from_url(raw)
    return raw.lower().removeprefix("www.")


def normalize_brand_dictionary(raw: Optional[Dict[str, Any]]) -> Dict[str, Dict[str, str]]:
    """
    alias → {canonical, domain?}.
    Acepta legado alias→"canónico" (str) o alias→{canonical|brand, domain?}.
    """
    out: Dict[str, Dict[str, str]] = {}
    for k, v in (raw or {}).items():
        alias = str(k or "").strip()
        if not alias:
            continue
        if isinstance(v, str):
            canon = v.strip()
            if not canon:
                continue
            out[alias] = {"canonical": canon, "domain": ""}
            continue
        if isinstance(v, dict):
            canon = str(v.get("canonical") or v.get("brand") or v.get("canon") or "").strip()
            if not canon:
                continue
            dom = _normalize_official_domain(v.get("domain") or v.get("dominio") or "")
            out[alias] = {"canonical": canon, "domain": dom}
    return out


def lookup_brand_dictionary(
    brand: str, dictionary: Dict[str, Dict[str, str]]
) -> Optional[Dict[str, str]]:
    """Resuelve alias o canónico → {canonical, domain}."""
    raw = (brand or "").strip()
    if not raw or not dictionary:
        return None
    if raw in dictionary:
        return dict(dictionary[raw])
    lower_map = {k.lower(): entry for k, entry in dictionary.items()}
    if raw.lower() in lower_map:
        return dict(lower_map[raw.lower()])
    # Match by canonical name (case-insensitive)
    for entry in dictionary.values():
        if (entry.get("canonical") or "").strip().lower() == raw.lower():
            return dict(entry)
    # Fuzzy contains on aliases (longest first)
    for alias, entry in sorted(dictionary.items(), key=lambda kv: -len(kv[0])):
        if alias.lower() in raw.lower() or raw.lower() in alias.lower():
            return dict(entry)
    return None


def apply_brand_dictionary(
    raw_brand: str, dictionary: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Normaliza marca con el diccionario.
    Returns: {canonical, domain, has_domain, matched}.
    """
    raw = (raw_brand or "").strip()
    bdict = normalize_brand_dictionary(dictionary) if dictionary else {}
    if not raw:
        return {"canonical": "", "domain": "", "has_domain": False, "matched": False}
    entry = lookup_brand_dictionary(raw, bdict)
    if not entry:
        return {"canonical": raw, "domain": "", "has_domain": False, "matched": False}
    dom = _normalize_official_domain(entry.get("domain") or "")
    return {
        "canonical": (entry.get("canonical") or raw).strip() or raw,
        "domain": dom,
        "has_domain": bool(dom),
        "matched": True,
    }


def validate_overlap_request(
    csv_text: str,
    *,
    experiment_label: str,
    wave: int,
    pilot_only: bool = False,
    brand_dictionary: Optional[Dict[str, Any]] = None,
    brand_dictionary_version: str = "v0",
) -> Dict[str, Any]:
    intentions = parse_intentions_csv(csv_text)
    label = (experiment_label or "").strip()
    if not label:
        raise ValueError("Ingresá experiment_label (ej. exp5-oleada).")
    if len(label) > 120:
        raise ValueError("experiment_label máx. 120 caracteres.")
    try:
        w = int(wave)
    except (TypeError, ValueError) as e:
        raise ValueError("wave debe ser 1, 2 o 3.") from e
    if w not in (1, 2, 3):
        raise ValueError("wave debe ser 1, 2 o 3.")
    selected = [it for it in intentions if (not pilot_only or it.get("piloto"))]
    if not selected:
        raise ValueError(
            "Modo piloto: no hay intenciones con piloto=1/true. Marcá filas o desactivá piloto."
        )
    intentions_hash = hash_intentions(intentions)
    chatgpt_n = len(selected)
    serp_n = len(selected)
    task_count = chatgpt_n + serp_n
    bdict = normalize_brand_dictionary(brand_dictionary)
    return {
        "intentions": intentions,
        "intentions_frozen": intentions,
        "intentions_hash": intentions_hash,
        "selected_intentions": selected,
        "pair_count": len(selected),
        "pair_count_total": len(intentions),
        "task_count": task_count,
        "experiment_label": label,
        "wave": w,
        "pilot_only": bool(pilot_only),
        "location": CLORO_LOCATION,
        "brand_dictionary": bdict,
        "brand_dictionary_version": (brand_dictionary_version or "v0").strip()[:64] or "v0",
        "estimate": estimate_run_cost(chatgpt_tasks=chatgpt_n, serp_tasks=serp_n),
    }


def preview_overlap_experiment(
    csv_text: str,
    *,
    experiment_label: str,
    wave: int,
    pilot_only: bool = False,
) -> Dict[str, Any]:
    v = validate_overlap_request(
        csv_text, experiment_label=experiment_label, wave=wave, pilot_only=pilot_only
    )
    return {
        "pair_count": v["pair_count"],
        "pair_count_total": v["pair_count_total"],
        "task_count": v["task_count"],
        "experiment_label": v["experiment_label"],
        "wave": v["wave"],
        "pilot_only": v["pilot_only"],
        "intentions_hash": v["intentions_hash"],
        "location": v["location"],
        "estimate": v["estimate"],
        "sample_intentions": v["selected_intentions"][:3],
    }


# --- SERP parsing -----------------------------------------------------------------


def _aio_ref_url(node: Dict[str, Any]) -> str:
    url = (node.get("url") or node.get("link") or "").strip()
    if url.startswith("http"):
        return url
    if url.startswith("//"):
        return "https:" + url
    domain = (node.get("domain") or node.get("source") or "").strip()
    if domain and "." in domain and " " not in domain:
        host = domain.lower().removeprefix("www.")
        if not host.startswith("http"):
            return "https://" + host
    return url if url else ""


def _collect_aio_urls(item: Dict[str, Any]) -> List[Dict[str, str]]:
    """
    Extrae citas AIO desde references (top-level y por elemento).
    DFS documenta references[] con type=ai_overview_reference {url, domain, title, source}.
    Si el overview es async y no se pidió load_async_ai_overview, references viene vacío.
    """
    out: List[Dict[str, str]] = []

    def _add_from_ref(node: Any) -> None:
        if not isinstance(node, dict):
            return
        url = _aio_ref_url(node)
        if not url:
            return
        title = (
            (node.get("title") or node.get("source") or node.get("domain") or "")
        ).strip()
        out.append({"url": url, "title": title})

    def _walk_refs(node: Any) -> None:
        if isinstance(node, dict):
            refs = node.get("references")
            if isinstance(refs, list):
                for ref in refs:
                    _add_from_ref(ref)
            # Elementos anidados (ai_overview_element, expanded, etc.)
            nested = node.get("items")
            if isinstance(nested, list):
                for child in nested:
                    _walk_refs(child)
            # Algunos payloads anidan components
            comps = node.get("components")
            if isinstance(comps, list):
                for child in comps:
                    _walk_refs(child)
        elif isinstance(node, list):
            for x in node:
                _walk_refs(x)

    _walk_refs(item)

    # Fallback: cualquier URL http en el bloque (por si cambia el schema)
    if not out:

        def _walk_any(node: Any) -> None:
            if isinstance(node, dict):
                url = _aio_ref_url(node)
                if url.startswith("http"):
                    title = (node.get("title") or node.get("domain") or "").strip()
                    out.append({"url": url, "title": title})
                for v in node.values():
                    _walk_any(v)
            elif isinstance(node, list):
                for x in node:
                    _walk_any(x)

        _walk_any(item)

    seen: Set[str] = set()
    deduped: List[Dict[str, str]] = []
    for e in out:
        key = url_match_key(e["url"])
        if not key or key in seen:
            continue
        seen.add(key)
        deduped.append(e)
    return deduped


def parse_serp_capture(serp: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Orgánicos 1..N (máx depth) + AIO flag/citas. Ads/especiales no entran al ranking."""
    organic: List[Dict[str, Any]] = []
    aio_shown = False
    aio_async_empty = False
    aio_citations: List[Dict[str, Any]] = []
    if not serp or not isinstance(serp, dict):
        return {
            "organic": organic,
            "aio_shown": False,
            "aio_async_empty": False,
            "aio_citations": aio_citations,
            "serp_results": [],
        }
    items = serp.get("items")
    if not isinstance(items, list):
        items = []
    for it in items:
        if not isinstance(it, dict):
            continue
        t = str(it.get("type") or "").lower()
        # Solo el bloque top-level ai_overview (no elementos anidados sueltos)
        if t == "ai_overview" or t == "knowledge_graph_ai_overview_item":
            aio_shown = True
            cites = _collect_aio_urls(it)
            if not cites and it.get("asynchronous_ai_overview") is True:
                aio_async_empty = True
            for cite in cites:
                raw, norm, domain = split_raw_normalized(cite["url"])
                title = cite.get("title") or ""
                aio_citations.append(
                    {
                        "position": None,
                        "url": raw,
                        "url_normalized": norm,
                        "domain": domain,
                        "title": title,
                        "page_type": classify_page_type(raw, title) if raw else "",
                        "is_aio_citation": True,
                        "page_text": "",
                    }
                )
            continue
        if t != "organic":
            continue
        raw_url = (it.get("url") or "").strip()
        if not raw_url:
            continue
        raw, norm, domain = split_raw_normalized(raw_url)
        if not domain and it.get("domain"):
            domain = str(it.get("domain") or "").strip().lower().removeprefix("www.")
        title = (it.get("title") or it.get("extended_title") or "").strip()
        organic.append(
            {
                "position": len(organic) + 1,
                "url": raw,
                "url_normalized": norm,
                "domain": domain,
                "title": title,
                "page_type": classify_page_type(raw, title),
                "is_aio_citation": False,
                "page_text": "",
            }
        )
        if len(organic) >= SERP_DEPTH:
            break
    serp_results = list(organic) + list(aio_citations)
    return {
        "organic": organic,
        "aio_shown": aio_shown,
        "aio_async_empty": aio_async_empty,
        "aio_citations": aio_citations,
        "serp_results": serp_results,
        "organic_count": len(organic),
    }


def classify_page_type(url: str, title: str = "", brand_domain: str = "") -> str:
    cat = heuristic_url_category(url, [], brand_domain=brand_domain or "")
    blob = f"{url} {title}"
    if _LISTICLE_RE.search(blob):
        return "listicle"
    if cat in ("corporate", "own_brand"):
        return "pagina_marca"
    if cat == "ugc":
        return "foro_ugc"
    if cat == "editorial":
        return "prensa"
    return "otro"


# --- ChatGPT citations ------------------------------------------------------------


def _classify_status(res: Dict[str, Any]) -> str:
    if res.get("success"):
        return "ok"
    err = str(res.get("error") or "").strip().lower()
    if err in (
        "empty_result_text",
        "no result",
        "async_empty_response",
        "aio_not_shown",
    ):
        return "no_answer"
    return "failed"


def _extract_model_version_raw(res: Dict[str, Any]) -> str:
    for key in ("model", "model_version", "modelVersion", "model_id", "modelId"):
        v = res.get(key)
        if isinstance(v, str) and v.strip():
            return v.strip()
    extracts = res.get("cloro_extracts")
    if isinstance(extracts, dict):
        for key in ("model", "model_version", "modelVersion"):
            v = extracts.get(key)
            if isinstance(v, str) and v.strip():
                return v.strip()
    return ""


def resolve_model_version(res: Dict[str, Any]) -> str:
    exposed = _extract_model_version_raw(res if isinstance(res, dict) else {})
    return exposed or "not_exposed"


def build_chatgpt_citations(res: Dict[str, Any]) -> List[Dict[str, Any]]:
    citations: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    sources = _iter_normalized_sources((res or {}).get("sources") or [])
    for src in sources:
        url = (src.get("url") or "").strip()
        if not url:
            continue
        key = url_match_key(url)
        if key and key in seen:
            continue
        if key:
            seen.add(key)
        raw, norm, domain = split_raw_normalized(url)
        citations.append(
            {
                "citation_position": int(src.get("position") or len(citations) + 1),
                "cited_url_raw": raw,
                "cited_url_normalized": norm,
                "cited_domain": domain,
            }
        )
    for i, c in enumerate(citations, start=1):
        c["citation_position"] = i
    return citations


# --- Metrics ----------------------------------------------------------------------


def compute_pair_metrics(
    *,
    chatgpt_run: Optional[Dict[str, Any]],
    serp_run: Optional[Dict[str, Any]],
    brand_dictionary: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    cites = list((chatgpt_run or {}).get("citations") or [])
    organic = [
        r
        for r in ((serp_run or {}).get("serp_results") or [])
        if not r.get("is_aio_citation")
    ]
    top10 = organic[:10]
    top100 = organic[:100]
    top10_keys = {url_match_key(r.get("url_normalized") or r.get("url") or "") for r in top10}
    top100_keys = {url_match_key(r.get("url_normalized") or r.get("url") or "") for r in top100}
    top10_keys.discard("")
    top100_keys.discard("")
    top10_domains = {(r.get("domain") or "").lower() for r in top10 if r.get("domain")}

    n = len(cites) or 0
    in10 = in100 = in10_dom = 0
    for c in cites:
        key = url_match_key(c.get("cited_url_normalized") or c.get("cited_url_raw") or "")
        dom = (c.get("cited_domain") or "").lower()
        hit10 = bool(key and key in top10_keys)
        hit100 = bool(key and key in top100_keys)
        if hit10:
            in10 += 1
        if hit100:
            in100 += 1
        if dom and (dom in top10_domains or any(domains_match(dom, d) for d in top10_domains)):
            in10_dom += 1

    def _pct(num: int, den: int) -> Optional[float]:
        if den <= 0:
            return None
        return round(100.0 * num / den, 2)

    bdict = normalize_brand_dictionary(brand_dictionary)
    brands = list((chatgpt_run or {}).get("brands_recommended") or [])
    mentions = list((serp_run or {}).get("brand_mentions_serp") or [])
    mention_brands = {
        (m.get("brand_normalized") or "").strip().lower()
        for m in mentions
        if m.get("brand_normalized")
    }

    directo = 0
    indirecto = 0
    brands_with_domain = 0
    brands_sin_dominio: List[str] = []
    for b in brands:
        bname = (b.get("brand_normalized") or b.get("brand_raw") or "").strip()
        # Dominio oficial solo desde diccionario (no el guess de OpenAI).
        resolved = apply_brand_dictionary(b.get("brand_raw") or bname, bdict)
        if not resolved.get("has_domain") and bname:
            resolved2 = apply_brand_dictionary(bname, bdict)
            if resolved2.get("has_domain"):
                resolved = resolved2
        bdom = (resolved.get("domain") or "").strip()
        if not bdom and (b.get("domain_source") or "") == "dictionary":
            bdom = _normalize_official_domain(b.get("domain") or "")
        if bdom:
            brands_with_domain += 1
            if any(domains_match(bdom, d) for d in top10_domains):
                directo += 1
        else:
            label = bname or (b.get("brand_raw") or "").strip() or "?"
            brands_sin_dominio.append(label)
            logger.info(
                "Marca sin dominio asignado (fuera de matching marca↔SERP): %s",
                label,
            )
        if bname.lower() in mention_brands:
            indirecto += 1

    nb = len(brands)
    return {
        "citations_total": n,
        "citations_in_top10_pct": _pct(in10, n),
        "citations_in_top100_pct": _pct(in100, n),
        "citations_domain_in_top10_pct": _pct(in10_dom, n),
        "citations_no_encontrado_pct": _pct(max(0, n - in100), n) if n else None,
        "brands_total": nb,
        "brands_with_domain": brands_with_domain,
        "brands_sin_dominio": brands_sin_dominio,
        "brands_sin_dominio_count": len(brands_sin_dominio),
        "camino_directo_pct": _pct(directo, brands_with_domain),
        "camino_indirecto_pct": _pct(indirecto, nb),
        "aio_shown": bool((serp_run or {}).get("aio_shown")),
        "chatgpt_status": (chatgpt_run or {}).get("status"),
        "serp_status": (serp_run or {}).get("status"),
    }


def recompute_metrics(job: Dict[str, Any]) -> Dict[str, Any]:
    runs = list((job.get("summary") or {}).get("runs") or job.get("runs") or [])
    bdict = job.get("brand_dictionary") or {}
    by_pair: Dict[int, Dict[str, Any]] = {}
    for r in runs:
        pid = int(r.get("pair_id") or 0)
        slot = by_pair.setdefault(pid, {"chatgpt": None, "serp": None, "categoria": r.get("categoria")})
        if r.get("engine") == "chatgpt":
            slot["chatgpt"] = r
        elif r.get("engine") == "google":
            slot["serp"] = r
    metrics: List[Dict[str, Any]] = []
    sin_dom_all: List[str] = []
    for pid in sorted(by_pair.keys()):
        slot = by_pair[pid]
        m = compute_pair_metrics(
            chatgpt_run=slot["chatgpt"],
            serp_run=slot["serp"],
            brand_dictionary=bdict,
        )
        m["pair_id"] = pid
        m["categoria"] = slot.get("categoria") or ""
        for name in m.get("brands_sin_dominio") or []:
            sin_dom_all.append(f"pair{pid}:{name}")
        metrics.append(m)
    return {
        "by_pair": metrics,
        "brands_sin_dominio": sorted(set(sin_dom_all)),
        "brands_sin_dominio_count": len(set(sin_dom_all)),
    }


def compute_brand_stability(jobs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Overlap de marcas recomendadas entre oleadas (mismo pair_id)."""
    # wave -> pair_id -> set(brands)
    waves: Dict[int, Dict[int, Set[str]]] = {}
    hashes = set()
    labels = set()
    for job in jobs:
        if (job.get("status") or "") == "discarded":
            continue
        hashes.add(job.get("intentions_hash") or "")
        labels.add(job.get("experiment_label") or "")
        w = int(job.get("wave") or 0)
        if w not in (1, 2, 3):
            continue
        runs = list((job.get("summary") or {}).get("runs") or job.get("runs") or [])
        for r in runs:
            if r.get("engine") != "chatgpt" or r.get("status") != "ok":
                continue
            pid = int(r.get("pair_id") or 0)
            brands = {
                (b.get("brand_normalized") or b.get("brand_raw") or "").strip().lower()
                for b in (r.get("brands_recommended") or [])
                if (b.get("brand_normalized") or b.get("brand_raw"))
            }
            brands.discard("")
            waves.setdefault(w, {})[pid] = brands
    if len(hashes - {""}) > 1:
        return {"error": "Las oleadas no comparten el mismo intentions_hash."}
    wave_ids = sorted(waves.keys())
    if len(wave_ids) < 2:
        return {"error": "Hacen falta al menos 2 oleadas completadas.", "waves": wave_ids}

    pair_ids = set()
    for wmap in waves.values():
        pair_ids |= set(wmap.keys())
    rows = []
    for pid in sorted(pair_ids):
        sets = [waves.get(w, {}).get(pid, set()) for w in wave_ids]
        inter = set.intersection(*sets) if sets else set()
        union = set.union(*sets) if sets else set()
        jaccard = round(len(inter) / len(union), 4) if union else None
        rows.append(
            {
                "pair_id": pid,
                "waves": wave_ids,
                "intersection_count": len(inter),
                "union_count": len(union),
                "jaccard": jaccard,
                "brands_intersection": sorted(inter),
            }
        )
    return {
        "experiment_label": next(iter(labels)) if labels else "",
        "intentions_hash": next(iter(hashes)) if hashes else "",
        "waves": wave_ids,
        "by_pair": rows,
    }


# --- CSV export -------------------------------------------------------------------


def _sorted_runs(runs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    def key(r: Dict[str, Any]):
        return (
            int(r.get("pair_id") or 0),
            0 if r.get("engine") == "google" else 1,
            int(r.get("wave") or r.get("repetition_number") or 0),
            str(r.get("run_id") or ""),
        )

    return sorted(runs, key=key)


def build_runs_csv(runs: List[Dict[str, Any]], *, job: Optional[Dict[str, Any]] = None) -> str:
    header = [
        "run_id",
        "experiment_label",
        "pair_id",
        "categoria",
        "prompt_text",
        "engine",
        "condition",
        "model_version",
        "repetition_number",
        "wave",
        "executed_at",
        "location",
        "location_code",
        "language_code",
        "status",
        "citations_count",
        "aio_shown",
        "organic_count",
        "serp_attempts",
        "credits_charged",
        "error",
        "error_detail",
        "wave_first_capture_at",
        "wave_last_capture_at",
        "deadline_exceeded",
    ]
    job = job or {}
    first_at, last_at = _capture_window_from_runs(runs)
    first_at = str(job.get("first_capture_at") or first_at or "")
    last_at = str(job.get("last_capture_at") or last_at or "")
    exceeded = "true" if job.get("deadline_exceeded") else "false"
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    for row in _sorted_runs(runs):
        aio = row.get("aio_shown")
        if isinstance(aio, bool):
            aio_s = "true" if aio else "false"
        else:
            aio_s = aio if aio is not None else "n/a"
        w.writerow(
            [
                row.get("run_id", ""),
                row.get("experiment_label", ""),
                row.get("pair_id", ""),
                row.get("categoria", ""),
                row.get("prompt_text", ""),
                row.get("engine", ""),
                row.get("condition", ""),
                row.get("model_version", ""),
                row.get("repetition_number", ""),
                row.get("wave", ""),
                row.get("executed_at", ""),
                row.get("location", ""),
                row.get("location_code", "") if row.get("location_code") is not None else "",
                row.get("language_code", "") if row.get("language_code") is not None else "",
                row.get("status", ""),
                row.get("citations_count", 0),
                aio_s,
                row.get("organic_count", "") if row.get("organic_count") is not None else "",
                row.get("serp_attempts", "") if row.get("serp_attempts") is not None else "",
                row.get("credits_charged", ""),
                row.get("error", "") or "",
                row.get("error_detail", "") or "",
                first_at,
                last_at,
                exceeded,
            ]
        )
    return buf.getvalue()


def _capture_window_from_runs(runs: List[Dict[str, Any]]) -> Tuple[str, str]:
    times: List[str] = []
    for r in runs or []:
        t = (r.get("executed_at") or "").strip()
        if t:
            times.append(t)
    if not times:
        return "", ""
    return min(times), max(times)


def build_citations_csv(runs: List[Dict[str, Any]]) -> str:
    header = [
        "run_id",
        "pair_id",
        "condition",
        "repetition_number",
        "citation_position",
        "cited_url_raw",
        "cited_url_normalized",
        "cited_domain",
        "wave",
    ]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    for row in _sorted_runs(runs):
        if row.get("engine") != "chatgpt":
            continue
        for c in row.get("citations") or []:
            w.writerow(
                [
                    row.get("run_id", ""),
                    row.get("pair_id", ""),
                    row.get("condition", "search_on"),
                    row.get("repetition_number", ""),
                    c.get("citation_position", ""),
                    c.get("cited_url_raw", ""),
                    c.get("cited_url_normalized", ""),
                    c.get("cited_domain", ""),
                    row.get("wave", ""),
                ]
            )
    return buf.getvalue()


def build_serp_results_csv(runs: List[Dict[str, Any]]) -> str:
    header = [
        "pair_id",
        "wave",
        "position",
        "url",
        "domain",
        "title",
        "page_type",
        "is_aio_citation",
    ]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    rows_out: List[Tuple] = []
    for row in _sorted_runs(runs):
        if row.get("engine") != "google":
            continue
        for s in row.get("serp_results") or []:
            rows_out.append(
                (
                    int(row.get("pair_id") or 0),
                    int(row.get("wave") or 0),
                    0 if s.get("is_aio_citation") else int(s.get("position") or 0),
                    1 if s.get("is_aio_citation") else 0,
                    s.get("url") or "",
                    s.get("domain") or "",
                    s.get("title") or "",
                    s.get("page_type") or "",
                    "true" if s.get("is_aio_citation") else "false",
                    "" if s.get("is_aio_citation") else s.get("position"),
                )
            )
    rows_out.sort(key=lambda t: (t[0], t[1], t[3], t[2], t[4]))
    for t in rows_out:
        w.writerow([t[0], t[1], t[9] if t[9] != "" else "", t[4], t[5], t[6], t[7], t[8]])
    return buf.getvalue()


def build_brands_recommended_csv(runs: List[Dict[str, Any]]) -> str:
    header = [
        "run_id",
        "pair_id",
        "condition",
        "repetition_number",
        "brand_normalized",
        "brand_raw",
        "appearance_order",
        "wave",
    ]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    for row in _sorted_runs(runs):
        if row.get("engine") != "chatgpt":
            continue
        brands = sorted(
            row.get("brands_recommended") or [],
            key=lambda b: int(b.get("appearance_order") or 0),
        )
        for b in brands:
            w.writerow(
                [
                    row.get("run_id", ""),
                    row.get("pair_id", ""),
                    row.get("condition", "search_on"),
                    row.get("repetition_number", ""),
                    b.get("brand_normalized", ""),
                    b.get("brand_raw", ""),
                    b.get("appearance_order", ""),
                    row.get("wave", ""),
                ]
            )
    return buf.getvalue()


def build_brand_mentions_serp_csv(runs: List[Dict[str, Any]]) -> str:
    header = [
        "pair_id",
        "wave",
        "serp_position",
        "url",
        "brand_normalized",
        "mention_count",
    ]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    rows_out: List[Tuple] = []
    for row in _sorted_runs(runs):
        if row.get("engine") != "google":
            continue
        for m in row.get("brand_mentions_serp") or []:
            rows_out.append(
                (
                    int(row.get("pair_id") or 0),
                    int(row.get("wave") or 0),
                    int(m.get("serp_position") or 0),
                    m.get("url") or "",
                    m.get("brand_normalized") or "",
                    int(m.get("mention_count") or 0),
                )
            )
    rows_out.sort(key=lambda t: (t[0], t[1], t[2], t[4]))
    for t in rows_out:
        w.writerow(list(t))
    return buf.getvalue()


def build_responses_csv(runs: List[Dict[str, Any]]) -> str:
    header = ["run_id", "pair_id", "wave", "response_text"]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    for row in _sorted_runs(runs):
        if row.get("engine") != "chatgpt":
            continue
        w.writerow(
            [
                row.get("run_id", ""),
                row.get("pair_id", ""),
                row.get("wave", ""),
                row.get("response_text", "") or "",
            ]
        )
    return buf.getvalue()


def build_export_zip(job: Dict[str, Any]) -> bytes:
    if (job.get("status") or "") == "discarded":
        raise ValueError("Job descartado: no se exporta. Usá el job completo de la oleada.")
    runs = list((job.get("summary") or {}).get("runs") or job.get("runs") or [])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("runs.csv", "\ufeff" + build_runs_csv(runs, job=job))
        zf.writestr("citations.csv", "\ufeff" + build_citations_csv(runs))
        zf.writestr("serp_results.csv", "\ufeff" + build_serp_results_csv(runs))
        zf.writestr("brands_recommended.csv", "\ufeff" + build_brands_recommended_csv(runs))
        zf.writestr("brand_mentions_serp.csv", "\ufeff" + build_brand_mentions_serp_csv(runs))
        zf.writestr("responses.csv", "\ufeff" + build_responses_csv(runs))
    return buf.getvalue()


# --- Persistence (mirror ES/EN) ---------------------------------------------------


def _job_list_row_from_payload(data: Dict[str, Any]) -> Dict[str, Any]:
    progress = data.get("progress") or {}
    return {
        "job_id": data.get("job_id"),
        "status": data.get("status"),
        "experiment_label": data.get("experiment_label"),
        "wave": data.get("wave"),
        "pilot_only": data.get("pilot_only"),
        "intentions_hash": data.get("intentions_hash"),
        "pair_count": data.get("pair_count"),
        "task_count": data.get("task_count"),
        "created_at": data.get("created_at"),
        "finished_at": data.get("finished_at"),
        "warning": data.get("warning"),
        "progress": progress,
        "completed_count": progress.get("completed"),
        "failed_count": progress.get("failed"),
        "pending_count": progress.get("pending"),
        "brand_dictionary_version": data.get("brand_dictionary_version"),
        "deadline_exceeded": bool(data.get("deadline_exceeded")),
        "first_capture_at": data.get("first_capture_at"),
        "last_capture_at": data.get("last_capture_at"),
        "discarded_at": data.get("discarded_at"),
        "discard_reason": data.get("discard_reason"),
    }


def _save_job_db(job: Dict[str, Any]) -> None:
    import app.auth.models  # noqa: F401
    import app.billing.models  # noqa: F401
    from app.database import SessionLocal
    from app.dashboard.models import AdminGoogleChatgptOverlapJob

    jid = (job.get("job_id") or "").strip()
    if not jid:
        return
    payload = _public_job_view(job)
    db = SessionLocal()
    try:
        row = db.get(AdminGoogleChatgptOverlapJob, jid)
        if row is None:
            row = AdminGoogleChatgptOverlapJob(job_id=jid, data=payload)
            db.add(row)
        else:
            row.data = payload
        row.status = str(payload.get("status") or "queued")
        row.experiment_label = str(payload.get("experiment_label") or "")[:128] or None
        row.pair_count = payload.get("pair_count")
        row.task_count = payload.get("task_count")
        row.created_at = _parse_iso_dt(payload.get("created_at"))
        row.finished_at = _parse_iso_dt(payload.get("finished_at"))
        db.commit()
        _trim_db_jobs(db)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _trim_db_jobs(db) -> None:
    from app.dashboard.models import AdminGoogleChatgptOverlapJob

    rows = (
        db.query(AdminGoogleChatgptOverlapJob.job_id)
        .order_by(
            AdminGoogleChatgptOverlapJob.finished_at.desc().nullslast(),
            AdminGoogleChatgptOverlapJob.created_at.desc().nullslast(),
        )
        .offset(_JOBS_MAX_STORED)
        .all()
    )
    stale_ids = [r[0] for r in rows]
    if stale_ids:
        db.query(AdminGoogleChatgptOverlapJob).filter(
            AdminGoogleChatgptOverlapJob.job_id.in_(stale_ids)
        ).delete(synchronize_session=False)
        db.commit()


def _load_job_db(job_id: str) -> Optional[Dict[str, Any]]:
    import app.auth.models  # noqa: F401
    import app.billing.models  # noqa: F401
    from app.database import SessionLocal
    from app.dashboard.models import AdminGoogleChatgptOverlapJob

    jid = (job_id or "").strip()
    if not jid:
        return None
    db = SessionLocal()
    try:
        row = db.get(AdminGoogleChatgptOverlapJob, jid)
        if not row or not isinstance(row.data, dict):
            return None
        return dict(row.data)
    finally:
        db.close()


def _list_jobs_db(*, limit: int) -> List[Dict[str, Any]]:
    import app.auth.models  # noqa: F401
    import app.billing.models  # noqa: F401
    from app.database import SessionLocal
    from app.dashboard.models import AdminGoogleChatgptOverlapJob

    db = SessionLocal()
    try:
        rows = (
            db.query(AdminGoogleChatgptOverlapJob)
            .order_by(
                AdminGoogleChatgptOverlapJob.finished_at.desc().nullslast(),
                AdminGoogleChatgptOverlapJob.created_at.desc().nullslast(),
            )
            .limit(max(1, min(limit, 100)))
            .all()
        )
        out: List[Dict[str, Any]] = []
        for row in rows:
            if isinstance(row.data, dict):
                out.append(_job_list_row_from_payload(row.data))
        return out
    finally:
        db.close()


def _trim_persisted_jobs(root: Path) -> None:
    files = sorted(root.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for p in files[_JOBS_MAX_STORED:]:
        try:
            p.unlink(missing_ok=True)
        except OSError:
            pass


def _persist_job(job: Dict[str, Any]) -> None:
    jid = (job.get("job_id") or "").strip()
    if not jid:
        return
    try:
        _save_job_db(job)
    except Exception:
        logger.warning("No se pudo persistir admin gco job %s en DB", jid[:8], exc_info=True)
    try:
        root = _jobs_dir()
        root.mkdir(parents=True, exist_ok=True)
        payload = _public_job_view(job)
        (root / f"{jid}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=0),
            encoding="utf-8",
        )
        _trim_persisted_jobs(root)
    except Exception:
        logger.warning("No se pudo persistir admin gco job %s en disco", jid[:8], exc_info=True)


def _load_persisted_job(job_id: str) -> Optional[Dict[str, Any]]:
    jid = (job_id or "").strip()
    if not jid:
        return None
    path = _jobs_dir() / f"{jid}.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        logger.warning("No se pudo leer admin gco job %s", jid[:8], exc_info=True)
        return None


def _list_jobs_from_files(*, limit: int) -> List[Dict[str, Any]]:
    root = _jobs_dir()
    if not root.is_dir():
        return []
    files = sorted(root.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    out: List[Dict[str, Any]] = []
    for path in files[: max(1, min(limit, 100))]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        out.append(_job_list_row_from_payload({**data, "job_id": data.get("job_id") or path.stem}))
    return out


def _update_job_fields(job_id: str, **fields: Any) -> Optional[Dict[str, Any]]:
    jid = (job_id or "").strip()
    if not jid:
        return None
    with _jobs_lock:
        job = _jobs.get(jid)
        if not job:
            return None
        job.update(fields)
        job["_ts"] = time.time()
        snapshot = dict(job)
    _persist_job(snapshot)
    return snapshot


def _progress_counts(runs: List[Dict[str, Any]], task_count: int) -> Dict[str, Any]:
    completed = 0
    failed = 0
    for r in runs:
        st = r.get("status")
        if st == "ok":
            completed += 1
        elif st in ("failed", "no_answer"):
            failed += 1
    terminal = completed + failed
    pending = max(0, int(task_count) - terminal)
    return {
        "phase": "running" if pending else "done",
        "completed": completed,
        "failed": failed,
        "pending": pending,
        "total": int(task_count),
        "done": terminal,
    }


def _normalize_job_progress(job: Dict[str, Any]) -> Dict[str, Any]:
    runs = list((job.get("summary") or {}).get("runs") or job.get("runs") or [])
    task_count = int(job.get("task_count") or 0)
    job["progress"] = _progress_counts(runs, task_count)
    return job


def _job_is_live(job_id: str) -> bool:
    with _jobs_lock:
        job = _jobs.get(job_id)
        if not job:
            return False
        return job.get("status") in ("queued", "running")


def _resolve_stale_job(data: Dict[str, Any]) -> Dict[str, Any]:
    job = _normalize_job_progress(dict(data))
    status = job.get("status")
    if status not in ("queued", "running"):
        return job
    jid = str(job.get("job_id") or "")
    if _job_is_live(jid):
        return job
    hb = _parse_iso_dt(job.get("heartbeat_at"))
    stale = True
    if hb is not None:
        age = (datetime.now(timezone.utc) - hb.astimezone(timezone.utc)).total_seconds()
        stale = age > _HEARTBEAT_STALE_SEC
    if stale:
        job["status"] = "interrupted"
        job["error"] = _ORPHAN_JOB_ERROR
        job["finished_at"] = job.get("finished_at") or _now_iso()
        _persist_job({**job, "_ts": time.time()})
    return job


# --- Execution --------------------------------------------------------------------


def _run_key(pair_id: int, engine: str, wave: int) -> str:
    return f"{pair_id}|{engine}|{wave}"


def _intention_meta(intentions: List[Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
    return {int(it["pair_id"]): it for it in intentions}


def _format_run_error_detail(res: Dict[str, Any]) -> str:
    """HTTP + body Cloro o traceback local; nunca dejar failed mudo."""
    parts: List[str] = []
    http_status = res.get("http_status")
    if http_status is not None and str(http_status).strip():
        parts.append(f"HTTP {http_status}")
    detail = res.get("error_detail") or res.get("error") or ""
    if detail:
        parts.append(str(detail).strip())
    body = res.get("error_body") or res.get("response_body") or ""
    if body and str(body).strip() not in (str(detail).strip(),):
        parts.append(str(body).strip()[:1500])
    tb = res.get("traceback") or ""
    if tb:
        parts.append(str(tb).strip()[:1500])
    out = " | ".join(p for p in parts if p)
    return out[:4000]


def _res_is_rate_limited(res: Dict[str, Any]) -> bool:
    detail = _format_run_error_detail(res) or str(res.get("error") or "")
    http_status = res.get("http_status")
    try:
        http_i = int(http_status) if http_status is not None else None
    except (TypeError, ValueError):
        http_i = None
    return is_cloro_concurrency_or_rate_limit(http_status=http_i, message=detail)


def _page_cache_dir() -> Path:
    raw = (os.getenv("ADMIN_GCO_PAGE_CACHE_DIR") or "").strip()
    if raw:
        return Path(raw)
    return Path(__file__).resolve().parents[2] / "data" / "admin_gco_page_cache"


def _page_cache_path(url_normalized: str) -> Path:
    digest = hashlib.sha256((url_normalized or "").encode("utf-8")).hexdigest()
    return _page_cache_dir() / f"{digest}.json"


def load_page_cache(url_normalized: str) -> Optional[Dict[str, Any]]:
    path = _page_cache_path(url_normalized)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def save_page_cache(
    url_normalized: str,
    *,
    page_text: str,
    page_type: str,
    page_fetch_error: Optional[str],
    brand_dictionary_version: Optional[str] = None,
) -> None:
    if not (url_normalized or "").strip():
        return
    try:
        d = _page_cache_dir()
        d.mkdir(parents=True, exist_ok=True)
        payload = {
            "url_normalized": url_normalized,
            "page_text": (page_text or "")[:50000],
            "page_type": page_type or "",
            "page_fetch_error": page_fetch_error,
            "brand_dictionary_version": brand_dictionary_version or "",
            "fetched_at": _now_iso(),
        }
        _page_cache_path(url_normalized).write_text(
            json.dumps(payload, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception as e:
        logger.warning("page cache save failed %s: %s", (url_normalized or "")[:80], e)


def _build_serp_run(
    *,
    run_id: str,
    experiment_label: str,
    intention: Dict[str, Any],
    wave: int,
    capture: Dict[str, Any],
    status: str,
    error: Optional[str] = None,
    attempts: int = 1,
) -> Dict[str, Any]:
    aio = bool(capture.get("aio_shown"))
    organic_count = int(capture.get("organic_count") or len(capture.get("organic") or []))
    return {
        "run_id": run_id,
        "experiment_label": experiment_label,
        "pair_id": int(intention["pair_id"]),
        "categoria": intention.get("categoria") or "",
        "tipo": intention.get("tipo") or "",
        "prompt_text": intention.get("prompt_es") or "",
        "engine": "google",
        "condition": "serp",
        "model_version": "n/a",
        "repetition_number": wave,
        "wave": wave,
        "executed_at": _now_iso(),
        "location": CLORO_LOCATION,
        "location_code": DFS_LOCATION_CODE,
        "language_code": DFS_LANGUAGE,
        "status": status,
        "citations_count": 0,
        "aio_shown": aio,
        "aio_async_empty": bool(capture.get("aio_async_empty")),
        "organic_count": organic_count,
        "serp_attempts": attempts,
        "credits_charged": None,
        "error": error,
        "error_detail": (str(error).strip()[:4000] if error else ""),
        "serp_results": capture.get("serp_results") or [],
        "brand_mentions_serp": [],
        "response_text": "",
        "citations": [],
        "brands_recommended": [],
    }


def _build_chatgpt_run(
    *,
    run_id: str,
    experiment_label: str,
    intention: Dict[str, Any],
    wave: int,
    res: Dict[str, Any],
) -> Dict[str, Any]:
    raw = res if isinstance(res, dict) else {}
    citations = build_chatgpt_citations(raw) if raw.get("success") else []
    status = _classify_status(raw)
    credits = raw.get("credits_charged")
    if credits is None and isinstance(raw.get("credits"), dict):
        credits = raw["credits"].get("creditsCharged") or raw["credits"].get("credits_charged")
    err = raw.get("error")
    err_detail = _format_run_error_detail(raw)
    if status != "ok" and not err_detail:
        err_detail = str(err or status or "failed")
    return {
        "run_id": run_id,
        "experiment_label": experiment_label,
        "pair_id": int(intention["pair_id"]),
        "categoria": intention.get("categoria") or "",
        "tipo": intention.get("tipo") or "",
        "prompt_text": intention.get("prompt_es") or "",
        "engine": "chatgpt",
        "condition": "search_on",
        "model_version": resolve_model_version(raw),
        "repetition_number": wave,
        "wave": wave,
        "executed_at": (raw.get("completed_at") or "").strip() or _now_iso(),
        "location": CLORO_LOCATION,
        "location_code": None,
        "language_code": None,
        "status": status,
        "citations_count": len(citations),
        "aio_shown": "n/a",
        "organic_count": None,
        "serp_attempts": None,
        "credits_charged": credits,
        "error": err,
        "error_detail": err_detail,
        "response_text": normalize_response_text_tables(raw.get("text") or ""),
        "citations": citations,
        "brands_recommended": [],
        "serp_results": [],
        "brand_mentions_serp": [],
        "cloro_task_id": raw.get("cloro_task_id"),
    }


def _serp_is_weak(status: str, organic_count: int) -> bool:
    if status != "ok":
        return True
    return int(organic_count or 0) < SERP_MIN_ORGANIC


def _capture_serp_once(prompt: str) -> Tuple[Dict[str, Any], str, Optional[str]]:
    if not dfs.configured():
        return parse_serp_capture(None), "failed", "DataForSEO no configurado"
    try:
        # Standard + poll-until-ready (depth 100 + AIO): Live intermitente por timeout/carga.
        serp = dfs.serp_google_organic(
            prompt,
            DFS_LOCATION_CODE,
            DFS_LANGUAGE,
            SERP_DEPTH,
            load_async_ai_overview=True,
            method="standard",
        )
    except Exception as e:
        logger.warning("SERP DataForSEO error: %s", e)
        return parse_serp_capture(None), "failed", str(e)
    if not serp:
        return parse_serp_capture(None), "failed", "serp_empty"
    capture = parse_serp_capture(serp)
    if not capture["organic"] and not capture["aio_shown"]:
        return capture, "failed", "serp_no_organic"
    return capture, "ok", None


def _capture_serp(
    prompt: str,
    *,
    max_attempts: int = SERP_MAX_ATTEMPTS,
) -> Tuple[Dict[str, Any], str, Optional[str], int]:
    """Reintentos con backoff. Devuelve (capture, status, error, attempts_used)."""
    last_capture: Dict[str, Any] = parse_serp_capture(None)
    last_status = "failed"
    last_err: Optional[str] = "not_attempted"
    attempts = 0
    n = max(1, int(max_attempts))
    for i in range(n):
        attempts = i + 1
        if i > 0:
            delay = SERP_BACKOFF_BASE_SEC * (2 ** (i - 1))
            logger.info("SERP retry %s/%s after %.1fs for %r", attempts, n, delay, (prompt or "")[:80])
            time.sleep(delay)
        capture, status, err = _capture_serp_once(prompt)
        last_capture, last_status, last_err = capture, status, err
        organic_n = int(capture.get("organic_count") or len(capture.get("organic") or []))
        if status == "ok" and organic_n >= SERP_MIN_ORGANIC:
            return capture, status, err, attempts
        logger.warning(
            "SERP attempt %s/%s weak status=%s organic=%s err=%s prompt=%r",
            attempts,
            n,
            status,
            organic_n,
            err,
            (prompt or "")[:80],
        )
    # Último intento: si hay algo de orgánico ok pero shallow, marcar ok con warning en error
    organic_n = int(last_capture.get("organic_count") or len(last_capture.get("organic") or []))
    if last_status == "ok" and organic_n > 0:
        return (
            last_capture,
            "ok",
            f"serp_shallow:{organic_n}<{SERP_MIN_ORGANIC}",
            attempts,
        )
    return last_capture, last_status if last_status != "ok" else "failed", last_err, attempts


def _organic_count_from_run(row: Dict[str, Any]) -> int:
    if row.get("organic_count") is not None:
        try:
            return int(row.get("organic_count"))
        except (TypeError, ValueError):
            pass
    return len([s for s in (row.get("serp_results") or []) if not s.get("is_aio_citation")])


def _weak_serp_pair_ids(runs: List[Dict[str, Any]]) -> List[int]:
    out: List[int] = []
    for r in runs:
        if r.get("engine") != "google":
            continue
        if _serp_is_weak(str(r.get("status") or ""), _organic_count_from_run(r)):
            out.append(int(r.get("pair_id") or 0))
    return sorted({p for p in out if p})


def _execute_overlap_job(job_id: str) -> Dict[str, Any]:
    if not (os.getenv("CLORO_API_KEY") or "").strip():
        raise RuntimeError("CLORO_API_KEY no configurada.")

    with _jobs_lock:
        job = _jobs.get(job_id)
        if not job:
            raise RuntimeError("Job no encontrado en memoria.")
        selected = list(job.get("selected_intentions") or [])
        wave = int(job.get("wave") or 1)
        experiment_label = str(job.get("experiment_label") or "")
        task_count = int(job.get("task_count") or 0)
        existing_runs = list((job.get("summary") or {}).get("runs") or job.get("runs") or [])
        first_capture_at = (job.get("first_capture_at") or "").strip() or None
        last_capture_at = (job.get("last_capture_at") or "").strip() or None
        deadline_exceeded = bool(job.get("deadline_exceeded"))

    meta = _intention_meta(selected)
    runs_by_key: Dict[str, Dict[str, Any]] = {}
    done_keys: Set[str] = set()
    for row in existing_runs:
        engine = str(row.get("engine") or "")
        status = str(row.get("status") or "")
        key = _run_key(int(row.get("pair_id") or 0), engine, int(row.get("wave") or 0))
        # ChatGPT ok/no_answer se conservan; failed se reintenta.
        if engine == "chatgpt":
            if status in ("ok", "no_answer"):
                done_keys.add(key)
                runs_by_key[key] = row
            continue
        # SERP: solo ok se conserva. failed / ausente → pendiente (reintento).
        if status == "ok":
            done_keys.add(key)
            runs_by_key[key] = row

    if not first_capture_at or not last_capture_at:
        f0, l0 = _capture_window_from_runs(existing_runs)
        first_capture_at = first_capture_at or (f0 or None)
        last_capture_at = last_capture_at or (l0 or None)

    # Phase 1: SERP
    serp_pending = [
        it for it in selected if _run_key(int(it["pair_id"]), "google", wave) not in done_keys
    ]
    chatgpt_pending = [
        it for it in selected if _run_key(int(it["pair_id"]), "chatgpt", wave) not in done_keys
    ]

    try:
        wave_deadline_sec = float(_WAVE_DEADLINE_SEC)
    except (TypeError, ValueError):
        wave_deadline_sec = float(24 * 3600)
    wave_deadline_sec = max(3600.0, wave_deadline_sec)

    t0 = time.monotonic()
    scan_id = f"admin-gco:{job_id}"

    def _soft_deadline_passed() -> bool:
        if not first_capture_at:
            return False
        start_dt = _parse_iso_dt(first_capture_at)
        if start_dt is None:
            return False
        age = (datetime.now(timezone.utc) - start_dt.astimezone(timezone.utc)).total_seconds()
        return age >= wave_deadline_sec

    def _note_capture_time(executed_at: str) -> None:
        nonlocal first_capture_at, last_capture_at, deadline_exceeded
        ts = (executed_at or "").strip() or _now_iso()
        fields: Dict[str, Any] = {}
        if not first_capture_at:
            first_capture_at = ts
            fields["first_capture_at"] = ts
        last_capture_at = ts
        fields["last_capture_at"] = ts
        if not deadline_exceeded and _soft_deadline_passed():
            deadline_exceeded = True
            fields["deadline_exceeded"] = True
            fields["deadline_exceeded_at"] = _now_iso()
            warn = (
                f"deadline_exceeded: la oleada superó {int(wave_deadline_sec / 3600)}h "
                f"desde la primera captura ({first_capture_at}). "
                "El job continúa; podés descartarlo después si no sirve."
            )
            fields["warning"] = warn
            logger.warning("Admin gco job %s: %s", job_id[:8], warn)
        if fields:
            _update_job_fields(job_id, **fields)

    stop_heartbeat = threading.Event()

    def _hb_loop() -> None:
        while not stop_heartbeat.wait(_HEARTBEAT_INTERVAL_SEC):
            _update_job_fields(job_id, heartbeat_at=_now_iso())

    hb = threading.Thread(target=_hb_loop, daemon=True, name=f"admin-gco-hb-{job_id[:8]}")
    hb.start()
    try:
        start_fields: Dict[str, Any] = {
            "status": "running",
            "heartbeat_at": _now_iso(),
        }
        with _jobs_lock:
            mem0 = _jobs.get(job_id) or {}
            if not mem0.get("started_at"):
                start_fields["started_at"] = _now_iso()
            if first_capture_at:
                start_fields["first_capture_at"] = first_capture_at
            if last_capture_at:
                start_fields["last_capture_at"] = last_capture_at
            if deadline_exceeded:
                start_fields["deadline_exceeded"] = True
        _update_job_fields(job_id, **start_fields)

        for it in serp_pending:
            if not deadline_exceeded and _soft_deadline_passed():
                _note_capture_time(_now_iso())
            pid = int(it["pair_id"])
            capture, status, err, attempts = _capture_serp(it["prompt_es"])
            row = _build_serp_run(
                run_id=str(uuid.uuid4()),
                experiment_label=experiment_label,
                intention=it,
                wave=wave,
                capture=capture,
                status=status,
                error=err,
                attempts=attempts,
            )
            _note_capture_time(str(row.get("executed_at") or ""))
            runs_by_key[_run_key(pid, "google", wave)] = row
            ordered = _ordered_runs(runs_by_key, selected, wave)
            progress = _progress_counts(ordered, task_count)
            _update_job_fields(
                job_id,
                heartbeat_at=_now_iso(),
                progress=progress,
                runs=ordered,
                summary={"runs": ordered, "stats": {**progress, "elapsed_sec": round(time.monotonic() - t0, 1)}},
            )

        # Validación de cierre SERP: reintentar débiles una ronda extra de intentos
        ordered = _ordered_runs(runs_by_key, selected, wave)
        weak_ids = _weak_serp_pair_ids(ordered)
        if weak_ids:
            logger.warning(
                "Admin gco job %s: SERP débiles tras captura inicial pair_ids=%s — reintento cierre",
                job_id[:8],
                weak_ids,
            )
            meta_sel = _intention_meta(selected)
            for pid in weak_ids:
                it = meta_sel.get(pid)
                if not it:
                    continue
                capture, status, err, attempts = _capture_serp(it["prompt_es"])
                prev = runs_by_key.get(_run_key(pid, "google", wave)) or {}
                prev_attempts = int(prev.get("serp_attempts") or 0)
                row = _build_serp_run(
                    run_id=str(prev.get("run_id") or uuid.uuid4()),
                    experiment_label=experiment_label,
                    intention=it,
                    wave=wave,
                    capture=capture,
                    status=status,
                    error=err,
                    attempts=prev_attempts + attempts,
                )
                _note_capture_time(str(row.get("executed_at") or ""))
                runs_by_key[_run_key(pid, "google", wave)] = row
                ordered = _ordered_runs(runs_by_key, selected, wave)
                progress = _progress_counts(ordered, task_count)
                _update_job_fields(
                    job_id,
                    heartbeat_at=_now_iso(),
                    progress=progress,
                    runs=ordered,
                    summary={
                        "runs": ordered,
                        "stats": {**progress, "elapsed_sec": round(time.monotonic() - t0, 1)},
                    },
                )

        # Phase 2: ChatGPT — cola ≤ _CLORO_INFLIGHT; sin abort por soft-deadline
        for i in range(0, len(chatgpt_pending), _CLORO_INFLIGHT):
            if not deadline_exceeded and _soft_deadline_passed():
                _note_capture_time(_now_iso())
            chunk = list(chatgpt_pending[i : i + _CLORO_INFLIGHT])
            remaining = list(chunk)
            by_meta: Dict[Tuple[str, int], Dict[str, Any]] = {}
            for attempt in range(_CLORO_RATE_LIMIT_ATTEMPTS):
                if not remaining:
                    break
                if attempt > 0:
                    delay = min(60.0, (2 ** (attempt - 1)) * 3.0)
                    logger.warning(
                        "Admin gco job %s: Cloro rate/concurrency retry %s/%s "
                        "(%s tasks) after %.1fs",
                        job_id[:8],
                        attempt + 1,
                        _CLORO_RATE_LIMIT_ATTEMPTS,
                        len(remaining),
                        delay,
                    )
                    time.sleep(delay)
                cloro_tasks: List[Tuple[str, str, str, int]] = [
                    (f"pair{it['pair_id']}", it["prompt_es"], "chatgpt", wave) for it in remaining
                ]
                try:
                    results = run_queries_concurrent(
                        CLORO_LOCATION,
                        cloro_tasks,
                        scan_id=scan_id,
                        scan_source="admin_google_chatgpt_overlap",
                        deadline_monotonic=None,
                        db=None,
                        payload_builder=build_admin_testing_async_payload,
                        track_activity=False,
                    )
                except Exception as e:
                    tb = traceback.format_exc()
                    logger.exception("Cloro chunk falló job=%s", job_id[:8])
                    for it in remaining:
                        prompt_id = f"pair{it['pair_id']}"
                        by_meta[(prompt_id, wave)] = {
                            "success": False,
                            "error": str(e),
                            "error_detail": str(e),
                            "traceback": tb,
                        }
                    break
                next_remaining: List[Dict[str, Any]] = []
                for it in remaining:
                    prompt_id = f"pair{it['pair_id']}"
                    res = {"success": False, "error": "missing_result", "error_detail": "missing_result"}
                    for pid, _ptext, _prov, run_index, r in results:
                        if pid == prompt_id and int(run_index) == wave:
                            res = r if isinstance(r, dict) else res
                            break
                    if (not res.get("success")) and _res_is_rate_limited(res) and attempt < _CLORO_RATE_LIMIT_ATTEMPTS - 1:
                        next_remaining.append(it)
                    else:
                        by_meta[(prompt_id, wave)] = res
                remaining = next_remaining
            for it in remaining:
                prompt_id = f"pair{it['pair_id']}"
                if (prompt_id, wave) not in by_meta:
                    by_meta[(prompt_id, wave)] = {
                        "success": False,
                        "error": "rate_limit_exhausted",
                        "error_detail": "rate_limit_exhausted after retries",
                        "http_status": 429,
                    }

            for it in chunk:
                prompt_id = f"pair{it['pair_id']}"
                res = by_meta.get((prompt_id, wave), {"success": False, "error": "missing_result"})
                row = _build_chatgpt_run(
                    run_id=str(uuid.uuid4()),
                    experiment_label=experiment_label,
                    intention=it,
                    wave=wave,
                    res=res,
                )
                _note_capture_time(str(row.get("executed_at") or ""))
                runs_by_key[_run_key(int(it["pair_id"]), "chatgpt", wave)] = row

            ordered = _ordered_runs(runs_by_key, selected, wave)
            progress = _progress_counts(ordered, task_count)
            _update_job_fields(
                job_id,
                heartbeat_at=_now_iso(),
                progress=progress,
                runs=ordered,
                summary={
                    "runs": ordered,
                    "stats": {**progress, "elapsed_sec": round(time.monotonic() - t0, 1)},
                },
            )

        ordered = _ordered_runs(runs_by_key, selected, wave)
        f_win, l_win = _capture_window_from_runs(ordered)
        first_capture_at = first_capture_at or f_win or None
        last_capture_at = last_capture_at or l_win or None
        weak_final = _weak_serp_pair_ids(ordered)
        chatgpt_failed_ids = sorted(
            {
                int(r.get("pair_id") or 0)
                for r in ordered
                if r.get("engine") == "chatgpt" and r.get("status") == "failed"
            }
        )
        incomplete = bool(weak_final or chatgpt_failed_ids)
        warning = None
        warn_parts: List[str] = []
        if deadline_exceeded:
            warn_parts.append(
                f"deadline_exceeded (>{int(wave_deadline_sec / 3600)}h desde {first_capture_at})"
            )
        if weak_final:
            warn_parts.append(
                f"SERP failed o <{SERP_MIN_ORGANIC} orgánicos en pair_id={weak_final}"
            )
        if chatgpt_failed_ids:
            warn_parts.append(f"ChatGPT failed en pair_id={chatgpt_failed_ids}")
        if warn_parts:
            warning = (
                "Oleada incompleta: "
                + "; ".join(warn_parts)
                + ". Reanudá lo pendiente (SERP failed + ChatGPT); SERP ok no se recaptura."
            )
            logger.warning("Admin gco job %s: %s", job_id[:8], warning)

        progress = _progress_counts(ordered, task_count)
        final_status = "incomplete" if incomplete else "completed"
        _update_job_fields(
            job_id,
            status=final_status,
            finished_at=_now_iso(),
            heartbeat_at=_now_iso(),
            progress=progress,
            runs=ordered,
            warning=warning,
            first_capture_at=first_capture_at,
            last_capture_at=last_capture_at,
            deadline_exceeded=deadline_exceeded,
            summary={
                "runs": ordered,
                "stats": {
                    **progress,
                    "elapsed_sec": round(time.monotonic() - t0, 1),
                    "weak_serp_pair_ids": weak_final,
                    "chatgpt_failed_pair_ids": chatgpt_failed_ids,
                    "deadline_exceeded": deadline_exceeded,
                    "first_capture_at": first_capture_at,
                    "last_capture_at": last_capture_at,
                },
                "metrics": None,
            },
        )

        # Post-proceso: marcas + mentions (no bloquea créditos Cloro; loguea errores)
        post_errors: List[str] = []
        try:
            extract_brands_for_job(job_id)
        except Exception as e:
            logger.exception("Post-proceso extract_brands falló job=%s", job_id[:8])
            post_errors.append(f"extract_brands: {e}")
        try:
            extract_serp_mentions_for_job(job_id)
        except Exception as e:
            logger.exception("Post-proceso extract_serp_mentions falló job=%s", job_id[:8])
            post_errors.append(f"extract_serp_mentions: {e}")
        try:
            recompute_job_metrics(job_id)
        except Exception as e:
            logger.exception("Post-proceso recompute_metrics falló job=%s", job_id[:8])
            post_errors.append(f"recompute_metrics: {e}")

        if post_errors:
            job_now = get_overlap_job(job_id) or {}
            warn = (job_now.get("warning") or warning or "").strip()
            extra = " | ".join(post_errors)
            _update_job_fields(
                job_id,
                warning=(warn + " | " if warn else "") + f"Post-proceso: {extra}",
                post_process_errors=post_errors,
            )
        return get_overlap_job(job_id) or {}
    finally:
        stop_heartbeat.set()


def _ordered_runs(
    runs_by_key: Dict[str, Dict[str, Any]],
    selected: List[Dict[str, Any]],
    wave: int,
) -> List[Dict[str, Any]]:
    ordered: List[Dict[str, Any]] = []
    for it in selected:
        pid = int(it["pair_id"])
        for engine in ("google", "chatgpt"):
            key = _run_key(pid, engine, wave)
            if key in runs_by_key:
                ordered.append(runs_by_key[key])
    return ordered


def _spawn_worker(job_id: str) -> None:
    def _run() -> None:
        try:
            _execute_overlap_job(job_id)
        except CloroPoolTimeout as e:
            logger.warning("Admin gco job %s interrupted: %s", job_id[:8], e)
            _update_job_fields(
                job_id,
                status="interrupted",
                error=str(e),
                finished_at=_now_iso(),
                heartbeat_at=_now_iso(),
            )
        except Exception as e:
            logger.exception("Admin gco job %s failed", job_id)
            _update_job_fields(
                job_id,
                status="failed",
                error=str(e),
                finished_at=_now_iso(),
                heartbeat_at=_now_iso(),
            )

    threading.Thread(target=_run, daemon=True, name=f"admin-gco-{job_id[:8]}").start()


def start_overlap_job(
    csv_text: str,
    *,
    experiment_label: str,
    wave: int,
    pilot_only: bool = False,
    brand_dictionary: Optional[Dict[str, Any]] = None,
    brand_dictionary_version: str = "v0",
) -> Dict[str, Any]:
    validated = validate_overlap_request(
        csv_text,
        experiment_label=experiment_label,
        wave=wave,
        pilot_only=pilot_only,
        brand_dictionary=brand_dictionary,
        brand_dictionary_version=brand_dictionary_version,
    )
    job_id = str(uuid.uuid4())
    progress = {
        "phase": "queued",
        "completed": 0,
        "failed": 0,
        "pending": validated["task_count"],
        "total": validated["task_count"],
        "done": 0,
    }
    job: Dict[str, Any] = {
        "job_id": job_id,
        "job_type": JOB_TYPE,
        "status": "queued",
        "experiment_label": validated["experiment_label"],
        "wave": validated["wave"],
        "pilot_only": validated["pilot_only"],
        "intentions_hash": validated["intentions_hash"],
        "intentions_frozen": validated["intentions_frozen"],
        "selected_intentions": validated["selected_intentions"],
        "pair_count": validated["pair_count"],
        "pair_count_total": validated["pair_count_total"],
        "task_count": validated["task_count"],
        "location": validated["location"],
        "brand_dictionary": validated["brand_dictionary"],
        "brand_dictionary_version": validated["brand_dictionary_version"],
        "estimate": validated["estimate"],
        "created_at": _now_iso(),
        "started_at": None,
        "finished_at": None,
        "error": None,
        "summary": {"runs": [], "stats": None, "metrics": None},
        "runs": [],
        "heartbeat_at": _now_iso(),
        "progress": progress,
        "_ts": time.time(),
    }
    with _jobs_lock:
        _purge_old_jobs()
        _jobs[job_id] = job
    _persist_job(job)
    _spawn_worker(job_id)
    return _public_job_view(job)


def resume_overlap_job(job_id: str) -> Dict[str, Any]:
    """
    Reanuda donde quedó: SERP no intentados + SERP failed (reintento), luego ChatGPT pendiente/failed.
    Conserva SERP ok (no se recapturan ni se vuelven a cobrar).
    """
    jid = (job_id or "").strip()
    if not jid:
        raise ValueError("job_id requerido.")
    if _job_is_live(jid):
        raise ValueError("El job ya está en ejecución.")
    job = get_overlap_job(jid)
    if not job:
        raise ValueError("Job no encontrado.")
    if (job.get("status") or "") == "discarded":
        raise ValueError("Job descartado: no se puede reanudar.")
    if job.get("status") not in _RESUMABLE_STATUSES:
        raise ValueError(f"No se puede reanudar un job en estado {job.get('status')!r}.")

    runs = list((job.get("summary") or {}).get("runs") or job.get("runs") or [])
    cleaned: List[Dict[str, Any]] = []
    dropped_chatgpt_failed = 0
    dropped_serp_failed = 0
    for r in runs:
        engine = r.get("engine")
        status = r.get("status")
        if engine == "chatgpt" and status == "failed":
            dropped_chatgpt_failed += 1
            continue
        if engine == "google" and status == "failed":
            dropped_serp_failed += 1
            continue
        cleaned.append(r)

    logger.info(
        "Resume gco job %s: drop chatgpt_failed=%s serp_failed=%s keep_runs=%s",
        jid[:8],
        dropped_chatgpt_failed,
        dropped_serp_failed,
        len(cleaned),
    )

    with _jobs_lock:
        _purge_old_jobs()
        mem = dict(job)
        mem["status"] = "queued"
        mem["error"] = None
        # Conservar warning de deadline_exceeded si ya estaba marcado
        if not mem.get("deadline_exceeded"):
            mem["warning"] = None
        mem["finished_at"] = None
        mem["_ts"] = time.time()
        mem["heartbeat_at"] = _now_iso()
        mem["runs"] = cleaned
        summary = dict(mem.get("summary") or {})
        summary["runs"] = cleaned
        mem["summary"] = summary
        progress = _progress_counts(cleaned, int(mem.get("task_count") or 0))
        mem["progress"] = {**progress, "phase": "queued"}
        _jobs[jid] = mem
    _persist_job(mem)
    _spawn_worker(jid)
    return _public_job_view(mem)


def discard_overlap_job(job_id: str, reason: str) -> Dict[str, Any]:
    """Marca un job como descartado (no exportable; no entra en estabilidad de oleadas)."""
    jid = (job_id or "").strip()
    why = (reason or "").strip()
    if not jid:
        raise ValueError("job_id requerido.")
    if not why:
        raise ValueError("Motivo de descarte requerido.")
    if _job_is_live(jid):
        raise ValueError("El job está en ejecución; esperá a que termine o se interrumpa.")
    job = get_overlap_job(jid)
    if not job:
        raise ValueError("Job no encontrado.")
    status = str(job.get("status") or "")
    if status == "discarded":
        return _public_job_view(job)
    if status not in _DISCARDABLE_STATUSES:
        raise ValueError(f"No se puede descartar un job en estado {status!r}.")

    with _jobs_lock:
        mem = dict(_jobs.get(jid) or job)
        mem["status"] = "discarded"
        mem["discard_reason"] = why[:2000]
        mem["discarded_at"] = _now_iso()
        mem["finished_at"] = mem.get("finished_at") or mem["discarded_at"]
        mem["warning"] = f"Descartado: {why[:500]}"
        mem["_ts"] = time.time()
        _jobs[jid] = mem
        snapshot = dict(mem)
    _persist_job(snapshot)
    logger.info("Discarded gco job %s reason=%r", jid[:8], why[:120])
    return _public_job_view(snapshot)


def retry_weak_serps_for_job(job_id: str) -> Dict[str, Any]:
    """Re-captura solo SERPs failed/shallow sin tocar corridas ChatGPT."""
    jid = (job_id or "").strip()
    if not jid:
        raise ValueError("job_id requerido.")
    if _job_is_live(jid):
        raise ValueError("El job ya está en ejecución.")
    job = get_overlap_job(jid)
    if not job:
        raise ValueError("Job no encontrado.")
    if job.get("status") in ("queued", "running"):
        raise ValueError("El job aún está corriendo.")

    runs = list((job.get("summary") or {}).get("runs") or job.get("runs") or [])
    weak = _weak_serp_pair_ids(runs)
    if not weak:
        raise ValueError("No hay SERPs débiles (failed o <20 orgánicos) para reintentar.")

    selected = list(job.get("selected_intentions") or [])
    meta = _intention_meta(selected)
    wave = int(job.get("wave") or 1)
    experiment_label = str(job.get("experiment_label") or "")
    runs_by_key: Dict[str, Dict[str, Any]] = {}
    for r in runs:
        key = _run_key(
            int(r.get("pair_id") or 0),
            str(r.get("engine") or ""),
            int(r.get("wave") or wave),
        )
        runs_by_key[key] = r

    with _jobs_lock:
        mem = dict(job)
        mem["status"] = "running"
        mem["warning"] = None
        mem["_ts"] = time.time()
        mem["heartbeat_at"] = _now_iso()
        _jobs[jid] = mem
    _persist_job(mem)

    try:
        for pid in weak:
            it = meta.get(pid)
            if not it:
                prev = runs_by_key.get(_run_key(pid, "google", wave)) or {}
                it = {
                    "pair_id": pid,
                    "categoria": prev.get("categoria") or "",
                    "tipo": prev.get("tipo") or "",
                    "prompt_es": prev.get("prompt_text") or "",
                }
            if not (it.get("prompt_es") or "").strip():
                logger.error("retry SERP pair_id=%s sin prompt_es", pid)
                continue
            capture, status, err, attempts = _capture_serp(it["prompt_es"])
            prev = runs_by_key.get(_run_key(pid, "google", wave)) or {}
            row = _build_serp_run(
                run_id=str(prev.get("run_id") or uuid.uuid4()),
                experiment_label=experiment_label,
                intention=it,
                wave=wave,
                capture=capture,
                status=status,
                error=err,
                attempts=int(prev.get("serp_attempts") or 0) + attempts,
            )
            row["brand_mentions_serp"] = []
            runs_by_key[_run_key(pid, "google", wave)] = row

        if selected:
            ordered = _ordered_runs(runs_by_key, selected, wave)
        else:
            ordered = _sorted_runs(list(runs_by_key.values()))

        weak_final = _weak_serp_pair_ids(ordered)
        incomplete = bool(weak_final)
        warning = None
        if incomplete:
            warning = (
                f"Oleada incompleta tras reintento SERP: pair_id={weak_final} "
                f"(failed o <{SERP_MIN_ORGANIC} orgánicos)."
            )
        _update_job_fields(
            jid,
            status="incomplete" if incomplete else "completed",
            finished_at=_now_iso(),
            heartbeat_at=_now_iso(),
            warning=warning,
            runs=ordered,
            summary={
                **(job.get("summary") or {}),
                "runs": ordered,
                "stats": {
                    **((job.get("summary") or {}).get("stats") or {}),
                    "weak_serp_pair_ids": weak_final,
                    "serp_retried_pair_ids": weak,
                },
            },
        )
        try:
            extract_serp_mentions_for_job(jid)
        except Exception:
            logger.exception("retry_weak_serps: extract_serp_mentions falló")
        try:
            # Marcas ChatGPT: asegurar que existan
            extract_brands_for_job(jid)
        except Exception:
            logger.exception("retry_weak_serps: extract_brands falló")
        try:
            recompute_job_metrics(jid)
        except Exception:
            logger.exception("retry_weak_serps: recompute_metrics falló")
        return get_overlap_job(jid) or {}
    except Exception as e:
        logger.exception("retry_weak_serps falló job=%s", jid[:8])
        _update_job_fields(
            jid,
            status="failed",
            error=str(e),
            finished_at=_now_iso(),
            heartbeat_at=_now_iso(),
        )
        raise


def list_overlap_jobs(*, limit: int = 40) -> List[Dict[str, Any]]:
    cap = max(1, min(limit, 100))
    merged: Dict[str, Dict[str, Any]] = {}
    for path_job in _list_jobs_from_files(limit=cap):
        jid = path_job.get("job_id")
        if not jid:
            continue
        full = _load_persisted_job(str(jid)) or path_job
        merged[jid] = _job_list_row_from_payload(_resolve_stale_job(full))
    try:
        for row in _list_jobs_db(limit=cap):
            jid = row.get("job_id")
            if not jid:
                continue
            full = _load_job_db(str(jid)) or row
            merged[jid] = _job_list_row_from_payload(_resolve_stale_job(full))
    except Exception:
        logger.warning("No se pudo listar admin gco jobs desde DB", exc_info=True)
    with _jobs_lock:
        for job in _jobs.values():
            payload = _normalize_job_progress(_public_job_view(job))
            jid = payload.get("job_id")
            if jid:
                merged[jid] = _job_list_row_from_payload(payload)

    def _sort_key(row: Dict[str, Any]) -> float:
        for field in ("finished_at", "created_at"):
            dt = _parse_iso_dt(row.get(field))
            if dt:
                return dt.timestamp()
        return 0.0

    return sorted(merged.values(), key=_sort_key, reverse=True)[:cap]


def get_overlap_job(job_id: str) -> Optional[Dict[str, Any]]:
    jid = (job_id or "").strip()
    with _jobs_lock:
        _purge_old_jobs()
        job = _jobs.get(jid)
        if job:
            return _normalize_job_progress(_public_job_view(job))
    try:
        data = _load_job_db(jid)
        if data:
            return _resolve_stale_job(data)
    except Exception:
        logger.warning("No se pudo cargar admin gco job %s desde DB", jid[:8], exc_info=True)
    persisted = _load_persisted_job(jid)
    if persisted:
        return _resolve_stale_job(persisted)
    return None


def job_is_exportable(job: Dict[str, Any]) -> bool:
    # completed e incomplete: ChatGPT ya está; se puede exportar para auditoría
    status = job.get("status") or ""
    if status == "discarded":
        return False
    if status not in ("completed", "incomplete"):
        return False
    progress = job.get("progress") or {}
    return int(progress.get("pending") or 0) == 0


def update_brand_dictionary(
    job_id: str,
    dictionary: Dict[str, Any],
    version: str = "v0",
) -> Dict[str, Any]:
    job = get_overlap_job(job_id)
    if not job:
        raise ValueError("Job no encontrado.")
    bdict = normalize_brand_dictionary(dictionary)
    ver = (version or "v0").strip()[:64] or "v0"
    # Ensure in memory for update
    with _jobs_lock:
        mem = _jobs.get(job_id) or dict(job)
        mem["brand_dictionary"] = bdict
        mem["brand_dictionary_version"] = ver
        mem["_ts"] = time.time()
        _jobs[job_id] = mem
        snapshot = dict(mem)
    _persist_job(snapshot)
    return _public_job_view(snapshot)


def extract_brands_for_job(job_id: str) -> Dict[str, Any]:
    job = get_overlap_job(job_id)
    if not job:
        raise ValueError("Job no encontrado.")
    if job.get("status") not in ("completed", "interrupted", "failed", "incomplete"):
        raise ValueError("Esperá a que la captura termine antes de extraer marcas.")
    if (job.get("status") or "") == "discarded":
        raise ValueError("Job descartado.")
    runs = list((job.get("summary") or {}).get("runs") or job.get("runs") or [])
    bdict = normalize_brand_dictionary(job.get("brand_dictionary") or {})
    chatgpt_idxs = [i for i, r in enumerate(runs) if r.get("engine") == "chatgpt" and r.get("status") == "ok"]
    # Reparar tablas aplanadas ya persistidas (piloto) antes de re-extraer marcas.
    texts: List[str] = []
    for i in chatgpt_idxs:
        fixed = normalize_response_text_tables(runs[i].get("response_text") or "")
        if fixed != (runs[i].get("response_text") or ""):
            runs[i]["response_text"] = fixed
        texts.append(fixed)
    extractions: List[List[dict]] = []
    # Batch in chunks of 8
    for i in range(0, len(texts), 8):
        chunk = texts[i : i + 8]
        part = extract_recommended_brands_openai(chunk, context_label="respuestas de ChatGPT")
        extractions.extend(part if part else [[] for _ in chunk])
    while len(extractions) < len(chatgpt_idxs):
        extractions.append([])

    sin_dominio_log: List[str] = []
    for idx, brands_raw in zip(chatgpt_idxs, extractions):
        ordered = []
        seen: Set[str] = set()
        items = sorted(
            [b for b in (brands_raw or []) if isinstance(b, dict)],
            key=lambda b: int(b.get("position") or 99),
        )
        for b in items:
            raw = str(b.get("brand") or "").strip()
            if not raw:
                continue
            resolved = apply_brand_dictionary(raw, bdict)
            norm = resolved.get("canonical") or raw
            key = norm.lower()
            if key in seen:
                continue
            seen.add(key)
            has_dom = bool(resolved.get("has_domain"))
            domain = resolved.get("domain") or "" if has_dom else ""
            if not has_dom:
                sin_dominio_log.append(norm)
                logger.info(
                    "Marca sin dominio asignado (fuera de matching marca↔SERP): %s",
                    norm,
                )
            ordered.append(
                {
                    "brand_raw": raw,
                    "brand_normalized": norm,
                    "appearance_order": len(ordered) + 1,
                    "domain": domain or None,
                    "domain_source": "dictionary" if has_dom else None,
                    "has_official_domain": has_dom,
                }
            )
        runs[idx]["brands_recommended"] = ordered

    metrics = recompute_metrics({**job, "runs": runs, "summary": {"runs": runs}})
    with _jobs_lock:
        mem = _jobs.get(job_id) or dict(job)
        mem["runs"] = runs
        summary = dict(mem.get("summary") or {})
        summary["runs"] = runs
        summary["metrics"] = metrics
        summary["brands_extracted_at"] = _now_iso()
        summary["brands_sin_dominio"] = sorted(set(sin_dominio_log))
        mem["summary"] = summary
        mem["_ts"] = time.time()
        _jobs[job_id] = mem
        snapshot = dict(mem)
    _persist_job(snapshot)
    return _public_job_view(snapshot)


def _count_brand_mentions(text: str, brand: str) -> int:
    if not text or not brand:
        return 0
    # Word-boundary-ish for multiword brands
    pattern = re.compile(rf"(?<!\w){re.escape(brand)}(?!\w)", re.I)
    return len(pattern.findall(text))


def extract_serp_mentions_for_job(job_id: str, *, top_n: int = SERP_MENTIONS_TOP_N) -> Dict[str, Any]:
    """
    Fetch + page_type + brand mentions solo para top ``top_n`` orgánico (default 10).
    Posiciones 11–100 quedan en serp_results para matching de citas por URL, sin descarga.
    Cache por URL normalizada entre waves; fetches concurrentes (10–15) con timeout 15s.
    """
    job = get_overlap_job(job_id)
    if not job:
        raise ValueError("Job no encontrado.")
    if job.get("status") not in ("completed", "interrupted", "failed", "incomplete"):
        raise ValueError("Esperá a que la captura termine antes de analizar SERP.")
    runs = list((job.get("summary") or {}).get("runs") or job.get("runs") or [])
    bdict = normalize_brand_dictionary(job.get("brand_dictionary") or {})
    dict_version = str(job.get("brand_dictionary_version") or "")
    brands_by_pair: Dict[int, List[Dict[str, Any]]] = {}
    for r in runs:
        if r.get("engine") != "chatgpt":
            continue
        brands_by_pair[int(r.get("pair_id") or 0)] = list(r.get("brands_recommended") or [])

    # 1) Resolver texto/page_type para top-N: cache hit o cola de fetch.
    fetch_jobs: List[Tuple[str, str, str]] = []  # url_norm, url_raw, title
    seen_fetch: Set[str] = set()
    cache_by_norm: Dict[str, Dict[str, Any]] = {}

    for r in runs:
        if r.get("engine") != "google" or r.get("status") != "ok":
            continue
        for s in r.get("serp_results") or []:
            if s.get("is_aio_citation"):
                continue
            pos = int(s.get("position") or 0)
            if pos < 1 or pos > top_n:
                continue
            url = s.get("url") or ""
            if not url:
                continue
            _raw, norm, _dom = split_raw_normalized(url)
            norm = norm or normalize_url(url)
            if not norm or norm in cache_by_norm or norm in seen_fetch:
                continue
            cached = load_page_cache(norm)
            if cached and (cached.get("page_text") or cached.get("page_fetch_error") or cached.get("page_type")):
                cache_by_norm[norm] = cached
                continue
            if (s.get("page_text") or "").strip():
                # Ya en el job (p.ej. wave 1): publicar a cache para waves siguientes
                pt = classify_page_type(url, s.get("title") or "")
                entry = {
                    "url_normalized": norm,
                    "page_text": s.get("page_text") or "",
                    "page_type": s.get("page_type") or pt,
                    "page_fetch_error": s.get("page_fetch_error"),
                    "brand_dictionary_version": dict_version,
                }
                cache_by_norm[norm] = entry
                save_page_cache(
                    norm,
                    page_text=entry["page_text"],
                    page_type=entry["page_type"],
                    page_fetch_error=entry.get("page_fetch_error"),
                    brand_dictionary_version=dict_version,
                )
                continue
            seen_fetch.add(norm)
            fetch_jobs.append((norm, url, s.get("title") or ""))

    def _fetch_one(item: Tuple[str, str, str]) -> Tuple[str, str, str, Optional[str]]:
        norm, url, title = item
        try:
            text, err = dfs.fetch_page_text_content_parsing_live_detail(
                url, timeout_s=_PAGE_FETCH_TIMEOUT_SEC
            )
            text = text or ""
        except Exception as e:
            text, err = "", f"exception:{e}"
        page_type = classify_page_type(url, title)
        if not text:
            logger.warning(
                "SERP page fetch empty url=%s reason=%s",
                url[:120],
                err or "empty_content",
            )
        return norm, text, page_type, err if not text else None

    workers = max(1, min(15, int(os.getenv("ADMIN_GCO_PAGE_FETCH_WORKERS", str(_PAGE_FETCH_WORKERS)))))
    if fetch_jobs:
        logger.info(
            "SERP page fetch job=%s urls=%s workers=%s timeout=%.0fs",
            job_id[:8],
            len(fetch_jobs),
            workers,
            _PAGE_FETCH_TIMEOUT_SEC,
        )
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(_fetch_one, item): item[0] for item in fetch_jobs}
            for fut in as_completed(futs):
                try:
                    norm, text, page_type, ferr = fut.result()
                except Exception as e:
                    norm = futs[fut]
                    text, page_type, ferr = "", "otro", f"exception:{e}"
                entry = {
                    "url_normalized": norm,
                    "page_text": text[:50000] if text else "",
                    "page_type": page_type,
                    "page_fetch_error": ferr,
                    "brand_dictionary_version": dict_version,
                }
                cache_by_norm[norm] = entry
                save_page_cache(
                    norm,
                    page_text=entry["page_text"],
                    page_type=entry["page_type"],
                    page_fetch_error=ferr,
                    brand_dictionary_version=dict_version,
                )

    # 2) Aplicar a runs + menciones (siempre desde texto actual × marcas de esta wave)
    for i, r in enumerate(runs):
        if r.get("engine") != "google" or r.get("status") != "ok":
            continue
        pid = int(r.get("pair_id") or 0)
        brands = brands_by_pair.get(pid) or []
        dict_brands = [
            {
                "brand_normalized": (entry.get("canonical") or alias),
                "brand_raw": alias,
                "domain": entry.get("domain") or None,
            }
            for alias, entry in bdict.items()
        ]
        search_brands = brands or dict_brands
        mentions: List[Dict[str, Any]] = []
        updated_results: List[Dict[str, Any]] = []
        for s in r.get("serp_results") or []:
            s2 = dict(s)
            if s2.get("is_aio_citation"):
                if not (s2.get("page_type") or "").strip() and (s2.get("url") or ""):
                    s2["page_type"] = classify_page_type(s2.get("url") or "", s2.get("title") or "")
                updated_results.append(s2)
                continue
            pos = int(s2.get("position") or 0)
            url = s2.get("url") or ""
            title = s2.get("title") or ""
            if pos < 1 or pos > top_n:
                # 11–100: sin fetch; conservar fila para matching de citas
                if not (s2.get("page_type") or "").strip() and url:
                    s2["page_type"] = classify_page_type(url, title)
                updated_results.append(s2)
                continue

            _raw, norm, _dom = split_raw_normalized(url)
            norm = norm or normalize_url(url)
            cached = cache_by_norm.get(norm) if norm else None
            text = ""
            fetch_err: Optional[str] = None
            if cached:
                text = cached.get("page_text") or ""
                if cached.get("page_type"):
                    s2["page_type"] = cached["page_type"]
                fetch_err = cached.get("page_fetch_error")
                s2["page_text"] = text[:50000] if text else ""
                if fetch_err:
                    s2["page_fetch_error"] = fetch_err
                s2["page_cache_hit"] = True
            else:
                text = s2.get("page_text") or ""
                s2["page_cache_hit"] = False

            if not (s2.get("page_type") or "").strip():
                s2["page_type"] = classify_page_type(url, title)
            if not text and fetch_err:
                logger.warning(
                    "SERP page_type/content missing pair=%s pos=%s url=%s reason=%s",
                    pid,
                    pos,
                    url[:120],
                    fetch_err,
                )
            updated_results.append(s2)

            # Mentions locales sobre texto cacheado/fresco × marcas de esta wave (barato).
            if not text or not search_brands:
                continue
            for b in search_brands:
                bname = (b.get("brand_normalized") or b.get("brand_raw") or "").strip()
                if not bname:
                    continue
                count = _count_brand_mentions(text, bname)
                if count <= 0:
                    raw_b = (b.get("brand_raw") or "").strip()
                    if raw_b and raw_b.lower() != bname.lower():
                        count = _count_brand_mentions(text, raw_b)
                if count > 0:
                    mentions.append(
                        {
                            "serp_position": pos,
                            "url": url,
                            "brand_normalized": bname,
                            "mention_count": count,
                        }
                    )
        runs[i]["serp_results"] = updated_results
        runs[i]["brand_mentions_serp"] = mentions

    metrics = recompute_metrics({**job, "runs": runs, "summary": {"runs": runs}})
    with _jobs_lock:
        mem = _jobs.get(job_id) or dict(job)
        mem["runs"] = runs
        summary = dict(mem.get("summary") or {})
        summary["runs"] = runs
        summary["metrics"] = metrics
        summary["serp_mentions_extracted_at"] = _now_iso()
        summary["serp_page_cache_entries"] = len(cache_by_norm)
        mem["summary"] = summary
        mem["_ts"] = time.time()
        _jobs[job_id] = mem
        snapshot = dict(mem)
    _persist_job(snapshot)
    return _public_job_view(snapshot)


def recompute_job_metrics(job_id: str) -> Dict[str, Any]:
    job = get_overlap_job(job_id)
    if not job:
        raise ValueError("Job no encontrado.")
    runs = list((job.get("summary") or {}).get("runs") or job.get("runs") or [])
    metrics = recompute_metrics({**job, "runs": runs, "summary": {"runs": runs}})
    with _jobs_lock:
        mem = _jobs.get(job_id) or dict(job)
        summary = dict(mem.get("summary") or {})
        summary["metrics"] = metrics
        mem["summary"] = summary
        mem["runs"] = runs
        mem["_ts"] = time.time()
        _jobs[job_id] = mem
        snapshot = dict(mem)
    _persist_job(snapshot)
    return _public_job_view(snapshot)
