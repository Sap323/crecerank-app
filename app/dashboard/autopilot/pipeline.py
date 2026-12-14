"""Transiciones del pipeline operador → cliente."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.dashboard.autopilot.config import (
    STATUS_APPLIED,
    STATUS_APPROVED_TO_RUN,
    STATUS_CLIENT_APPROVED,
    STATUS_DISCARDED,
    STATUS_IN_PROGRESS,
    STATUS_MEASURING,
    STATUS_OPERATOR_REVIEW,
    STATUS_SELECTED,
    STATUS_SUGGESTED,
    STATUS_WAITING_BRAND_DATA,
    STATUS_WAITING_CLIENT,
)
from app.dashboard.autopilot.models import AutopilotProject


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def get_project(db: Session, brand_id: str, code_or_id: str) -> Optional[AutopilotProject]:
    key = (code_or_id or "").strip()
    if not key:
        return None
    q = db.query(AutopilotProject).filter(AutopilotProject.brand_id == brand_id)
    row = q.filter(AutopilotProject.code == key).first()
    if row:
        return row
    return q.filter(AutopilotProject.id == key).first()


def select_project(
    db: Session,
    project: AutopilotProject,
    *,
    selected_option: Optional[Dict[str, Any]] = None,
) -> AutopilotProject:
    if project.status not in (STATUS_SUGGESTED, "candidate", STATUS_SELECTED):
        raise ValueError(f"No se puede seleccionar desde status={project.status}")
    project.status = STATUS_SELECTED
    if selected_option is not None:
        project.selected_option = selected_option
    db.commit()
    db.refresh(project)
    return project


def approve_to_run(db: Session, project: AutopilotProject) -> AutopilotProject:
    if project.status not in (STATUS_SELECTED, STATUS_SUGGESTED, "candidate"):
        raise ValueError(f"No se puede aprobar ejecución desde status={project.status}")
    if project.status != STATUS_SELECTED:
        project.status = STATUS_SELECTED
    project.status = STATUS_APPROVED_TO_RUN
    project.started_at = project.started_at or _utc_now()
    db.commit()
    db.refresh(project)
    return project


def mark_in_progress(db: Session, project: AutopilotProject) -> AutopilotProject:
    project.status = STATUS_IN_PROGRESS
    project.started_at = project.started_at or _utc_now()
    db.commit()
    db.refresh(project)
    return project


def mark_waiting_brand_data(db: Session, project: AutopilotProject) -> AutopilotProject:
    project.status = STATUS_WAITING_BRAND_DATA
    db.commit()
    db.refresh(project)
    return project


def mark_operator_review(db: Session, project: AutopilotProject) -> AutopilotProject:
    project.status = STATUS_OPERATOR_REVIEW
    db.commit()
    db.refresh(project)
    return project


def approve_client_mail(db: Session, project: AutopilotProject) -> AutopilotProject:
    if project.status != STATUS_OPERATOR_REVIEW:
        raise ValueError("Solo puedes enviar al cliente tras revisar el entregable")
    project.status = STATUS_WAITING_CLIENT
    db.commit()
    db.refresh(project)
    return project


def client_approve(db: Session, project: AutopilotProject) -> AutopilotProject:
    if project.status != STATUS_WAITING_CLIENT:
        raise ValueError("El proyecto no espera aprobación del cliente")
    project.status = STATUS_CLIENT_APPROVED
    project.client_token_hash = None
    project.client_token_expires_at = None
    db.commit()
    db.refresh(project)
    return project


def client_reject(db: Session, project: AutopilotProject, reason: str = "") -> AutopilotProject:
    project.status = STATUS_DISCARDED
    project.discard_reason = (reason or "client_rejected").strip()[:500]
    project.completed_at = _utc_now()
    project.client_token_hash = None
    project.client_token_expires_at = None
    db.commit()
    db.refresh(project)
    return project


def operator_discard(db: Session, project: AutopilotProject, reason: str = "") -> AutopilotProject:
    project.status = STATUS_DISCARDED
    project.discard_reason = (reason or "operator_discarded").strip()[:500]
    project.completed_at = _utc_now()
    db.commit()
    db.refresh(project)
    return project


def mark_applied(db: Session, project: AutopilotProject) -> AutopilotProject:
    project.status = STATUS_APPLIED
    project.completed_at = _utc_now()
    db.commit()
    db.refresh(project)
    return project


def mark_measuring(db: Session, project: AutopilotProject, measurement: Dict[str, Any]) -> AutopilotProject:
    project.status = STATUS_MEASURING
    project.measurement = measurement
    db.commit()
    db.refresh(project)
    return project
