"""API admin del pipeline Autopilot (Piloto operador)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.models import User
from app.database import get_db
from app.dashboard.autopilot import pipeline as pipe
from app.dashboard.autopilot.candidates import run_daily_candidates_for_brand
from app.dashboard.autopilot.client_mail import send_client_approval_email
from app.dashboard.autopilot.execute import execute_approved_project
from app.dashboard.autopilot.measure import apply_and_measure, evaluate_measurement
from app.dashboard.autopilot.models import AutopilotProject
from app.dashboard.autopilot.serialize import project_to_dict
from app.plans import is_platform_admin
from app.setup.models import Brand

router = APIRouter(prefix="/admin/testing/autopilot", tags=["admin-autopilot"])


def get_real_actor_user(request: Request, db: Session = Depends(get_db)) -> User:
    """Evita import circular con app.auth.routes al cargar el módulo."""
    from app.auth.routes import get_real_actor_user as _get

    return _get(request, db)


def _require_admin(real: User) -> None:
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")


def _brand(db: Session, brand_id: str) -> Brand:
    brand = db.query(Brand).filter(Brand.id == brand_id).first()
    if not brand:
        raise HTTPException(status_code=404, detail="Marca no encontrada")
    return brand


def _project(db: Session, brand_id: str, code: str) -> AutopilotProject:
    project = pipe.get_project(db, brand_id, code)
    if not project:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado")
    return project


@router.get("/projects")
def admin_list_projects(
    brand_id: str = Query(..., max_length=64),
    status: Optional[str] = Query(None, max_length=32),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    _require_admin(real)
    _brand(db, brand_id)
    q = db.query(AutopilotProject).filter(AutopilotProject.brand_id == brand_id)
    if status:
        q = q.filter(AutopilotProject.status == status.strip())
    rows = (
        q.order_by(
            AutopilotProject.priority_rank.asc(),
            AutopilotProject.score.desc(),
            AutopilotProject.created_at.desc(),
        )
        .limit(100)
        .all()
    )
    return {"brand_id": brand_id, "projects": [project_to_dict(p) for p in rows]}


class RunProposalsBody(BaseModel):
    brand_id: str = Field(..., max_length=64)
    dry_run: bool = False


@router.post("/run-proposals")
def admin_run_proposals(
    body: RunProposalsBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    """CreceRank propone: detecta y guarda suggested ordenados por prioridad."""
    _require_admin(real)
    brand = _brand(db, body.brand_id.strip())
    result = run_daily_candidates_for_brand(db, brand, dry_run=body.dry_run)
    projects = []
    if not body.dry_run:
        rows = (
            db.query(AutopilotProject)
            .filter(
                AutopilotProject.brand_id == brand.id,
                AutopilotProject.status.in_(("suggested", "candidate")),
            )
            .order_by(
                AutopilotProject.priority_rank.asc(),
                AutopilotProject.score.desc(),
            )
            .all()
        )
        projects = [project_to_dict(p) for p in rows]
    return {**result, "projects": projects}


class SelectBody(BaseModel):
    brand_id: str = Field(..., max_length=64)
    code: str = Field(..., max_length=32)
    selected_option: Optional[Dict[str, Any]] = None


@router.post("/select")
def admin_select(
    body: SelectBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    _require_admin(real)
    project = _project(db, body.brand_id.strip(), body.code.strip())
    try:
        pipe.select_project(db, project, selected_option=body.selected_option)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return project_to_dict(project)


class CodeBody(BaseModel):
    brand_id: str = Field(..., max_length=64)
    code: str = Field(..., max_length=32)
    reason: str = Field("", max_length=500)


@router.post("/approve-run")
def admin_approve_run(
    body: CodeBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    """Tú apruebas → CreceRank ejecuta y deja operator_review."""
    _require_admin(real)
    brand = _brand(db, body.brand_id.strip())
    project = _project(db, brand.id, body.code.strip())
    try:
        pipe.approve_to_run(db, project)
        execute_approved_project(db, brand, project)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    db.refresh(project)
    return project_to_dict(project)


@router.post("/discard")
def admin_discard(
    body: CodeBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    _require_admin(real)
    project = _project(db, body.brand_id.strip(), body.code.strip())
    pipe.operator_discard(db, project, body.reason)
    return project_to_dict(project)


class SendClientBody(BaseModel):
    brand_id: str = Field(..., max_length=64)
    code: str = Field(..., max_length=32)
    to_email: str = Field("", max_length=255)
    dry_run: bool = False


@router.post("/send-client-mail")
def admin_send_client_mail(
    body: SendClientBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    """Tras tu revisión: mail al cliente (dry_run no envía)."""
    _require_admin(real)
    brand = _brand(db, body.brand_id.strip())
    project = _project(db, brand.id, body.code.strip())
    to_email = (body.to_email or "").strip()
    if not to_email:
        owner = db.query(User).filter(User.id == brand.user_id).first()
        to_email = (owner.email if owner else "") or ""
    if not to_email:
        raise HTTPException(status_code=400, detail="Falta to_email")
    try:
        result = send_client_approval_email(
            db, brand, project, to_email=to_email, dry_run=body.dry_run
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    db.refresh(project)
    return {**result, "project": project_to_dict(project)}


@router.post("/apply")
def admin_apply_after_client(
    body: CodeBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    """Simula OK del cliente + apply + medición (o aplica tras client_approved)."""
    _require_admin(real)
    project = _project(db, body.brand_id.strip(), body.code.strip())
    if project.status == "waiting_client":
        pipe.client_approve(db, project)
    if project.status not in ("client_approved", "applied", "measuring"):
        raise HTTPException(
            status_code=400,
            detail=f"Status inválido para aplicar: {project.status}",
        )
    if project.status == "client_approved":
        apply_and_measure(db, project)
    db.refresh(project)
    return project_to_dict(project)


@router.post("/evaluate-measurement")
def admin_evaluate_measurement(
    body: CodeBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    _require_admin(real)
    project = _project(db, body.brand_id.strip(), body.code.strip())
    measurement = evaluate_measurement(db, project)
    return {"project": project_to_dict(project), "measurement": measurement}


class BrandDataBody(BaseModel):
    brand_id: str = Field(..., max_length=64)
    code: str = Field(..., max_length=32)
    data: Dict[str, Any] = Field(default_factory=dict)


@router.post("/provide-brand-data")
def admin_provide_brand_data(
    body: BrandDataBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    """Carga cifras de own_data y pasa a approved_to_run para re-ejecutar."""
    _require_admin(real)
    brand = _brand(db, body.brand_id.strip())
    project = _project(db, brand.id, body.code.strip())
    if project.type != "own_data":
        raise HTTPException(status_code=400, detail="Solo aplica a proyectos own_data")
    evidence = dict(project.evidence or {})
    evidence["brand_provided_data"] = body.data
    project.evidence = evidence
    project.status = "approved_to_run"
    # Convertir a new_page brief con los datos
    project.brief = (
        f"Datos recibidos:\n{body.data}\n\nContinuar redacción sin inventar cifras."
    )
    db.commit()
    # Generar artefacto de continuación
    from app.dashboard.autopilot.execute import execute_new_page
    from app.dashboard.autopilot import pipeline as p2

    p2.mark_in_progress(db, project)
    # Temporalmente tratar como new_page para el entregable
    original_type = project.type
    project.type = "new_page"
    execute_new_page(db, brand, project)
    project.type = original_type
    p2.mark_operator_review(db, project)
    db.refresh(project)
    return project_to_dict(project)
