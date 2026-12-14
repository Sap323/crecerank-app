"""Job independiente: buscar oportunidades de negocio en competidores (cache por marca)."""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.dashboard.ahrefs_client import domain_from_brand_url
from app.dashboard.content_gap_extract import content_gap_output_english
from app.dashboard.geo_digest_business_opportunities import build_business_opportunities
from app.dashboard.geo_digest_service import _latest_good_scan
from app.setup.models import Brand

logger = logging.getLogger(__name__)

STATUS_IDLE = "idle"
STATUS_RUNNING = "running"
STATUS_DONE = "done"
STATUS_FAILED = "failed"

_active: set = set()
_guard = threading.Lock()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_cache(brand: Brand) -> Dict[str, Any]:
    raw = getattr(brand, "geo_business_opportunities_cache", None)
    return dict(raw) if isinstance(raw, dict) else {}


def save_cache(db: Session, brand: Brand, cache: Dict[str, Any]) -> Dict[str, Any]:
    brand.geo_business_opportunities_cache = cache
    flag_modified(brand, "geo_business_opportunities_cache")
    db.add(brand)
    db.commit()
    db.refresh(brand)
    return load_cache(brand)


def public_payload(brand: Brand) -> Dict[str, Any]:
    cache = load_cache(brand)
    return {
        "brand_id": brand.id,
        "status": cache.get("status") or STATUS_IDLE,
        "running": cache.get("status") == STATUS_RUNNING,
        "updated_at": cache.get("updated_at"),
        "error_message": cache.get("error_message") or None,
        "items": list(cache.get("items") or []) if cache.get("status") == STATUS_DONE else list(cache.get("items") or []),
        "meta": dict(cache.get("meta") or {}),
        "warnings": list(cache.get("warnings") or []),
    }


def start_generate(db: Session, brand: Brand) -> Dict[str, Any]:
    bid = str(brand.id)
    with _guard:
        if bid in _active:
            return public_payload(brand)
        cache = load_cache(brand)
        if cache.get("status") == STATUS_RUNNING:
            return public_payload(brand)
        _active.add(bid)

    save_cache(
        db,
        brand,
        {
            **load_cache(brand),
            "status": STATUS_RUNNING,
            "updated_at": _now_iso(),
            "error_message": None,
            "step": "queued",
        },
    )

    t = threading.Thread(
        target=_execute,
        args=(bid,),
        daemon=True,
        name=f"geo-biz-opp-{bid[:8]}",
    )
    t.start()
    db.refresh(brand)
    return public_payload(brand)


def _execute(brand_id: str) -> None:
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        brand = db.query(Brand).filter(Brand.id == brand_id).first()
        if not brand:
            return

        def _progress(step: str, info: Optional[Dict[str, Any]] = None) -> None:
            try:
                cache = load_cache(brand)
                cache["status"] = STATUS_RUNNING
                cache["step"] = step
                cache["updated_at"] = _now_iso()
                if info:
                    cache["step_info"] = {k: v for k, v in info.items() if isinstance(v, (int, str, float, bool))}
                brand.geo_business_opportunities_cache = cache
                flag_modified(brand, "geo_business_opportunities_cache")
                db.add(brand)
                db.commit()
            except Exception:
                db.rollback()

        scan = _latest_good_scan(db, brand.id)
        if not scan:
            save_cache(
                db,
                brand,
                {
                    "status": STATUS_FAILED,
                    "updated_at": _now_iso(),
                    "error_message": "Necesitas un análisis terminado para detectar competidores.",
                    "items": [],
                    "meta": {},
                    "warnings": [],
                },
            )
            return

        scan_sm = scan.summary if isinstance(scan.summary, dict) else {}
        scan_comps = list(scan_sm.get("competitors") or [])
        brand_domain = domain_from_brand_url(brand.url or "")
        brand_name = (brand.official_name or "").strip() or brand_domain
        country_iso = (brand.country_iso or "US").upper()[:2]
        english = content_gap_output_english(country_iso, [k.keyword for k in (brand.keywords or [])])

        _progress("collect")
        out = build_business_opportunities(
            brand_name=brand_name,
            brand_domain=brand_domain,
            brand_visibility=float(scan.visibility_pct) if scan.visibility_pct is not None else None,
            competitors=scan_comps,
            country_iso=country_iso,
            english=english,
            competitors_by_prompt=scan_sm.get("competitors_by_prompt")
            if isinstance(scan_sm.get("competitors_by_prompt"), dict)
            else {},
            progress=lambda step, info: _progress(str(step), info if isinstance(info, dict) else {}),
        )
        save_cache(
            db,
            brand,
            {
                "status": STATUS_DONE,
                "updated_at": _now_iso(),
                "error_message": None,
                "items": out.get("items") or [],
                "meta": out.get("meta") or {},
                "warnings": out.get("warnings") or [],
                "cost": out.get("cost") or {},
                "scan_id": scan.id,
            },
        )
    except Exception as e:
        logger.exception("geo business opportunities failed brand=%s", brand_id)
        try:
            brand = db.query(Brand).filter(Brand.id == brand_id).first()
            if brand:
                save_cache(
                    db,
                    brand,
                    {
                        **load_cache(brand),
                        "status": STATUS_FAILED,
                        "updated_at": _now_iso(),
                        "error_message": str(e)[:800],
                    },
                )
        except Exception:
            db.rollback()
    finally:
        db.close()
        with _guard:
            _active.discard(brand_id)
