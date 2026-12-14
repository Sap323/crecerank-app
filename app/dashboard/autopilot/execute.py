"""Ejecutores por tipo: generan artefactos tras approved_to_run."""
from __future__ import annotations

import hashlib
import json
import logging
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.dashboard.autopilot.config import STATUS_WAITING_BRAND_DATA
from app.dashboard.autopilot.models import AutopilotArtifact, AutopilotProject
from app.dashboard.autopilot import pipeline as pipe
from app.setup.models import Brand

logger = logging.getLogger(__name__)


def _payload_hash(content: str, payload: Optional[Dict[str, Any]] = None) -> str:
    raw = content or ""
    if payload is not None:
        raw += "\n" + json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _save_artifact(
    db: Session,
    project: AutopilotProject,
    *,
    kind: str,
    content: str,
    payload: Optional[Dict[str, Any]] = None,
    target_url: Optional[str] = None,
) -> AutopilotArtifact:
    art = AutopilotArtifact(
        project_id=project.id,
        kind=kind,
        content=content,
        payload=payload,
        target_url=target_url or project.listado_url,
        version=1,
        payload_hash=_payload_hash(content, payload),
    )
    db.add(art)
    db.flush()
    return art


def _brand_name(db: Session, brand: Brand) -> str:
    from app.setup.brand_display import brand_display_name

    return brand_display_name(db, brand) or brand.official_name or brand.url or "la marca"


def execute_third_party_listing(db: Session, brand: Brand, project: AutopilotProject) -> AutopilotArtifact:
    from app.dashboard.admin_camino_geo import build_listado_outreach_bundle

    evidence = project.evidence if isinstance(project.evidence, dict) else {}
    item = {
        "url": project.listado_url or evidence.get("url") or "",
        "label": evidence.get("name") or project.title,
        "cites": int(evidence.get("citation_count") or 0),
    }
    try:
        bundle = build_listado_outreach_bundle(db, brand.id, [item])
    except Exception as exc:
        logger.exception("listado outreach failed")
        content = (
            f"Asunto: Inclusión de {_brand_name(db, brand)} en {item['label']}\n\n"
            f"Hola,\n\nEscribo porque las respuestas de IA citan {item.get('url') or item['label']} "
            f"y {_brand_name(db, brand)} aún no figura. ¿Podemos sumar una ficha?\n\n"
            f"(Borrador de respaldo; error al buscar contacto: {exc})"
        )
        return _save_artifact(db, project, kind="outreach_draft", content=content, payload={"fallback": True})

    mails = bundle.get("mails") if isinstance(bundle, dict) else None
    lines: List[str] = []
    if isinstance(mails, list):
        for mail in mails:
            if not isinstance(mail, dict):
                continue
            lines.append(f"Para: {mail.get('to') or '—'}")
            lines.append(f"Asunto: {mail.get('subject') or ''}")
            lines.append(str(mail.get("body") or mail.get("text") or ""))
            lines.append("---")
    content = "\n".join(lines).strip() or "No se pudo armar el mail del listado."
    return _save_artifact(
        db,
        project,
        kind="outreach_draft",
        content=content,
        payload=bundle if isinstance(bundle, dict) else {"mails": mails},
        target_url=item.get("url"),
    )


