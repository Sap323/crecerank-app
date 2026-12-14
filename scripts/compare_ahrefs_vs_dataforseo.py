#!/usr/bin/env python3
"""
Comparador local Ahrefs vs DataForSEO para un dominio.

Qué compara:
- "Autoridad/visibilidad": Ahrefs DR vs DataForSEO Backlinks rank + Domain Rank Overview.
- Keywords no branded: Ahrefs (is_branded del endpoint organic-keywords) vs DataForSEO ranked_keywords
  filtrado en cliente excluyendo términos de marca.

Uso:
  python3 scripts/compare_ahrefs_vs_dataforseo.py --domain crecerank.com --country us
  python3 scripts/compare_ahrefs_vs_dataforseo.py --domain crecerank.com --country ar --brand-term crecerank --brand-term "crece rank"
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import httpx

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.dashboard.ahrefs_client import (
    ahrefs_api_configured,
    domain_from_brand_url,
    fetch_current_domain_rating,
    fetch_top50_branded_stats,
)

DFS_BASE = "https://api.dataforseo.com/v3"

# Defaults razonables para comparación rápida (puede sobreescribirse por CLI)
COUNTRY_TO_LOCATION_LANGUAGE: Dict[str, Tuple[int, str]] = {
    "US": (2840, "en"),
    "AR": (2032, "es"),
    "UY": (2032, "es"),
    "MX": (2840, "es"),
    "ES": (2724, "es"),
    "CO": (2032, "es"),
    "CL": (2032, "es"),
    "PE": (2032, "es"),
}


@dataclass
class DfsConfig:
    login: str
    password: str


def _strip_wrapped_quotes(v: str) -> str:
    raw = (v or "").strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in ('"', "'"):
        return raw[1:-1].strip()
    return raw


def _dfs_credentials() -> Optional[DfsConfig]:
    login = _strip_wrapped_quotes(os.getenv("DATAFORSEO_LOGIN") or os.getenv("DATAFORSEO_USER") or "")
    password = _strip_wrapped_quotes(
        os.getenv("DATAFORSEO_PASSWORD") or os.getenv("DATAFORSEO_API_PASSWORD") or ""
    )
    if not login or not password:
        return None
    return DfsConfig(login=login, password=password)


def _dfs_post(path: str, payload: List[dict], cfg: DfsConfig, timeout: float = 45.0) -> Optional[dict]:
    url = f"{DFS_BASE}/{path.lstrip('/')}"
    try:
        with httpx.Client(timeout=timeout) as client:
            r = client.post(
                url,
                auth=(cfg.login, cfg.password),
                headers={"Content-Type": "application/json"},
                json=payload,
            )
            r.raise_for_status()
            return r.json()
    except Exception as exc:
        print(f"[warn] DataForSEO {path} falló: {exc}")
        return None


def _dfs_first_result(data: Optional[dict]) -> Optional[dict]:
    if not data or data.get("status_code") != 20000:
        return None
    tasks = data.get("tasks") or []
    if not tasks:
        return None
    task = tasks[0]
    if task.get("status_code") != 20000:
        return None
    results = task.get("result") or []
    if not results or not isinstance(results[0], dict):
        return None
    return results[0]


def _extract_dfs_keyword(item: dict) -> str:
    # Variantes observadas en DFS Labs ranked_keywords
    for key in ("keyword", "keyword_data.keyword"):
        if key in item and isinstance(item.get(key), str):
            return item[key].strip()
    kd = item.get("keyword_data")
    if isinstance(kd, dict):
        k = kd.get("keyword")
        if isinstance(k, str):
            return k.strip()
    return ""


def _extract_dfs_search_volume(item: dict) -> Optional[int]:
    ki = item.get("keyword_info")
    if isinstance(ki, dict):
        sv = ki.get("search_volume")
        if isinstance(sv, (int, float)):
            return int(sv)
    sv = item.get("search_volume")
    if isinstance(sv, (int, float)):
        return int(sv)
    return None


def _extract_dfs_position(item: dict) -> Optional[int]:
    for key in ("rank_absolute", "ranked_serp_element.serp_item.rank_absolute"):
        val = item.get(key)
        if isinstance(val, (int, float)):
            return int(val)
    rse = item.get("ranked_serp_element")
    if isinstance(rse, dict):
        serp_item = rse.get("serp_item")
        if isinstance(serp_item, dict):
            pos = serp_item.get("rank_absolute")
            if isinstance(pos, (int, float)):
                return int(pos)
    return None


def _tokenize_domain(domain: str) -> List[str]:
    base = (domain or "").lower().replace("www.", "")
    parts = [p for p in base.replace("-", ".").split(".") if p]
    return [p for p in parts if len(p) >= 3]


def _is_non_branded_keyword(keyword: str, exclusions: Iterable[str]) -> bool:
    k = (keyword or "").lower().strip()
    if not k:
        return False
    for token in exclusions:
        t = token.lower().strip()
        if t and t in k:
            return False
    return True


def fetch_dataforseo_domain_rank_overview(
    domain: str,
    location_code: int,
    language_code: str,
    cfg: DfsConfig,
) -> Dict[str, Any]:
    payload = [
        {
            "target": domain,
            "location_code": int(location_code),
            "language_code": language_code,
            "limit": 1,
        }
    ]
    data = _dfs_post("dataforseo_labs/google/domain_rank_overview/live", payload, cfg, timeout=45.0)
    result = _dfs_first_result(data)
    item = None
    if result and isinstance(result.get("items"), list) and result["items"]:
        item = result["items"][0]

    organic = ((item or {}).get("metrics") or {}).get("organic") or {}
    paid = ((item or {}).get("metrics") or {}).get("paid") or {}
    return {
        "raw": data,
        "organic_count": organic.get("count"),
        "organic_etv": organic.get("etv"),
        "organic_estimated_paid_traffic_cost": organic.get("estimated_paid_traffic_cost"),
        "paid_count": paid.get("count"),
        "paid_etv": paid.get("etv"),
    }


def fetch_dataforseo_backlinks_rank(domain: str, cfg: DfsConfig) -> Dict[str, Any]:
    payload = [
        {
            "target": domain,
            "include_subdomains": True,
            "exclude_internal_backlinks": True,
            "backlinks_status_type": "live",
            "internal_list_limit": 5,
            "rank_scale": "one_hundred",
        }
    ]
    data = _dfs_post("backlinks/summary/live", payload, cfg, timeout=40.0)
    result = _dfs_first_result(data)
    return {
        "raw": data,
        "rank": (result or {}).get("rank"),
        "referring_domains": (result or {}).get("referring_domains"),
        "referring_pages": (result or {}).get("referring_pages"),
        "backlinks": (result or {}).get("backlinks"),
    }


def fetch_dataforseo_ranked_keywords(
    domain: str,
    location_code: int,
    language_code: str,
    limit: int,
    cfg: DfsConfig,
) -> Dict[str, Any]:
    payload = [
        {
            "target": domain,
            "location_code": int(location_code),
            "language_code": language_code,
            "limit": max(1, min(limit, 1000)),
        }
    ]
    data = _dfs_post("dataforseo_labs/google/ranked_keywords/live", payload, cfg, timeout=60.0)
    result = _dfs_first_result(data)
    items = result.get("items") if isinstance(result, dict) else []
    if not isinstance(items, list):
        items = []

    rows: List[Dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        kw = _extract_dfs_keyword(it)
        if not kw:
            continue
        rows.append(
            {
                "keyword": kw,
                "position": _extract_dfs_position(it),
                "search_volume": _extract_dfs_search_volume(it),
            }
        )

    return {"raw": data, "rows": rows}


def _fmt(v: Any) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:.2f}"
    return str(v)


def _country_to_loc_lang(country: str) -> Tuple[int, str]:
    cc = (country or "US").strip().upper()[:2]
    return COUNTRY_TO_LOCATION_LANGUAGE.get(cc, (2840, "en"))


def build_report(args: argparse.Namespace) -> Dict[str, Any]:
    domain = domain_from_brand_url(args.domain)
    if not domain:
        raise ValueError("Dominio inválido. Pasá dominio o URL válida en --domain")

    cc = (args.country or "us").strip().lower()[:2]
    default_loc, default_lang = _country_to_loc_lang(cc)
    location_code = args.location_code or default_loc
    language_code = (args.language_code or default_lang).strip().lower()

    exclusions = set(_tokenize_domain(domain))
    for bt in args.brand_term or []:
        t = bt.strip().lower()
        if t:
            exclusions.add(t)

    # AHREFS
    ahrefs = {
        "configured": ahrefs_api_configured(),
        "domain_rating": None,
        "keyword_stats": None,
        "error": None,
    }
    if ahrefs["configured"]:
        try:
            ahrefs["domain_rating"] = fetch_current_domain_rating(domain)
            ahrefs["keyword_stats"] = fetch_top50_branded_stats(domain, cc)
        except Exception as exc:
            ahrefs["error"] = str(exc)
    else:
        ahrefs["error"] = "Falta AHREFS_API_KEY"

    # DATAFORSEO
    dfs_cfg = _dfs_credentials()
    dataforseo: Dict[str, Any] = {
        "configured": dfs_cfg is not None,
        "domain_rank_overview": None,
        "backlinks_summary": None,
        "ranked_keywords": None,
        "non_branded_top50_count": None,
        "non_branded_keywords_sample": [],
        "error": None,
    }
    if dfs_cfg:
        try:
            dro = fetch_dataforseo_domain_rank_overview(domain, location_code, language_code, dfs_cfg)
            bks = fetch_dataforseo_backlinks_rank(domain, dfs_cfg)
            ranked = fetch_dataforseo_ranked_keywords(domain, location_code, language_code, args.dfs_keywords_limit, dfs_cfg)

            non_branded_rows = [
                r
                for r in ranked["rows"]
                if (r.get("position") is None or int(r["position"]) <= 50)
                and _is_non_branded_keyword(r.get("keyword") or "", exclusions)
            ]
            # "most visited": aprox por search_volume desc y recorte top N
            non_branded_rows.sort(key=lambda x: (x.get("search_volume") or 0), reverse=True)

            dataforseo["domain_rank_overview"] = dro
            dataforseo["backlinks_summary"] = bks
            dataforseo["ranked_keywords"] = {"rows_count": len(ranked["rows"])}
            dataforseo["non_branded_top50_count"] = len(non_branded_rows)
            dataforseo["non_branded_keywords_sample"] = non_branded_rows[: args.sample_size]
        except Exception as exc:
            dataforseo["error"] = str(exc)
    else:
        dataforseo["error"] = "Falta DATAFORSEO_LOGIN/DATAFORSEO_PASSWORD"

    ah_kw = (ahrefs.get("keyword_stats") or {}) if isinstance(ahrefs.get("keyword_stats"), dict) else {}

    comparison = {
        "domain": domain,
        "country": cc,
        "location_code": location_code,
        "language_code": language_code,
        "brands_excluded": sorted(exclusions),
        "authority_visibility": {
            "ahrefs_domain_rating": ahrefs.get("domain_rating"),
            "dataforseo_backlinks_rank_0_100": ((dataforseo.get("backlinks_summary") or {}).get("rank")),
            "dataforseo_organic_count": ((dataforseo.get("domain_rank_overview") or {}).get("organic_count")),
            "dataforseo_organic_etv": ((dataforseo.get("domain_rank_overview") or {}).get("organic_etv")),
        },
        "non_branded_keywords_top50": {
            "ahrefs_count": ah_kw.get("non_branded_top50_count"),
            "ahrefs_sample": (ah_kw.get("non_branded_keywords") or [])[: args.sample_size],
            "dataforseo_count": dataforseo.get("non_branded_top50_count"),
            "dataforseo_sample": [r.get("keyword") for r in (dataforseo.get("non_branded_keywords_sample") or [])],
        },
    }

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "input": {
            "domain_arg": args.domain,
            "normalized_domain": domain,
            "country": cc,
            "location_code": location_code,
            "language_code": language_code,
            "sample_size": args.sample_size,
            "dfs_keywords_limit": args.dfs_keywords_limit,
            "brand_terms": args.brand_term or [],
        },
        "ahrefs": ahrefs,
        "dataforseo": dataforseo,
        "comparison": comparison,
    }


def print_console_summary(report: Dict[str, Any]) -> None:
    cmp = report["comparison"]
    auth = cmp["authority_visibility"]
    kw = cmp["non_branded_keywords_top50"]

    print("\n=== AHREFS vs DATAFORSEO (comparación rápida) ===")
    print(f"Dominio: {cmp['domain']} | País: {cmp['country']} | Loc/Lang DFS: {cmp['location_code']}/{cmp['language_code']}")
    print(f"Exclusiones non-branded: {', '.join(cmp['brands_excluded']) or '(ninguna)'}")
    print("\n[Autoridad / visibilidad]")
    print(f"- Ahrefs DR:                         {_fmt(auth['ahrefs_domain_rating'])}")
    print(f"- DataForSEO Backlinks rank (0-100): {_fmt(auth['dataforseo_backlinks_rank_0_100'])}")
    print(f"- DFS organic keywords count:        {_fmt(auth['dataforseo_organic_count'])}")
    print(f"- DFS organic ETV:                   {_fmt(auth['dataforseo_organic_etv'])}")

    print("\n[Keywords no branded (posición <= 50)]")
    print(f"- Ahrefs count:     {_fmt(kw['ahrefs_count'])}")
    print(f"- DataForSEO count: {_fmt(kw['dataforseo_count'])}")
    print(f"- Ahrefs sample:    {', '.join(kw['ahrefs_sample']) if kw['ahrefs_sample'] else '—'}")
    print(f"- DFS sample:       {', '.join(kw['dataforseo_sample']) if kw['dataforseo_sample'] else '—'}")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Compara Ahrefs vs DataForSEO para decidir migración.")
    p.add_argument("--domain", required=True, help="Dominio o URL (ej: crecerank.com)")
    p.add_argument("--country", default="us", help="ISO país para Ahrefs country (default: us)")
    p.add_argument("--location-code", type=int, default=None, help="DataForSEO location_code")
    p.add_argument("--language-code", default=None, help="DataForSEO language_code (ej: en, es)")
    p.add_argument(
        "--brand-term",
        action="append",
        default=[],
        help="Término de marca a excluir en non-branded (repetible).",
    )
    p.add_argument(
        "--dfs-keywords-limit",
        type=int,
        default=300,
        help="Cantidad de rows a pedir a DFS ranked_keywords (max 1000).",
    )
    p.add_argument("--sample-size", type=int, default=15, help="Cantidad de keywords de muestra por proveedor.")
    p.add_argument(
        "--output-json",
        default=None,
        help="Ruta de salida JSON. Default: reports/ahrefs_vs_dataforseo_<domain>_<timestamp>.json",
    )
    return p.parse_args()


def output_path(args: argparse.Namespace, normalized_domain: str) -> Path:
    if args.output_json:
        return Path(args.output_json).expanduser().resolve()
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    safe_dom = normalized_domain.replace(".", "_")
    out = Path("reports") / f"ahrefs_vs_dataforseo_{safe_dom}_{ts}.json"
    return out.resolve()


def main() -> int:
    args = parse_args()
    try:
        report = build_report(args)
    except Exception as exc:
        print(f"[error] {exc}")
        return 2

    print_console_summary(report)
    out = output_path(args, report["input"]["normalized_domain"])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nDetalle guardado en: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
