"""
Endpoints llamados por cron externo (Render Cron, GitHub Actions, etc.).
Protegidos con CRON_SECRET (header X-Cron-Secret).

Diagnóstico sin disparar análisis: GET /internal/cron/daily-analyses/status (mismo header).
Keep-alive cola (plan Free): POST o GET /internal/cron/scan-queue/wake cada ~10 min (mismo header).
"""
from __future__ import annotations

import logging
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.auth.models import User
from app.database import get_db
from app.dashboard.daily_auto_scan import (
    DAILY_CRON_SOURCE,
    daily_auto_scan_enabled,
    preview_weekly_auto_scan_stats,
    run_daily_auto_scans_for_all_users,
)
from app.dashboard.chatgpt_ad_library_cron import run_due_ad_captures
from app.dashboard.models import Scan
from app.plans import PLAN_ADMIN, effective_plan, user_eligible_for_weekly_auto_scan
from app.setup.models import Brand

router = APIRouter()
logger = logging.getLogger(__name__)


def _resolve_weekly_cron_shard(
    shard_query: int,
    shards_query: int,
) -> tuple[int, int]:
    """
    Query ?shard=&shards= o env WEEKLY_CRON_SHARD / WEEKLY_CRON_SHARDS (útil en jobs de Render).
    Por defecto shard=0, shards=1 → todas las marcas en una sola corrida.
    """
    shards = shards_query
    shard = shard_query
    env_shards = (os.getenv("WEEKLY_CRON_SHARDS") or "").strip()
    if env_shards:
        try:
            shards = int(env_shards)
        except ValueError:
            pass
        env_shard = (os.getenv("WEEKLY_CRON_SHARD") or "0").strip()
        try:
            shard = int(env_shard)
        except ValueError:
            shard = 0
    shards = max(1, min(16, shards))
    shard = max(0, min(shards - 1, shard))
    return shard, shards


def _verify_cron_secret(request: Request) -> None:
    expected = (os.getenv("CRON_SECRET") or "").strip()
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="CRON_SECRET no configurado en el servidor",
        )
    got = (request.headers.get("X-Cron-Secret") or "").strip()
    if not secrets.compare_digest(got, expected):
        raise HTTPException(status_code=403, detail="Forbidden")


@router.post("/ahrefs-snapshot")
def cron_ahrefs_snapshot(request: Request, db: Session = Depends(get_db)):
    """Snapshot diario de Ahrefs para crecerank.com. Independiente del dashboard interno."""
    _verify_cron_secret(request)
    from app.dashboard.admin_metrics import refresh_ahrefs_snapshot

    return refresh_ahrefs_snapshot(db, force=True)


