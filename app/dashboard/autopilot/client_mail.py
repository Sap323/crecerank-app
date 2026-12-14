"""Mail al cliente + tokens firmados (POST de confirmación; GET no aplica)."""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlencode

from sqlalchemy.orm import Session

from app.dashboard.autopilot.models import AutopilotArtifact, AutopilotProject
from app.dashboard.autopilot import pipeline as pipe
from app.setup.models import Brand

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _signing_secret() -> bytes:
    raw = (os.getenv("AUTOPILOT_CLIENT_TOKEN_SECRET") or os.getenv("CRON_SECRET") or "dev-autopilot").strip()
    return raw.encode("utf-8")


def _app_base_url() -> str:
    """Base del API (página de confirmación vive en /public/autopilot/confirm)."""
    return (
        (os.getenv("BACKEND_URL") or os.getenv("APP_URL") or os.getenv("FRONTEND_URL") or "http://localhost:8000")
        .strip()
        .rstrip("/")
    )


def issue_client_token(db: Session, project: AutopilotProject, *, days: int = 7) -> str:
    token = secrets.token_urlsafe(32)
    project.client_token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    project.client_token_expires_at = _utc_now() + timedelta(days=days)
    db.commit()
    return token


def verify_client_token(project: AutopilotProject, token: str) -> bool:
    if not project.client_token_hash or not token:
        return False
    if project.client_token_expires_at:
        exp = project.client_token_expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp < _utc_now():
            return False
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    return hmac.compare_digest(digest, project.client_token_hash)


def confirmation_urls(project: AutopilotProject, token: str) -> Dict[str, str]:
    base = _app_base_url()
    q = urlencode({"code": project.code, "brand_id": project.brand_id, "token": token})
    return {
        "view": f"{base}/public/autopilot/confirm?{q}",
        "note": "Abrir el enlace solo muestra la propuesta; Aceptar/Rechazar son botones POST.",
    }


def latest_artifact(db: Session, project: AutopilotProject) -> Optional[AutopilotArtifact]:
    return (
        db.query(AutopilotArtifact)
        .filter(AutopilotArtifact.project_id == project.id)
        .order_by(AutopilotArtifact.created_at.desc())
        .first()
    )


def build_client_email_html(
    *,
    brand_name: str,
    project: AutopilotProject,
    artifact: Optional[AutopilotArtifact],
    view_url: str,
) -> Tuple[str, str]:
    preview = (artifact.content or "")[:1200] if artifact else (project.why_now or "")
    subject = f"Propuesta CreceRank: {project.title[:80]}"
    inner = f"""
    <p>Hola,</p>
    <p>Preparamos una mejora de visibilidad IA para <strong>{brand_name}</strong>.</p>
    <p><strong>{project.title}</strong></p>
    <p>{project.why_now or ''}</p>
    <pre style="white-space:pre-wrap;background:#f6f6f6;padding:12px;border-radius:8px;">{preview}</pre>
    <p><a href="{view_url}">Elegir en CreceRank</a></p>
    <p>Abre el enlace para decidir si lo hace el piloto o lo haces tú. Abrir no aplica nada.</p>
    <p>— CreceRank</p>
    """
    return subject, inner


def send_client_approval_email(
    db: Session,
    brand: Brand,
    project: AutopilotProject,
    *,
    to_email: str,
    dry_run: bool = False,
) -> Dict[str, Any]:
    from app.auth.email_resend import _crece_email_shell, send_email
    from app.setup.brand_display import brand_display_name

    if project.status == "operator_review":
        pipe.approve_client_mail(db, project)
    elif project.status != "waiting_client":
        raise ValueError("Solo se envía mail al cliente desde operator_review o waiting_client")

    token = issue_client_token(db, project)
    urls = confirmation_urls(project, token)
    art = latest_artifact(db, project)
    brand_name = brand_display_name(db, brand) or brand.url or "tu marca"
    subject, inner = build_client_email_html(
        brand_name=brand_name, project=project, artifact=art, view_url=urls["view"]
    )
    html = _crece_email_shell(preheader=project.title[:90], inner_html=inner, utm_campaign="autopilot_client")
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "to": to_email,
            "subject": subject,
            "view_url": urls["view"],
            "token": token,
        }
    ok = send_email(
        to_email,
        subject,
        html,
        tags=[
            {"name": "template", "value": "autopilot_client"},
            {"name": "brand_id", "value": brand.id},
            {"name": "project_code", "value": project.code},
        ],
    )
    return {"ok": bool(ok), "to": to_email, "subject": subject, "view_url": urls["view"]}


def find_project_by_token(
    db: Session, *, brand_id: str, code: str, token: str
) -> Optional[AutopilotProject]:
    project = (
        db.query(AutopilotProject)
        .filter(AutopilotProject.brand_id == brand_id, AutopilotProject.code == code)
        .first()
    )
    if not project or not verify_client_token(project, token):
        return None
    return project
