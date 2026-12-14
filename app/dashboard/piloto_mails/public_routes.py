"""Página pública: el cliente elige qué hace el piloto y qué hace él."""
from __future__ import annotations

import html as html_lib
from typing import Any, Dict

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.dashboard.piloto_mails import action_batches as batches
from app.setup.brand_display import brand_display_name
from app.setup.models import Brand

router = APIRouter(prefix="/piloto", tags=["piloto-public"])


def _page(html_body: str, *, status_code: int = 200) -> HTMLResponse:
    doc = f"""<!doctype html>
<html lang="es"><head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>CreceRank · Aprobar acciones</title>
<style>
:root {{
  --ink:#021a19; --deep:#023635; --mid:#126f5c; --mint:#2afeb7;
  --muted:#5c6563; --line:rgba(2,54,53,.12); --bg:#eef2ef; --paper:#fff;
}}
* {{ box-sizing:border-box; }}
body {{
  margin:0; min-height:100vh; color:var(--ink);
  font-family:"Avenir Next","Segoe UI","Helvetica Neue",sans-serif;
  background:
    radial-gradient(1100px 480px at 8% -8%, #d8f8eb 0%, transparent 55%),
    radial-gradient(800px 360px at 100% 0%, #e4ece8 0%, transparent 48%),
    var(--bg);
  -webkit-font-smoothing:antialiased;
}}
.shell {{ width:min(640px, calc(100% - 32px)); margin:28px auto 48px; }}
.brand {{
  margin:0 0 6px; font-size:12px; font-weight:700;
  letter-spacing:.08em; text-transform:uppercase; color:var(--mid);
}}
h1 {{ margin:0 0 8px; font-size:clamp(24px,4vw,32px); letter-spacing:-.03em; line-height:1.1; }}
.lede {{ margin:0 0 18px; color:var(--muted); font-size:15px; line-height:1.45; }}
.card {{
  background:var(--paper); border:1px solid var(--line); border-radius:18px;
  padding:16px; margin:0 0 12px; box-shadow:0 18px 40px rgba(2,54,53,.06);
}}
.card h2 {{ margin:0 0 6px; font-size:16px; }}
.card p {{ margin:0; font-size:14px; line-height:1.45; color:#374151; }}
.sev {{
  display:inline-block; margin-right:6px; padding:2px 7px; border-radius:999px;
  background:#e0f2fe; color:#075985; font-size:10px; font-weight:700;
  letter-spacing:.04em; text-transform:uppercase;
}}
.choice {{
  display:grid; grid-template-columns:1fr 1fr; gap:8px; margin-top:12px;
}}
.choice label {{
  display:flex; align-items:center; gap:8px; padding:10px 12px;
  border-radius:12px; border:1px solid var(--line); background:#f7f9f7;
  font-size:13px; font-weight:700; cursor:pointer;
}}
.choice input {{ accent-color:var(--deep); }}
.choice label:has(input:checked) {{
  border-color:var(--deep); background:#e8fff6;
}}
.actions {{ display:flex; flex-wrap:wrap; gap:10px; margin-top:18px; }}
button {{
  appearance:none; border:0; border-radius:14px; padding:12px 18px;
  font:inherit; font-weight:700; cursor:pointer;
}}
.cta {{ background:var(--mint); color:#0f172a; }}
.ghost {{ background:#fff; border:1px solid var(--line) !important; color:var(--deep); }}
.note {{ margin:14px 0 0; font-size:13px; color:var(--muted); line-height:1.4; }}
.ok-list {{ margin:8px 0 0; padding-left:1.1rem; font-size:14px; line-height:1.45; }}
.ok-list li {{ margin:0 0 4px; }}
</style>
</head><body><div class="shell">{html_body}</div></body></html>"""
    return HTMLResponse(doc, status_code=status_code)


def _priority_label(severity: str) -> str:
    if severity == "critical":
        return "Urgente"
    if severity == "high":
        return "Alta"
    if severity == "low":
        return "Baja"
    if severity:
        return "Media"
    return ""