@router.post("/chatgpt-ad-library")
def cron_chatgpt_ad_library(
    request: Request,
    db: Session = Depends(get_db),
    repetitions: int = Query(2, ge=1, le=10),
    shards: int = Query(1, ge=1, le=32),
    shard: Optional[int] = Query(None, ge=0, le=31),
    countries: str = Query(
        "",
        description="ISO-2 separados por coma; vacío usa CHATGPT_AD_CRON_COUNTRIES",
    ),
):
    """
    Captura prompts activos cuya cadencia venció. Con ``shards=4`` rota el corpus
    completo en cuatro días; sin ``shard`` el índice diario se calcula en UTC.
    Cancela antes de lanzar si la proyección supera el presupuesto mensual.
    """
    _verify_cron_secret(request)
    try:
        configured_countries = (
            countries.strip()
            or (os.getenv("CHATGPT_AD_CRON_COUNTRIES") or "").strip()
        )
        if not configured_countries:
            raise ValueError(
                "countries o CHATGPT_AD_CRON_COUNTRIES es obligatorio para el cron"
            )
        return run_due_ad_captures(
            db,
            repetitions=repetitions,
            shards=shards,
            shard=shard,
            countries=[
                value for value in configured_countries.split(",") if value.strip()
            ],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("cron chatgpt-ad-library failed")
        raise HTTPException(status_code=500, detail=str(exc)[:500]) from exc


@router.post("/daily-analyses")
def cron_daily_analyses(
    request: Request,
    db: Session = Depends(get_db),
    shard: int = Query(0, ge=0, le=15, description="Índice de partición (0 … shards-1)"),
    shards: int = Query(1, ge=1, le=16, description="Particiones totales (p. ej. 2 para dos crons)"),
):
    """
    Dispara el análisis automático **semanal** para usuarios con acceso activo (Inicial, Profesional,
    Admin, Prueba con trial vigente; no Equipo interno ni Prueba vencida). Una corrida por marca, inicios escalonados
    según cantidad de prompts (DAILY_CRON_SECONDS_PER_PROMPT, tope DAILY_CRON_MAX_GAP_SECONDS,
    suelo DAILY_CRON_STAGGER_SECONDS).

    Programar el cron externo **una vez por semana** alineado a la ventana en America/Montevideo
    (viernes/sábado/domingo de noche, 01:00 UY → sábado/domingo/lunes 04:00 UTC, UY sin DST).

    **Cola:** un cron a la 01:00 UY el sábado, domingo y lunes UTC (`0 4 * * 6,0,1`) con
    `?shards=3`. El comando elige el shard según el día (sábado=0, domingo=1, lunes=2),
    un tercio de las marcas cada noche. También se puede llamar con `?shard=&shards=3` a mano.

    Requiere DAILY_AUTO_SCAN_ENABLED=1 y CRON_SECRET.

    La petición HTTP suele durar segundos: solo inserta scans en cola y dispara el worker del primero.
    Los análisis largos corren en background (un scan a la vez en toda la app). Revisá el JSON:
    skipped_by_reason (p. ej. not_weekly_scan_eligible, no_prompts, no_variations, scan_already_running).
    """
    _verify_cron_secret(request)
    shard, shards = _resolve_weekly_cron_shard(shard, shards)
    if not daily_auto_scan_enabled():
        return {
            "ok": True,
            "skipped": True,
            "reason": "Set DAILY_AUTO_SCAN_ENABLED=1 to run admin auto analyses",
            "note": "Sin esta variable el cron HTTP puede verse “exitoso” pero no programa ningún scan.",
            "shard": shard,
            "shards": shards,
        }
    try:
        result = run_daily_auto_scans_for_all_users(db, shard=shard, shards=shards)
    except Exception as exc:
        logger.exception(
            "cron daily-analyses failed shard=%s shards=%s",
            shard,
            shards,
        )
        try:
            db.rollback()
        except Exception:
            pass
        raise HTTPException(
            status_code=500,
            detail={
                "error": str(exc)[:500],
                "shard": shard,
                "shards": shards,
                "hint": (
                    "Usá la URL del API (BACKEND_URL o *.onrender.com), no el dominio del front si solo sirve SPA. "
                    "Revisá logs del servicio web en Render."
                ),
            },
        ) from exc
    return {"ok": True, "skipped": False, **result}


@router.post("/geo-digest")
def cron_geo_digest(
    request: Request,
    db: Session = Depends(get_db),
    dry_run: bool = Query(False),
    force: bool = Query(False, description="Ignora el día de la semana (solo para pruebas)"),
):
    """
    Digest GEO: genera y envía un tema por marca (trial: 4 temas; pago: +3).
    Programar miércoles y viernes ~10:00 UY (13:00 UTC). Requiere GEO_DIGEST_CRON_ENABLED=1.
    No corre lun/mar. Salta el día 0, 2 y 7 desde el alta (MailerLite).
    """
    _verify_cron_secret(request)
    from app.dashboard.geo_digest_cron import run_geo_digest_cron

    try:
        return run_geo_digest_cron(db, dry_run=dry_run, force_weekday=force)
    except Exception as exc:
        logger.exception("cron geo-digest failed")
        raise HTTPException(status_code=500, detail=str(exc)[:500]) from exc


@router.post("/autopilot-daily")
def cron_autopilot_daily(
    request: Request,
    db: Session = Depends(get_db),
    dry_run: bool = Query(False),
    force: bool = Query(False, description="Ignora AUTOPILOT_CRON_ENABLED / AUTOPILOT_PAUSED"),
    brand_id: Optional[str] = Query(None, description="Solo una marca (pruebas)"),
    limit: Optional[int] = Query(None, ge=1, le=500),
):
    """
    Autopilot fase 1A: candidatos diarios por reglas (sin LLM).
    Solo marcas Profesional+. Requiere AUTOPILOT_CRON_ENABLED=1 (o force=1).
    No envía correo ni promueve a suggested (eso es la corrida semanal).
    """
    _verify_cron_secret(request)
    from app.dashboard.autopilot.cron import run_autopilot_daily_cron

    try:
        return run_autopilot_daily_cron(
            db,
            dry_run=dry_run,
            brand_id=(brand_id or "").strip() or None,
            limit=limit,
            force=force,
        )
    except Exception as exc:
        logger.exception("cron autopilot-daily failed")
        raise HTTPException(status_code=500, detail=str(exc)[:500]) from exc


@router.post("/no-brand-nudge")
def cron_no_brand_nudge(
    request: Request,
    db: Session = Depends(get_db),
    dry_run: bool = Query(False),
    backlog: bool = Query(False),
):
    """
    Un mail a quienes se registraron y no crearon marca, según si vieron el setup o no.
    Dentro de las primeras 24 h desde el alta. Requiere NO_BRAND_NUDGE_CRON_ENABLED=1.
    Programar cada hora (`0 * * * *` UTC) para que el primer tick entre en esas 24 h.
    ?backlog=true: una vez, a cuentas viejas fuera de esa ventana (no reenvía a quien ya lo recibió).
    """
    _verify_cron_secret(request)
    from app.auth.no_brand_nudge import run_no_brand_nudge_cron

    try:
        return run_no_brand_nudge_cron(db, dry_run=dry_run, include_backlog=backlog)
    except Exception as exc:
        logger.exception("cron no-brand-nudge failed")
        raise HTTPException(status_code=500, detail=str(exc)[:500]) from exc


@router.post("/founder-intro")
def cron_founder_intro(
    request: Request,
    db: Session = Depends(get_db),
    dry_run: bool = Query(False),
):
    """
    Mail del fundador una hora después del registro, con la marca de esa cuenta.
    Requiere FOUNDER_INTRO_CRON_ENABLED=1. Programar cada 15 minutos.
    """
    _verify_cron_secret(request)
    from app.auth.founder_intro import run_founder_intro_cron

    try:
        return run_founder_intro_cron(db, dry_run=dry_run)
    except Exception as exc:
        logger.exception("cron founder-intro failed")
        raise HTTPException(status_code=500, detail=str(exc)[:500]) from exc


@router.post("/trial-winback")
def cron_trial_winback(
    request: Request,
    db: Session = Depends(get_db),
    dry_run: bool = Query(False),
):
    """
    Mails al vencer la prueba: día antes, 2 días después y 14 días después.
    Requiere TRIAL_WINBACK_CRON_ENABLED=1. Programar todos los días ~11:00 UY (14:00 UTC).
    """
    _verify_cron_secret(request)
    from app.auth.trial_winback import run_trial_winback_cron

    try:
        return run_trial_winback_cron(db, dry_run=dry_run)
    except Exception as exc:
        logger.exception("cron trial-winback failed")
        raise HTTPException(status_code=500, detail=str(exc)[:500]) from exc


@router.get("/daily-analyses/status")
def cron_daily_analyses_status(request: Request, db: Session = Depends(get_db)):
    """
    Solo lectura: ver si el auto-scan está habilitado, cuántos usuarios cuentan como admin,
    cola global y últimos scans creados por el cron (source=daily_cron). Mismo header X-Cron-Secret.

    Útil cuando Render marca el job “succeeded” pero no ves el cuerpo JSON del POST.
    """
    _verify_cron_secret(request)
    now = datetime.now(timezone.utc)
    since = now - timedelta(hours=48)

    users = db.query(User).all()
    admin_users = [u for u in users if effective_plan(u) == PLAN_ADMIN]
    weekly_eligible = [u for u in users if user_eligible_for_weekly_auto_scan(u)]
    preview = preview_weekly_auto_scan_stats(db, shard=0, shards=1)
    preview_shards = preview_weekly_auto_scan_stats(db, shard=0, shards=3)

    queued = (
        db.query(Scan)
        .filter(Scan.execution_status == "queued", Scan.finished_at.is_(None))
        .count()
    )
    active = (
        db.query(Scan)
        .filter(
            Scan.execution_status.in_(("running", "finalizing")),
            Scan.finished_at.is_(None),
        )
        .count()
    )

    recent = (
        db.query(Scan, Brand)
        .join(Brand, Scan.brand_id == Brand.id)
        .filter(Scan.source == DAILY_CRON_SOURCE, Scan.started_at.isnot(None), Scan.started_at >= since)
        .order_by(Scan.started_at.desc())
        .limit(20)
        .all()
    )
    recent_out = []
    for scan, brand in recent:
        recent_out.append(
            {
                "scan_id": scan.id,
                "brand_id": scan.brand_id,
                "brand_url": ((brand.url or "")[:120] or None),
                "execution_status": scan.execution_status,
                "started_at": scan.started_at.isoformat() if scan.started_at else None,
                "finished_at": scan.finished_at.isoformat() if scan.finished_at else None,
                "queue_ready_at": scan.queue_ready_at.isoformat() if scan.queue_ready_at else None,
                "visibility_pct": round(float(scan.visibility_pct), 1) if scan.visibility_pct is not None else None,
            }
        )

    return {
        "ok": True,
        "daily_auto_scan_enabled": daily_auto_scan_enabled(),
        "cron_secret_configured": bool((os.getenv("CRON_SECRET") or "").strip()),
        "admin_users_count": len(admin_users),
        "weekly_auto_scan_eligible_users_count": len(weekly_eligible),
        "weekly_auto_scan_preview": preview,
        "weekly_auto_scan_preview_shards_3": preview_shards,
        "queued_scans_global": queued,
        "running_or_finalizing_global": active,
        "daily_cron_scans_started_last_48h": recent_out,
        "hints": [
            "Render “Cron succeeded” solo indica que curl terminó; mirá el JSON del POST o usá este GET.",
            "Si daily_auto_scan_enabled es false, el POST devuelve skipped:true y no crea scans.",
            "Usuarios elegibles: acceso activo (Inicial/Profesional/Admin/Prueba vigente); excluye Equipo interno y Prueba vencida. Ver weekly_auto_scan_preview.",
            "Los análisis corren de a uno; si hay muchos en cola, en el dashboard pueden tardar horas en verse todos completos.",
            "Crons de Render: POST a BACKEND_URL (o RENDER_EXTERNAL_URL / *.onrender.com), no app.crecerank.com si el CDN cachea la SPA. Ej.: curl -sS -X POST -H \"X-Cron-Secret: …\" \"https://crecerank.onrender.com/internal/cron/daily-analyses?shard=1&shards=3\"",
            "Tres crons semanales: …/daily-analyses?shard=0&shards=3, …?shard=1&shards=3 y …?shard=2&shards=3 (o WEEKLY_CRON_SHARD en cada job).",
            "Plan Free: cron lun+mar cada 30 min a POST /internal/cron/scan-queue/wake (ver render.yaml crecerank-scan-queue-wake).",
        ],
    }


def _scan_queue_counts(db: Session) -> dict:
    queued = (
        db.query(Scan)
        .filter(Scan.execution_status == "queued", Scan.finished_at.is_(None))
        .count()
    )
    active = (
        db.query(Scan)
        .filter(
            Scan.execution_status.in_(("running", "finalizing")),
            Scan.finished_at.is_(None),
        )
        .count()
    )
    return {"queued_scans_global": queued, "running_or_finalizing_global": active}


@router.post("/scan-queue/wake")
@router.get("/scan-queue/wake")
def cron_scan_queue_wake(request: Request, db: Session = Depends(get_db)):
    """
    Keep-alive para plan Free de Render: despierta el web service y avanza la cola global.

    Programar sábado, domingo y lunes UTC cada 30 min (cron Render `*/30 * * * 6,0,1`), que cubre las colas que arrancan viernes, sábado y domingo de noche (01:00 UY). Mismo header X-Cron-Secret que daily-analyses.
    Usar BACKEND_URL o *.onrender.com (no un CDN que cachee la SPA).
    """
    _verify_cron_secret(request)
    from app.dashboard.scan_queue import maybe_auto_reconcile_stalled_queue, try_start_next_queued_scan

    reconciled = False
    try:
        reconciled = maybe_auto_reconcile_stalled_queue()
    except Exception:
        logger.exception("cron scan-queue/wake: reconcile")
    try:
        try_start_next_queued_scan()
    except Exception:
        logger.exception("cron scan-queue/wake: try_start")

    counts = _scan_queue_counts(db)
    if counts["queued_scans_global"] or counts["running_or_finalizing_global"]:
        logger.info(
            "cron scan-queue/wake: reconciled=%s queued=%s active=%s",
            reconciled,
            counts["queued_scans_global"],
            counts["running_or_finalizing_global"],
        )
    return {
        "ok": True,
        "reconciled": reconciled,
        **counts,
        "note": "Servicio despierto; cola reintentada. En plan Free: cron lun+mar cada 30 min mientras drena la cola.",
    }