def execute_technical_fix(db: Session, brand: Brand, project: AutopilotProject) -> AutopilotArtifact:
    evidence = project.evidence if isinstance(project.evidence, dict) else {}
    cid = str(evidence.get("check_id") or project.source_check_id or "").strip()
    host = (brand.url or "").rstrip("/")
    if cid in ("llms_txt", "llm_txt"):
        name = _brand_name(db, brand)
        content = (
            f"# {name}\n\n"
            f"> Resumen para asistentes de IA.\n\n"
            f"- Sitio: {host}\n"
            f"- Marca: {name}\n"
            f"- Qué hacemos: (completar en una frase)\n"
            f"- Páginas clave: {host}/\n"
            f"- Contacto: (completar)\n"
        )
        return _save_artifact(
            db, project, kind="llms_txt", content=content, target_url=f"{host}/llms.txt"
        )
    if cid == "robots_txt" or cid == "ai_crawlers_access":
        content = (
            "User-agent: GPTBot\nAllow: /\n\n"
            "User-agent: ChatGPT-User\nAllow: /\n\n"
            "User-agent: Google-Extended\nAllow: /\n\n"
            "User-agent: anthropic-ai\nAllow: /\n\n"
            "User-agent: ClaudeBot\nAllow: /\n\n"
            "User-agent: PerplexityBot\nAllow: /\n"
        )
        return _save_artifact(
            db, project, kind="robots_patch", content=content, target_url=f"{host}/robots.txt"
        )
    if cid == "structured_data":
        name = _brand_name(db, brand)
        payload = {
            "@context": "https://schema.org",
            "@type": "Organization",
            "name": name,
            "url": host,
        }
        content = json.dumps(payload, ensure_ascii=False, indent=2)
        return _save_artifact(db, project, kind="schema_jsonld", content=content, payload=payload)
    summary = str(evidence.get("summary") or project.why_now or "")
    content = f"Arreglo técnico: {project.title}\n\n{summary}\n\nAplicar en {host}."
    return _save_artifact(db, project, kind="brief", content=content)


def execute_authority_fix(db: Session, brand: Brand, project: AutopilotProject) -> AutopilotArtifact:
    name = _brand_name(db, brand)
    content = (
        f"Mejora de autoridad para {name}\n\n"
        f"Por qué ahora: {project.why_now or ''}\n\n"
        "Checklist:\n"
        "- Página Sobre nosotros con historia, equipo y datos de contacto\n"
        "- Autores reales con bio en el blog\n"
        "- Organización en schema.org (name, url, logo, sameAs)\n"
        "- Señales E-E-A-T visibles en home y fichas de servicio\n\n"
        "No inventar cargos ni personas que no existan en el sitio."
    )
    return _save_artifact(db, project, kind="brief", content=content)


def execute_entity_fix(db: Session, brand: Brand, project: AutopilotProject) -> AutopilotArtifact:
    evidence = project.evidence if isinstance(project.evidence, dict) else {}
    name = evidence.get("brand_name") or _brand_name(db, brand)
    country = evidence.get("country") or ""
    content = (
        f"Ficha de entidad: {name}\n\n"
        f"País / mercado: {country or '(completar)'}\n"
        "Nombre oficial (exacto):\n"
        "Categoría / vertical:\n"
        "Fundación / años:\n"
        "Hechos que las IA suelen confundir (corregir):\n"
        "- \n\n"
        "Dónde aplicar: Sobre nosotros, schema Organization, llms.txt, FAQ.\n"
    )
    return _save_artifact(db, project, kind="brief", content=content, payload={"entity": evidence})


def execute_external_content(db: Session, brand: Brand, project: AutopilotProject) -> AutopilotArtifact:
    name = _brand_name(db, brand)
    content = (
        f"Guion 20 s para redes de {name}\n\n"
        "0–3 s. Dato o pregunta concreta en pantalla.\n"
        "3–12 s. Tres cortes con un criterio cada uno.\n"
        f"12–20 s. {name} en texto: “Compara esto antes de elegir.”\n"
        "Cierra con enlace a la nota o estudio cuando esté publicado.\n\n"
        "No se sube a ninguna cuenta hasta que el cliente apruebe."
    )
    return _save_artifact(db, project, kind="brief", content=content, payload={"channel": "social_video"})


