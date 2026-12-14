"""Confirmación del cliente: GET muestra, POST acepta/rechaza (nunca GET aplica)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Form, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.dashboard.autopilot import pipeline as pipe
from app.dashboard.autopilot.client_mail import find_project_by_token, latest_artifact
from app.dashboard.autopilot.measure import apply_and_measure
from app.dashboard.autopilot.serialize import project_to_dict
from app.setup.brand_display import brand_display_name
from app.setup.models import Brand

router = APIRouter(prefix="/autopilot", tags=["autopilot-public"])


def _page(html_body: str, *, status_code: int = 200) -> HTMLResponse:
    doc = f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>CreceRank · Propuesta</title>
<style>
body{{font-family:system-ui,sans-serif;max-width:40rem;margin:2rem auto;padding:0 1rem;line-height:1.45;color:#111}}
pre{{white-space:pre-wrap;background:#f4f4f4;padding:1rem;border-radius:8px}}
button{{display:inline-block;margin:.5rem .5rem 0 0;padding:.6rem 1rem;border-radius:8px;border:0;cursor:pointer;font:inherit}}
.ok{{background:#0b6;color:#fff}}.no{{background:#ddd}}
.note{{color:#555;font-size:.9rem}}
</style></head><body>{html_body}</body></html>"""
    return HTMLResponse(doc, status_code=status_code)


def _run_decision(
    db: Session,
    *,
    brand_id: str,
    code: str,
    token: str,
    decision: str,
    reason: str = "",
):
    project = find_project_by_token(db, brand_id=brand_id, code=code, token=token)
    if not project:
        return None, "invalid"
    d = (decision or "").strip().lower()
    if d in ("approve", "accept", "aceptar", "piloto"):
        option = dict(project.selected_option or {}) if isinstance(project.selected_option, dict) else {}
        option["execution_mode"] = "piloto"
        project.selected_option = option
        pipe.client_approve(db, project)
        apply_and_measure(db, project)
        return project, "approved"
    if d in ("self", "yo", "lo_hago_yo"):
        option = dict(project.selected_option or {}) if isinstance(project.selected_option, dict) else {}
        option["execution_mode"] = "self"
        project.selected_option = option
        pipe.client_reject(db, project, reason or "client_will_do")
        return project, "self"
    if d in ("reject", "rechazar"):
        pipe.client_reject(db, project, reason or "client_rejected")
        return project, "rejected"
    return project, "bad_decision"


@router.get("/confirm")
def autopilot_confirm_view(
    brand_id: str = Query(..., max_length=64),
    code: str = Query(..., max_length=32),
    token: str = Query(..., max_length=128),
    db: Session = Depends(get_db),
):
    project = find_project_by_token(db, brand_id=brand_id, code=code, token=token)
    if not project:
        return _page(
            "<h1>Enlace inválido o vencido</h1><p>Pide un nuevo mail a CreceRank.</p>",
            status_code=400,
        )
    brand = db.query(Brand).filter(Brand.id == brand_id).first()
    name = brand_display_name(db, brand) if brand else "tu marca"
    art = latest_artifact(db, project)
    preview = (art.content or "")[:4000] if art else (project.why_now or "")
    # Escape mínimo
    safe_preview = (
        preview.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    )
    body = f"""
    <p class="note">Abrir este enlace no aplica nada. Solo confirmar guarda tu elección.</p>
    <h1>{project.title}</h1>
    <p>Para <strong>{name}</strong> · {project.code}</p>
    <p>{project.why_now or ''}</p>
    <pre>{safe_preview}</pre>
    <form method="post" action="/public/autopilot/confirm">
      <input type="hidden" name="brand_id" value="{brand_id}"/>
      <input type="hidden" name="code" value="{code}"/>
      <input type="hidden" name="token" value="{token}"/>
      <button class="ok" name="decision" value="piloto" type="submit">Que lo haga el piloto</button>
      <button class="no" name="decision" value="self" type="submit">Lo hago yo</button>
      <button class="no" name="decision" value="reject" type="submit">Rechazar</button>
    </form>
    """
    return _page(body)


@router.post("/confirm")
def autopilot_confirm_post(
    brand_id: str = Form(...),
    code: str = Form(...),
    token: str = Form(...),
    decision: str = Form(...),
    reason: str = Form(""),
    db: Session = Depends(get_db),
):
    project, result = _run_decision(
        db,
        brand_id=brand_id.strip(),
        code=code.strip(),
        token=token.strip(),
        decision=decision,
        reason=reason,
    )
    if result == "invalid":
        return _page("<h1>Enlace inválido o vencido</h1>", status_code=400)
    if result == "bad_decision":
        return _page("<h1>Decisión no válida</h1>", status_code=400)
    if result == "approved":
        return _page(
            f"<h1>Listo, ya registramos tu elección</h1>"
            f"<p>Dentro de poco el piloto automático hará <strong>{project.title}</strong> "
            f"({project.code}) y mediremos el resultado.</p>"
        )
    if result == "self":
        return _page(
            f"<h1>Queda en tu lista</h1>"
            f"<p>Marcaste <strong>{project.title}</strong> para hacerlo tú. "
            f"El piloto no lo aplica.</p>"
        )
    return _page(f"<h1>Rechazado</h1><p>Descartamos {project.code}. No se aplica nada.</p>")


class ConfirmJsonBody(BaseModel):
    brand_id: str = Field(..., max_length=64)
    code: str = Field(..., max_length=32)
    token: str = Field(..., max_length=128)
    decision: str = Field(..., max_length=16)
    reason: str = Field("", max_length=500)


@router.post("/confirm-json")
def autopilot_confirm_json(body: ConfirmJsonBody, db: Session = Depends(get_db)):
    project, result = _run_decision(
        db,
        brand_id=body.brand_id.strip(),
        code=body.code.strip(),
        token=body.token.strip(),
        decision=body.decision,
        reason=body.reason,
    )
    if result == "invalid":
        raise HTTPException(status_code=400, detail="Enlace inválido o vencido")
    if result == "bad_decision":
        raise HTTPException(status_code=400, detail="decision debe ser piloto, self, approve o reject")
    return {"result": result, "project": project_to_dict(project)}