def _render_choose_form(
    *,
    brand_name: str,
    batch_id: str,
    token: str,
    items: list,
    mail_kind: str,
) -> str:
    kind_label = "auditoría" if mail_kind == "auditoria" else "propuesta"
    from app.dashboard.piloto_mails.owner_only import OWNER_ONLY_NOTE

    cards = []
    any_owner_only = False
    ordered = sorted(list(items or []), key=lambda row: 1 if row.get("owner_only") else 0)
    for row in ordered:
        item_id_raw = str(row.get("id") or "")
        item_id = html_lib.escape(item_id_raw)
        title_raw = str(row.get("title") or "")
        title = html_lib.escape(title_raw)
        result_raw = str(row.get("result") or "")
        pri = _priority_label(str(row.get("severity") or ""))
        sev = (
            f'<span class="sev">{html_lib.escape(pri)}</span>'
            if pri
            else ""
        )
        owner_only = bool(row.get("owner_only"))
        if owner_only:
            any_owner_only = True
            result_raw = result_raw.replace(OWNER_ONLY_NOTE, "").strip()
        body = html_lib.escape(result_raw[:500])
        if owner_only:
            choice_html = f"""
              <p class="note" style="margin-top:12px;padding:10px 12px;border-radius:12px;background:#fff7ed;border:1px solid #fdba74;color:#9a3412;">
                <strong>Lo haces tú.</strong> {html_lib.escape(OWNER_ONLY_NOTE)}
              </p>
              <input type="hidden" name="choice_{item_id}" value="self"/>
            """
        else:
            choice_html = f"""
              <div class="choice" role="radiogroup" aria-label="Quién hace {title}">
                <label>
                  <input type="radio" name="choice_{item_id}" value="piloto" checked/>
                  Que lo haga el piloto
                </label>
                <label>
                  <input type="radio" name="choice_{item_id}" value="self"/>
                  Lo hago yo
                </label>
              </div>
            """
        cards.append(
            f"""
            <div class="card">
              <h2>{sev}{title}</h2>
              <p>{body}</p>
              {choice_html}
            </div>
            """
        )
    owner_lede = (
        " Algunas mejoras solo las puedes aplicar tú en el sitio: ahí no aparece la opción del piloto."
        if any_owner_only
        else ""
    )
    return f"""
    <p class="brand">CreceRank · Piloto automático</p>
    <h1>Elige qué hace el piloto</h1>
    <p class="lede">
      Para <strong>{html_lib.escape(brand_name)}</strong> preparamos esta {html_lib.escape(kind_label)}.
      Marca qué acciones quieres que haga el piloto automático y cuáles prefieres hacer tú.
      {owner_lede}
      Confirmar no aplica nada al instante: el equipo de CreceRank revisa y aplica lo que pediste al piloto.
    </p>
    <form method="post" action="/public/piloto/aprobar">
      <input type="hidden" name="batch_id" value="{html_lib.escape(batch_id)}"/>
      <input type="hidden" name="token" value="{html_lib.escape(token)}"/>
      {''.join(cards)}
      <div class="actions">
        <button class="cta" type="submit" name="decision" value="confirm">Confirmar elección</button>
      </div>
      <p class="note">Abrir este enlace no cambia tu sitio. Solo el botón Confirmar guarda tu elección.</p>
    </form>
    """


def _render_confirmed(brand_name: str, summary: Dict[str, Any]) -> str:
    piloto = summary.get("piloto") or []
    self_do = summary.get("self") or []
    piloto_html = (
        "<ul class='ok-list'>"
        + "".join(f"<li>{html_lib.escape(t)}</li>" for t in piloto)
        + "</ul>"
        if piloto
        else "<p class='lede'>No dejaste ninguna acción para el piloto.</p>"
    )
    self_html = (
        "<ul class='ok-list'>"
        + "".join(f"<li>{html_lib.escape(t)}</li>" for t in self_do)
        + "</ul>"
        if self_do
        else "<p class='lede'>El piloto se ocupa de todas las que marcaste.</p>"
    )
    return f"""
    <p class="brand">CreceRank · Piloto automático</p>
    <h1>Listo, ya registramos tu elección</h1>
    <p class="lede">
      Dentro de poco el piloto automático hará las acciones que elegiste para
      <strong>{html_lib.escape(brand_name)}</strong>. Las que marcaste para ti quedan en tu lista.
    </p>
    <div class="card">
      <h2>El piloto hará</h2>
      {piloto_html}
    </div>
    <div class="card">
      <h2>Las haces tú</h2>
      {self_html}
    </div>
    <p class="note">Si quieres cambiar algo, responde el mail del piloto o escríbenos desde CreceRank.</p>
    """


