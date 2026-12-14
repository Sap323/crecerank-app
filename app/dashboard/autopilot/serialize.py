"""Serialización de proyectos Autopilot para API admin / cliente."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.dashboard.autopilot.models import AutopilotArtifact, AutopilotProject


def artifact_to_dict(art: AutopilotArtifact) -> Dict[str, Any]:
    return {
        "id": art.id,
        "kind": art.kind,
        "content": art.content,
        "payload": art.payload,
        "target_url": art.target_url,
        "version": art.version,
        "payload_hash": art.payload_hash,
        "created_at": art.created_at.isoformat() if art.created_at else None,
    }


def project_to_dict(
    project: AutopilotProject,
    *,
    artifacts: Optional[List[AutopilotArtifact]] = None,
) -> Dict[str, Any]:
    arts = artifacts
    if arts is None:
        arts = list(project.artifacts or [])
    return {
        "id": project.id,
        "brand_id": project.brand_id,
        "code": project.code,
        "type": project.type,
        "status": project.status,
        "title": project.title,
        "brief": project.brief,
        "why_now": project.why_now,
        "expected_outcome": project.expected_outcome,
        "evidence": project.evidence,
        "steps": project.steps,
        "score": project.score,
        "score_breakdown": project.score_breakdown,
        "priority_rank": project.priority_rank,
        "fingerprint": project.fingerprint,
        "source": project.source,
        "source_check_id": project.source_check_id,
        "listado_url": project.listado_url,
        "selected_option": project.selected_option,
        "operator_notes": project.operator_notes,
        "measurement": project.measurement,
        "discard_reason": project.discard_reason,
        "created_at": project.created_at.isoformat() if project.created_at else None,
        "updated_at": project.updated_at.isoformat() if project.updated_at else None,
        "started_at": project.started_at.isoformat() if project.started_at else None,
        "completed_at": project.completed_at.isoformat() if project.completed_at else None,
        "artifacts": [artifact_to_dict(a) for a in sorted(arts, key=lambda x: x.created_at or x.id)],
        "has_client_token": bool(project.client_token_hash),
    }
