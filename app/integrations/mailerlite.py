"""
Sincronización de suscriptores con MailerLite (API v2).

Variables:
  MAILERLITE_API_KEY — token de integraciones (MailerLite → Integrations → API).
  MAILERLITE_GROUP_PRUEBA_ID, MAILERLITE_GROUP_INICIAL_ID, MAILERLITE_GROUP_PROFESIONAL_ID,
  MAILERLITE_GROUP_AGENCIA_ID (opcional)
  — IDs numéricos de cada grupo (Audience → Groups → grupo → URL o detalle).

PUT /subscribers/:id con `groups` reemplaza membresía: el contacto sale de los grupos no listados.
Mantenemos otros grupos que no sean los tres de plan CreceRank y añadimos el grupo del plan actual.
"""
from __future__ import annotations

import logging
import os
import threading
from typing import Any, Dict, List, Optional
from urllib.parse import quote

import httpx

from app.plans import (
    PLAN_ADMIN,
    PLAN_AGENCIA,
    PLAN_EQUIPO,
    PLAN_INICIAL,
    PLAN_PRUEBA,
    PLAN_PROFESIONAL,
    stored_plan,
)

logger = logging.getLogger(__name__)

MAILERLITE_API_BASE = "https://connect.mailerlite.com/api"


def _api_key() -> str:
    return (os.getenv("MAILERLITE_API_KEY") or "").strip()


def _group_prueba() -> str:
    return (os.getenv("MAILERLITE_GROUP_PRUEBA_ID") or "").strip()


def _group_inicial() -> str:
    return (os.getenv("MAILERLITE_GROUP_INICIAL_ID") or "").strip()


def _group_profesional() -> str:
    return (os.getenv("MAILERLITE_GROUP_PROFESIONAL_ID") or "").strip()


def _group_agencia() -> str:
    return (os.getenv("MAILERLITE_GROUP_AGENCIA_ID") or "").strip()


def mailerlite_sync_configured() -> bool:
    if not _api_key():
        return False
    return bool(_group_prueba() and _group_inicial() and _group_profesional())


def _crece_plan_group_ids() -> List[str]:
    return [x for x in (_group_prueba(), _group_inicial(), _group_profesional(), _group_agencia()) if x]


def _target_group_id_for_plan(plan_stored: str) -> Optional[str]:
    if plan_stored == PLAN_PRUEBA:
        return _group_prueba() or None
    if plan_stored == PLAN_INICIAL:
        return _group_inicial() or None
    if plan_stored == PLAN_PROFESIONAL:
        return _group_profesional() or None
    if plan_stored == PLAN_AGENCIA:
        return _group_agencia() or None
    return None


def _headers() -> Dict[str, str]:
    return {
        "Authorization": f"Bearer {_api_key()}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def _group_ids_from_payload(data: Dict[str, Any]) -> List[str]:
    groups = data.get("groups") or []
    out: List[str] = []
    for g in groups:
        if isinstance(g, dict):
            gid = g.get("id")
            if gid is not None:
                out.append(str(gid))
        elif isinstance(g, str):
            out.append(g)
    return out


def sync_subscriber_for_plan(
    *,
    email: str,
    name: Optional[str],
    plan_stored: str,
    phone: Optional[str] = None,
) -> None:
    """
    Crea o actualiza el contacto y lo deja solo en el grupo de plan indicado
    (conservando pertenencia a otros grupos que no sean los tres de plan CreceRank).
    """
    if not mailerlite_sync_configured():
        return
    if plan_stored in (PLAN_ADMIN, PLAN_EQUIPO):
        return
    if plan_stored not in (PLAN_PRUEBA, PLAN_INICIAL, PLAN_PROFESIONAL, PLAN_AGENCIA):
        return
    em = (email or "").strip().lower()
    if not em:
        return
    target = _target_group_id_for_plan(plan_stored)
    if not target:
        return
    crece_ids = set(_crece_plan_group_ids())
    fields: Dict[str, Any] = {}
    if name and str(name).strip():
        fields["name"] = str(name).strip()[:255]
    ph = (phone or "").strip()
    if ph:
        fields["phone"] = ph[:32]

    path_email = quote(em, safe="")

    with httpx.Client(timeout=15.0) as client:
        r = client.get(
            f"{MAILERLITE_API_BASE}/subscribers/{path_email}",
            headers=_headers(),
            params={"include": "groups"},
        )
        if r.status_code == 404:
            body: Dict[str, Any] = {"email": em, "groups": [target]}
            if fields:
                body["fields"] = fields
            cr = client.post(f"{MAILERLITE_API_BASE}/subscribers", headers=_headers(), json=body)
            if cr.status_code not in (200, 201):
                logger.warning(
                    "MailerLite POST subscriber failed: %s %s",
                    cr.status_code,
                    cr.text[:500],
                )
            return
        if r.status_code != 200:
            logger.warning(
                "MailerLite GET subscriber failed: %s %s",
                r.status_code,
                r.text[:500],
            )
            return
        payload = r.json()
        sub = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(sub, dict):
            logger.warning("MailerLite GET subscriber: unexpected JSON")
            return
        sid = sub.get("id")
        if not sid:
            logger.warning("MailerLite subscriber sin id")
            return
        current = set(_group_ids_from_payload(sub))
        if not current:
            r2 = client.get(
                f"{MAILERLITE_API_BASE}/subscribers/{sid}",
                headers=_headers(),
                params={"include": "groups"},
            )
            if r2.status_code == 200:
                p2 = r2.json()
                s2 = p2.get("data") if isinstance(p2, dict) else None
                if isinstance(s2, dict):
                    current = set(_group_ids_from_payload(s2))
        other = [g for g in current if g not in crece_ids]
        new_groups = list(dict.fromkeys(other + [target]))
        put_body: Dict[str, Any] = {"groups": new_groups}
        if fields:
            put_body["fields"] = fields
        pr = client.put(
            f"{MAILERLITE_API_BASE}/subscribers/{sid}",
            headers=_headers(),
            json=put_body,
        )
        if pr.status_code != 200:
            logger.warning(
                "MailerLite PUT subscriber failed: %s %s",
                pr.status_code,
                pr.text[:500],
            )


def schedule_mailerlite_sync_for_user(user: Any) -> None:
    """No bloquea la request HTTP; errores solo en log."""
    if not mailerlite_sync_configured():
        return
    try:
        plan = stored_plan(user)
        email = getattr(user, "email", None) or ""
        name = getattr(user, "name", None)
        phone = getattr(user, "phone", None)
    except Exception:
        logger.exception("MailerLite: no se pudo leer usuario para sync")
        return

    def _run() -> None:
        try:
            sync_subscriber_for_plan(
                email=email,
                name=name,
                plan_stored=plan,
                phone=phone,
            )
        except Exception:
            logger.exception("MailerLite sync falló para %s", email)

    threading.Thread(target=_run, daemon=True).start()
