"""Medición post-aplicar y memoria tactic_no_effect."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.dashboard.autopilot.config import noise_floor_visibility_pp
from app.dashboard.autopilot.models import AutopilotMemory, AutopilotProject
from app.dashboard.autopilot import pipeline as pipe
from app.dashboard.models import Scan


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _visibility_series(db: Session, brand_id: str, limit: int = 8) -> List[Dict[str, Any]]:
    rows = (
        db.query(Scan)
        .filter(
            Scan.brand_id == brand_id,
            Scan.finished_at.isnot(None),
            Scan.execution_status == "completed",
        )
        .order_by(Scan.finished_at.asc())
        .limit(limit)
        .all()
    )
    out = []
    for s in rows:
        out.append(
            {
                "scan_id": s.id,
                "finished_at": s.finished_at.isoformat() if s.finished_at else None,
                "visibility_pct": s.visibility_pct,
            }
        )
    return out


def start_measurement(db: Session, project: AutopilotProject) -> Dict[str, Any]:
    """Línea base = promedio de últimos 3 scans al aplicar."""
    series = _visibility_series(db, project.brand_id)
    recent = [r["visibility_pct"] for r in series if r.get("visibility_pct") is not None][-3:]
    baseline = round(sum(recent) / len(recent), 2) if recent else None
    now = _utc_now()
    measurement = {
        "baseline_visibility_pct": baseline,
        "baseline_scans": recent,
        "started_at": now.isoformat(),
        "review_dates": [
            (now + timedelta(days=14)).date().isoformat(),
            (now + timedelta(days=28)).date().isoformat(),
        ],
        "results": [],
        "verdict": None,
        "noise_floor_pp": noise_floor_visibility_pp(),
        "prompt_ids": (project.evidence or {}).get("prompt_ids")
        if isinstance(project.evidence, dict)
        else [],
    }
    pipe.mark_measuring(db, project, measurement)
    return measurement


def apply_and_measure(db: Session, project: AutopilotProject) -> AutopilotProject:
    """Marca applied, intenta borrador WordPress si hay conexión, y abre medición."""
    cms_result: Dict[str, Any] = {"published": False, "reason": "skipped"}
    try:
        from app.dashboard.cms.publish import DRAFTABLE_TYPES, create_wordpress_draft_for_project
        from app.setup.models import Brand

        if project.type in DRAFTABLE_TYPES:
            brand = db.query(Brand).filter(Brand.id == project.brand_id).first()
            if brand is not None:
                cms_result = create_wordpress_draft_for_project(db, brand, project)
    except Exception:
        import logging

        logging.getLogger(__name__).exception(
            "cms draft on apply failed project=%s", getattr(project, "code", project.id)
        )
        cms_result = {"published": False, "reason": "exception"}

    pipe.mark_applied(db, project)
    measurement = start_measurement(db, project)
    # Conservar resultado CMS en measurement para el operador
    measurement = dict(project.measurement or measurement or {})
    measurement["cms"] = cms_result
    project.measurement = measurement
    from sqlalchemy.orm.attributes import flag_modified

    flag_modified(project, "measurement")
    db.commit()
    db.refresh(project)
    return project


def evaluate_measurement(db: Session, project: AutopilotProject) -> Dict[str, Any]:
    """Compara visibilidad actual vs baseline usando el piso de ruido."""
    measurement = dict(project.measurement or {})
    baseline = measurement.get("baseline_visibility_pct")
    series = _visibility_series(db, project.brand_id)
    current = None
    if series and series[-1].get("visibility_pct") is not None:
        current = float(series[-1]["visibility_pct"])
    floor = float(measurement.get("noise_floor_pp") or noise_floor_visibility_pp())
    verdict = "inconclusive"
    delta = None
    if baseline is not None and current is not None:
        delta = round(current - float(baseline), 2)
        if delta >= floor:
            verdict = "improved"
        elif delta <= -floor:
            verdict = "worse"
        else:
            verdict = "no_effect"
    result = {
        "at": _utc_now().isoformat(),
        "visibility_pct": current,
        "delta_vs_baseline": delta,
        "verdict": verdict,
    }
    results = list(measurement.get("results") or [])
    results.append(result)
    measurement["results"] = results
    measurement["verdict"] = verdict
    project.measurement = measurement
    from sqlalchemy.orm.attributes import flag_modified

    flag_modified(project, "measurement")
    if verdict == "no_effect":
        remember_no_effect(db, project)
        project.status = "done"
        project.completed_at = _utc_now()
    elif verdict == "improved":
        project.status = "done"
        project.completed_at = _utc_now()
        remember_worked(db, project)
    db.commit()
    db.refresh(project)
    return measurement


def remember_no_effect(db: Session, project: AutopilotProject) -> None:
    mem = AutopilotMemory(
        brand_id=project.brand_id,
        kind="tactic_no_effect",
        content={
            "fingerprint": project.fingerprint,
            "type": project.type,
            "title": project.title,
            "project_code": project.code,
        },
        source_project_id=project.id,
        editable=1,
        expires_at=_utc_now() + timedelta(days=180),
    )
    db.add(mem)


def remember_worked(db: Session, project: AutopilotProject) -> None:
    mem = AutopilotMemory(
        brand_id=project.brand_id,
        kind="tactic_worked",
        content={
            "fingerprint": project.fingerprint,
            "type": project.type,
            "title": project.title,
            "project_code": project.code,
        },
        source_project_id=project.id,
        editable=1,
    )
    db.add(mem)