def execute_ugc_comment(db: Session, brand: Brand, project: AutopilotProject) -> AutopilotArtifact:
    evidence = project.evidence if isinstance(project.evidence, dict) else {}
    ugc = evidence.get("ugc") if isinstance(evidence.get("ugc"), dict) else {}
    channel = str(evidence.get("channel") or ugc.get("channel") or "red").strip()
    url = str(evidence.get("url") or ugc.get("url") or project.listado_url or "").strip()
    comment = str(
        evidence.get("suggested_comment") or ugc.get("comment") or ""
    ).strip()
    name = _brand_name(db, brand)
    if not comment:
        comment = (
            f"Aporte útil de {name}: un dato concreto del rubro, sin pitch agresivo. "
            "Enlace solo si aporta contexto."
        )
    content = (
        f"Comentario para {channel}\n\n"
        f"URL: {url or '—'}\n\n"
        f"{comment}\n\n"
        "No se publica hasta que el cliente apruebe."
    )
    return _save_artifact(
        db,
        project,
        kind="comment_draft",
        content=content,
        payload={"channel": channel, "url": url, "comment": comment},
    )


def execute_social_text(db: Session, brand: Brand, project: AutopilotProject) -> AutopilotArtifact:
    evidence = project.evidence if isinstance(project.evidence, dict) else {}
    social = evidence.get("social") if isinstance(evidence.get("social"), dict) else {}
    channel = str(evidence.get("channel") or social.get("channel") or "redes").strip()
    angle = str(evidence.get("angle") or social.get("angle") or "").strip()
    name = _brand_name(db, brand)
    content = (
        f"Texto para {channel} — {name}\n\n"
        f"{project.title}\n\n"
        f"{project.why_now or ''}\n\n"
        f"{f'Ángulo: {angle}' if angle else ''}\n\n"
        "Borrador:\n"
        f"Un hallazgo concreto de {name}, por qué importa en el mercado, "
        "y una pregunta al final para abrir conversación.\n\n"
        "No se publica en la cuenta social hasta que el cliente apruebe."
    ).strip()
    return _save_artifact(
        db,
        project,
        kind="social_draft",
        content=content,
        payload={"channel": channel, "angle": angle},
    )


def execute_faq_block(db: Session, brand: Brand, project: AutopilotProject) -> AutopilotArtifact:
    evidence = project.evidence if isinstance(project.evidence, dict) else {}
    prompt = str(evidence.get("prompt_text") or project.title)
    name = _brand_name(db, brand)
    faq = [
        {
            "question": prompt if prompt.endswith("?") else f"¿{prompt}?",
            "answer": (
                f"{name} responde este punto con criterios claros, datos verificables "
                "y una llamada a la acción. Completar con hechos reales de la marca."
            ),
        },
        {
            "question": f"¿Qué diferencia a {name}?",
            "answer": f"Completar con 2–3 diferenciadores reales de {name}.",
        },
    ]
    schema = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": row["question"],
                "acceptedAnswer": {"@type": "Answer", "text": row["answer"]},
            }
            for row in faq
        ],
    }
    content = "FAQ\n\n" + "\n\n".join(f"P: {r['question']}\nR: {r['answer']}" for r in faq)
    content += "\n\nJSON-LD:\n" + json.dumps(schema, ensure_ascii=False, indent=2)
    return _save_artifact(
        db, project, kind="faq_block", content=content, payload={"faq": faq, "schema": schema}
    )


def execute_content_refresh(db: Session, brand: Brand, project: AutopilotProject) -> AutopilotArtifact:
    evidence = project.evidence if isinstance(project.evidence, dict) else {}
    url = project.listado_url or (evidence.get("url") if isinstance(evidence, dict) else None) or brand.url
    content = (
        f"Refresh de contenido\n\n"
        f"URL: {url}\n"
        f"Por qué: {project.why_now or ''}\n\n"
        "Cambios sugeridos:\n"
        "- Actualizar cifras y fechas\n"
        "- Añadir FAQ corto con schema\n"
        "- Mencionar la marca en H1/H2 y resumen\n"
        "- Revisar enlaces rotos y fuentes\n"
    )
    return _save_artifact(db, project, kind="rewrite_diff", content=content, target_url=url)


