"""Publicación simple vía CMS (borradores WordPress)."""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.dashboard.autopilot.models import AutopilotArtifact, AutopilotProject
from app.dashboard.cms.connections import get_connection, wordpress_credentials
from app.dashboard.cms.wordpress import WordPressError, create_draft_post
from app.setup.models import Brand

logger = logging.getLogger(__name__)

# Tipos Autopilot que ya pueden ir a borrador WP.
DRAFTABLE_TYPES = frozenset({"new_page", "own_data", "content_refresh", "faq_block"})

_CS_ASIDE_RE = re.compile(r'<aside class="cs-disclaimer">[\s\S]*?</aside>', re.I)
_CS_CAROUSEL_RE = re.compile(r'<section class="cs-carousel"[\s\S]*?</section>', re.I)
_SCRIPT_RE = re.compile(r"<script\b[^>]*>[\s\S]*?</script>", re.I)


def strip_cs_chrome(html: str) -> str:
    text = str(html or "")
    text = _CS_ASIDE_RE.sub("", text)
    text = _CS_CAROUSEL_RE.sub("", text)
    text = _SCRIPT_RE.sub("", text)
    return text.strip()


def _latest_artifact(db: Session, project: AutopilotProject) -> Optional[AutopilotArtifact]:
    return (
        db.query(AutopilotArtifact)
        .filter(AutopilotArtifact.project_id == project.id)
        .order_by(AutopilotArtifact.created_at.desc(), AutopilotArtifact.version.desc())
        .first()
    )


def _html_from_artifact(art: Optional[AutopilotArtifact]) -> str:
    if art is None:
        return ""
    payload = art.payload if isinstance(art.payload, dict) else {}
    for key in ("html", "content_html", "body_html"):
        raw = payload.get(key)
        if isinstance(raw, str) and raw.strip():
            return strip_cs_chrome(raw)
    content = str(art.content or "").strip()
    if "<" in content and ">" in content:
        return strip_cs_chrome(content)
    if content:
        # Plain text → párrafos simples
        paras = [f"<p>{line}</p>" for line in content.split("\n\n") if line.strip()]
        return "\n".join(paras) if paras else f"<p>{content}</p>"
    return ""


def create_wordpress_draft_for_project(
    db: Session,
    brand: Brand,
    project: AutopilotProject,
) -> Dict[str, Any]:
    """Crea un borrador WP a partir del último artefacto del proyecto."""
    if project.type not in DRAFTABLE_TYPES:
        return {
            "published": False,
            "reason": "unsupported_type",
            "detail": f"El tipo {project.type} aún no se publica en WordPress.",
        }
    creds = wordpress_credentials(db, brand.id)
    if not creds:
        return {
            "published": False,
            "reason": "no_connection",
            "detail": "Conecta WordPress en el Piloto para crear el borrador.",
        }
    art = _latest_artifact(db, project)
    html = _html_from_artifact(art)
    if not html:
        html = (
            f"<p>{project.title}</p>"
            f"<p>{project.why_now or ''}</p>"
            "<p><em>Borrador creado por CreceRank Autopilot. Completar antes de publicar.</em></p>"
        )
    title = project.title
    if art and isinstance(art.payload, dict) and art.payload.get("title"):
        title = str(art.payload["title"])
    try:
        result = create_draft_post(
            site_url=creds["site_url"],
            username=creds["username"],
            app_password=creds["app_password"],
            title=title,
            content_html=html,
            excerpt=str(project.why_now or "")[:300],
        )
    except WordPressError as exc:
        logger.warning("wordpress draft failed brand=%s project=%s: %s", brand.id, project.code, exc)
        conn = get_connection(db, brand.id)
        if conn is not None:
            conn.status = "error"
            conn.last_error = str(exc)
            db.commit()
        return {"published": False, "reason": "wordpress_error", "detail": str(exc)}

    # Guardar evidencia de publicación en el artefacto
    if art is not None:
        payload = dict(art.payload or {})
        payload["wordpress"] = {
            "post_id": result.get("post_id"),
            "edit_url": result.get("edit_url"),
            "link": result.get("link"),
            "status": result.get("status"),
        }
        art.payload = payload
        if result.get("edit_url"):
            art.target_url = str(result["edit_url"])[:1024]
        from sqlalchemy.orm.attributes import flag_modified

        flag_modified(art, "payload")
        db.commit()

    return {
        "published": True,
        "as": "draft",
        "post_id": result.get("post_id"),
        "edit_url": result.get("edit_url"),
        "link": result.get("link"),
        "site_url": result.get("site_url"),
    }


def create_wordpress_draft_raw(
    db: Session,
    brand_id: str,
    *,
    title: str,
    content_html: str,
    excerpt: str = "",
) -> Dict[str, Any]:
    """Borrador directo desde el Piloto (artículo generado en la simulación)."""
    creds = wordpress_credentials(db, brand_id)
    if not creds:
        return {
            "published": False,
            "reason": "no_connection",
            "detail": "Conecta WordPress primero.",
        }
    html = strip_cs_chrome(content_html)
    if not html:
        return {"published": False, "reason": "empty_content", "detail": "No hay HTML para el borrador."}
    try:
        result = create_draft_post(
            site_url=creds["site_url"],
            username=creds["username"],
            app_password=creds["app_password"],
            title=title or "Borrador CreceRank",
            content_html=html,
            excerpt=excerpt[:300],
        )
    except WordPressError as exc:
        return {"published": False, "reason": "wordpress_error", "detail": str(exc)}
    return {
        "published": True,
        "as": "draft",
        "post_id": result.get("post_id"),
        "edit_url": result.get("edit_url"),
        "link": result.get("link"),
        "site_url": result.get("site_url"),
    }