@router.get("/aprobar")
def piloto_aprobar_view(
    batch_id: str = Query(..., max_length=64),
    token: str = Query(..., max_length=128),
    db: Session = Depends(get_db),
):
    batch = batches.find_batch_by_token(db, batch_id=batch_id.strip(), token=token.strip())
    if not batch:
        return _page(
            "<p class='brand'>CreceRank</p><h1>Enlace inválido o vencido</h1>"
            "<p class='lede'>Pide un nuevo mail al piloto automático.</p>",
            status_code=400,
        )
    brand = db.query(Brand).filter(Brand.id == batch.brand_id).first()
    name = brand_display_name(db, brand) if brand else "tu marca"
    if batch.status == "confirmed":
        return _page(_render_confirmed(name, batches.summarize_choices(batch)))
    items = batch.items if isinstance(batch.items, list) else []
    return _page(
        _render_choose_form(
            brand_name=name,
            batch_id=batch.id,
            token=token.strip(),
            items=items,
            mail_kind=batch.mail_kind or "auditoria",
        )
    )


@router.post("/aprobar")
async def piloto_aprobar_post(
    request: Request,
    batch_id: str = Form(...),
    token: str = Form(...),
    decision: str = Form("confirm"),
    db: Session = Depends(get_db),
):
    batch = batches.find_batch_by_token(db, batch_id=batch_id.strip(), token=token.strip())
    if not batch:
        return _page(
            "<p class='brand'>CreceRank</p><h1>Enlace inválido o vencido</h1>",
            status_code=400,
        )
    brand = db.query(Brand).filter(Brand.id == batch.brand_id).first()
    name = brand_display_name(db, brand) if brand else "tu marca"
    if batch.status == "confirmed":
        return _page(_render_confirmed(name, batches.summarize_choices(batch)))
    if (decision or "").strip().lower() not in ("confirm", "approve", "aceptar"):
        return _page("<h1>Decisión no válida</h1>", status_code=400)

    form = await request.form()
    items = batch.items if isinstance(batch.items, list) else []
    raw_choices: Dict[str, str] = {}
    for row in items:
        item_id = str(row.get("id") or "")
        raw_choices[item_id] = str(form.get(f"choice_{item_id}") or batches.CHOICE_PILOTO)
    try:
        batches.confirm_batch_choices(db, batch, raw_choices)
    except ValueError as exc:
        return _page(f"<h1>No se pudo guardar</h1><p class='lede'>{html_lib.escape(str(exc))}</p>", status_code=400)
    batches.notify_admin_after_confirm(db, batch, actor_email=batch.to_email or "")
    return _page(_render_confirmed(name, batches.summarize_choices(batch)))


class AprobarJsonBody(BaseModel):
    batch_id: str = Field(..., max_length=64)
    token: str = Field(..., max_length=128)
    choices: Dict[str, str] = Field(default_factory=dict)


@router.post("/aprobar-json")
def piloto_aprobar_json(body: AprobarJsonBody, db: Session = Depends(get_db)):
    batch = batches.find_batch_by_token(db, batch_id=body.batch_id.strip(), token=body.token.strip())
    if not batch:
        raise HTTPException(status_code=400, detail="Enlace inválido o vencido")
    if batch.status == "confirmed":
        return {"result": "already_confirmed", "summary": batches.summarize_choices(batch)}
    try:
        batches.confirm_batch_choices(db, batch, body.choices)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    batches.notify_admin_after_confirm(db, batch, actor_email=batch.to_email or "")
    return {"result": "confirmed", "summary": batches.summarize_choices(batch)}