def execute_new_page(db: Session, brand: Brand, project: AutopilotProject) -> AutopilotArtifact:
    evidence = project.evidence if isinstance(project.evidence, dict) else {}
    keyword = ""
    if isinstance(evidence.get("idea"), dict):
        keyword = str(evidence["idea"].get("keyword") or evidence["idea"].get("title") or "")
    keyword = keyword or str(evidence.get("keyword") or project.title)
    # Dispara Content Studio en background; el brief queda ya para revisar.
    job_id = None
    try:
        from app.dashboard.admin_camino_geo import start_piloto_article_job

        started = start_piloto_article_job(brand.id, keyword)
        job_id = (started or {}).get("job_id")
    except Exception:
        logger.exception("new_page content studio start failed project=%s", project.code)

    content = (
        f"Brief de página nueva\n\n"
        f"Keyword / tema: {keyword}\n"
        f"Título: {project.title}\n"
        f"Por qué: {project.why_now or ''}\n\n"
        "Estructura: H1, intro con respuesta directa, 3 secciones, FAQ, CTA.\n"
        "Usar solo autores reales del sitio.\n"
    )
    if job_id:
        content += f"\nGeneración Content Studio en curso (job {job_id}). Puedes pegar el HTML aquí al terminar."
    return _save_artifact(
        db,
        project,
        kind="brief",
        content=content,
        payload={"keyword": keyword, "content_studio_job_id": job_id},
    )


def execute_own_data(db: Session, brand: Brand, project: AutopilotProject) -> AutopilotArtifact:
    evidence = project.evidence if isinstance(project.evidence, dict) else {}
    needs = evidence.get("needs") or []
    if isinstance(evidence.get("own_data"), dict):
        needs = evidence["own_data"].get("needs") or needs
    lines = [f"- {n}" for n in needs] if isinstance(needs, list) else ["- Al menos una cifra con período"]
    content = (
        f"Brief con datos solo de la marca\n\n"
        f"{project.title}\n\n"
        f"{project.why_now or ''}\n\n"
        "Datos que tiene que enviar el cliente:\n"
        + "\n".join(lines)
        + "\n\nSin esos números no se redacta el artículo."
    )
    art = _save_artifact(db, project, kind="brief", content=content, payload={"needs": needs})
    pipe.mark_waiting_brand_data(db, project)
    return art


EXECUTORS = {
    "third_party_listing": execute_third_party_listing,
    "technical_fix": execute_technical_fix,
    "authority_fix": execute_authority_fix,
    "entity_fix": execute_entity_fix,
    "external_content": execute_external_content,
    "ugc_comment": execute_ugc_comment,
    "social_text": execute_social_text,
    "faq_block": execute_faq_block,
    "content_refresh": execute_content_refresh,
    "new_page": execute_new_page,
    "own_data": execute_own_data,
}


def execute_approved_project(db: Session, brand: Brand, project: AutopilotProject) -> Dict[str, Any]:
    """Corre el ejecutor del tipo y deja el proyecto en operator_review (o waiting_brand_data)."""
    from app.dashboard.autopilot.config import STATUS_APPROVED_TO_RUN

    if project.status != STATUS_APPROVED_TO_RUN:
        raise ValueError(f"El proyecto debe estar approved_to_run (ahora: {project.status})")

    pipe.mark_in_progress(db, project)
    fn = EXECUTORS.get(project.type)
    if not fn:
        art = _save_artifact(
            db,
            project,
            kind="brief",
            content=f"Tipo {project.type}: {project.title}\n\n{project.why_now or ''}",
        )
    else:
        art = fn(db, brand, project)

    db.refresh(project)
    if project.status != STATUS_WAITING_BRAND_DATA:
        pipe.mark_operator_review(db, project)
    db.commit()
    return {"project_id": project.id, "artifact_id": art.id, "status": project.status}
