"""
Velocidad de sitios para el experimento 8.

No llama a ningún modelo. PageSpeed y CrUX quedan vacíos, con motivo, si no hay
clave o si Google no tiene el origen. El timeout de TTFB se guarda como dato.
"""
from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional
from zoneinfo import ZoneInfo

from sqlalchemy.orm.attributes import flag_modified

from app.dashboard.admin_exp789_census import _frozen_map, _models, _now, _session
from app.dashboard.admin_exp789_measure import USER_AGENTS, origin_of

logger = logging.getLogger(__name__)

TIMEOUT_MS = 8000
TTFB_REPEATS = 5
HTML_CAP = 1_500_000
STALE_SECONDS = 900
ZONAS = {"UY": "America/Montevideo", "ES": "Europe/Madrid"}


def franja_de(moment: datetime, pais: str) -> str:
    zone = ZoneInfo(ZONAS.get((pais or "").upper(), "America/Montevideo"))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    hour = moment.astimezone(zone).hour
    if 6 <= hour < 12:
        return "manana"
    if 12 <= hour < 19:
        return "tarde"
    return "noche"


def fecha_de(moment: datetime, pais: str) -> str:
    zone = ZoneInfo(ZONAS.get((pais or "").upper(), "America/Montevideo"))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(zone).date().isoformat()


def parse_psi(payload: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    empty = {"psi_score": None, "psi_lcp_ms": None, "psi_tbt_ms": None, "psi_cls": None, "psi_motivo": "sin_respuesta"}
    if not isinstance(payload, dict):
        return empty
    lighthouse = payload.get("lighthouseResult") if isinstance(payload.get("lighthouseResult"), dict) else {}
    categories = lighthouse.get("categories") if isinstance(lighthouse.get("categories"), dict) else {}
    performance = categories.get("performance") if isinstance(categories.get("performance"), dict) else {}
    audits = lighthouse.get("audits") if isinstance(lighthouse.get("audits"), dict) else {}

    def audit_value(name: str):
        audit = audits.get(name)
        if not isinstance(audit, dict) or "numericValue" not in audit:
            return None
        value = audit.get("numericValue")
        return value if isinstance(value, (int, float)) else None

    score = performance.get("score")
    if not isinstance(score, (int, float)):
        score = None
    motivo = None if score is not None or any(audit_value(name) is not None for name in (
        "largest-contentful-paint",
        "total-blocking-time",
        "cumulative-layout-shift",
    )) else "sin_auditorias"
    return {
        "psi_score": score,
        "psi_lcp_ms": audit_value("largest-contentful-paint"),
        "psi_tbt_ms": audit_value("total-blocking-time"),
        "psi_cls": audit_value("cumulative-layout-shift"),
        "psi_motivo": motivo,
    }


def parse_crux(payload: Optional[Dict[str, Any]], status: Optional[int]) -> Dict[str, Any]:
    empty = {
        "crux_disponible": False,
        "crux_lcp_p75": None,
        "crux_inp_p75": None,
        "crux_cls_p75": None,
        "crux_motivo": "sin_cobertura" if status == 404 else "sin_respuesta",
    }
    if status == 404 or not isinstance(payload, dict):
        return empty
    record = payload.get("record") if isinstance(payload.get("record"), dict) else None
    metrics = record.get("metrics") if isinstance(record, dict) and isinstance(record.get("metrics"), dict) else None
    if not metrics:
        empty["crux_motivo"] = "sin_metricas"
        return empty

    def p75(name: str):
        metric = metrics.get(name)
        if not isinstance(metric, dict):
            return None
        percentiles = metric.get("percentiles")
        if not isinstance(percentiles, dict) or "p75" not in percentiles:
            return None
        value = percentiles.get("p75")
        return value if isinstance(value, (int, float)) else None

    return {
        "crux_disponible": True,
        "crux_lcp_p75": p75("largest_contentful_paint"),
        "crux_inp_p75": p75("interaction_to_next_paint"),
        "crux_cls_p75": p75("cumulative_layout_shift"),
        "crux_motivo": None,
    }


def blank_speed(motivo: str) -> Dict[str, Any]:
    return {
        "psi_score": None,
        "psi_lcp_ms": None,
        "psi_tbt_ms": None,
        "psi_cls": None,
        "psi_motivo": motivo,
        "crux_disponible": False,
        "crux_lcp_p75": None,
        "crux_inp_p75": None,
        "crux_cls_p75": None,
        "crux_motivo": motivo,
        "html_bytes": None,
        "html_truncado": None,
        "samples": [],
    }


def measure_origin(origen: str, *, fetch_ttfb: Callable[..., Dict[str, Any]], fetch_psi: Callable[..., Dict[str, Any]], fetch_crux: Callable[..., Dict[str, Any]]) -> Dict[str, Any]:
    samples: List[Dict[str, Any]] = []
    html_bytes = None
    html_truncado = None
    for user_agent in ("chrome", "gptbot"):
        for intento in range(1, TTFB_REPEATS + 1):
            sample = fetch_ttfb(origen + "/", USER_AGENTS[user_agent], TIMEOUT_MS / 1000)
            timed_out = bool(sample.get("timeout_alcanzado"))
            samples.append(
                {
                    "intento": intento,
                    "user_agent": user_agent,
                    "ttfb_ms": None if timed_out else sample.get("ttfb_ms"),
                    "timeout_alcanzado": timed_out,
                    "status": sample.get("status"),
                }
            )
            if html_bytes is None and not timed_out and sample.get("html_bytes") is not None:
                html_bytes = sample.get("html_bytes")
                html_truncado = bool(sample.get("html_truncado"))
    psi = fetch_psi(origen + "/")
    crux = fetch_crux(origen)
    result = dict(psi)
    result.update(crux)
    result["html_bytes"] = html_bytes
    result["html_truncado"] = html_truncado
    result["samples"] = samples
    return result


def _api_key() -> str:
    return (os.getenv("GOOGLE_PSI_API_KEY") or os.getenv("GOOGLE_PLACES_API_KEY") or "").strip()


def latest_velocidad(celda_id: str) -> Optional[Dict[str, Any]]:
    from app.dashboard.models import Exp789VelocidadJob

    db = _session()
    try:
        job = (
            db.query(Exp789VelocidadJob)
            .filter(Exp789VelocidadJob.celda_id == celda_id)
            .order_by(Exp789VelocidadJob.created_at.desc())
            .first()
        )
        if job is None:
            return None
        return _public_job(job)
    finally:
        db.close()


def start_velocidad(celda_id: str, *, inline: bool = False, fetch_ttfb=None, fetch_psi=None, fetch_crux=None) -> Dict[str, Any]:
    from app.dashboard.models import Exp789Velocidad, Exp789VelocidadJob

    moment = _now()
    db = _session()
    try:
        frozen = _frozen_map(db, "censo").get(celda_id)
        if frozen is None:
            raise ValueError("Esta celda tiene que tener el censo congelado antes de medir la velocidad.")
        models = _models()
        cell = db.get(models["celda"], celda_id)
        if cell is None:
            raise ValueError("Celda desconocida")
        pais = cell.pais
        franja = franja_de(moment, pais)
        fecha = fecha_de(moment, pais)
        existing = (
            db.query(Exp789VelocidadJob)
            .filter(Exp789VelocidadJob.celda_id == celda_id, Exp789VelocidadJob.status.in_(("queued", "running")))
            .order_by(Exp789VelocidadJob.created_at.desc())
            .first()
        )
        if existing and not _stale(existing):
            db.commit()
            return _public_job(existing)
        if existing and _stale(existing):
            existing.status = "interrupted"
            existing.error = "La medición de velocidad se cortó. Podés lanzar otra."
            existing.finished_at = _now()
        already = (
            db.query(Exp789Velocidad)
            .filter(Exp789Velocidad.celda_id == celda_id, Exp789Velocidad.franja == franja, Exp789Velocidad.fecha == fecha)
            .count()
        )
        if already:
            raise ValueError(
                f"La franja {franja} de hoy ya está medida. La siguiente se mide en otro momento del día y no pisa esta."
            )
        con_web = (
            db.query(models["empresa"])
            .filter(models["empresa"].celda_id == celda_id, models["empresa"].tiene_web.is_(True))
            .count()
        )
        if con_web == 0:
            raise ValueError("Esta celda no tiene empresas con web.")
        job = Exp789VelocidadJob(
            job_id=str(uuid.uuid4()),
            celda_id=celda_id,
            status="queued",
            franja=franja,
            progress={
                "total": con_web,
                "done": 0,
                "failed": 0,
                "franja": franja,
                "fecha": fecha,
                "usa_ia": False,
                "psi_configurado": bool(_api_key()),
            },
        )
        db.add(job)
        db.commit()
        job_id = job.job_id
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    kwargs = {"fetch_ttfb": fetch_ttfb, "fetch_psi": fetch_psi, "fetch_crux": fetch_crux}
    if inline:
        _execute(job_id, **kwargs)
    else:
        threading.Thread(target=_execute, args=(job_id,), kwargs=kwargs, name=f"exp789-vel-{job_id[:8]}", daemon=True).start()
    return latest_velocidad(celda_id) or {"job_id": job_id, "status": "queued", "celda_id": celda_id}


def _execute(job_id: str, fetch_ttfb=None, fetch_psi=None, fetch_crux=None) -> None:
    from app.dashboard.models import Exp789Ttfb, Exp789Velocidad, Exp789VelocidadJob

    ttfb = fetch_ttfb or _fetch_ttfb
    psi = fetch_psi or _fetch_psi
    crux = fetch_crux or _fetch_crux
    db = _session()
    try:
        job = db.get(Exp789VelocidadJob, job_id)
        if job is None:
            return
        models = _models()
        empresas = (
            db.query(models["empresa"])
            .filter(models["empresa"].celda_id == job.celda_id, models["empresa"].tiene_web.is_(True))
            .order_by(models["empresa"].id.asc())
            .all()
        )
        progress = dict(job.progress or {})
        job.status = "running"
        job.heartbeat_at = _now()
        job.progress = progress
        flag_modified(job, "progress")
        db.commit()
        done = 0
        failed = 0
        for empresa in empresas:
            measured_at = _now()
            origen = origin_of(empresa.website or "")
            try:
                if not origen:
                    summary = blank_speed("web_invalida")
                else:
                    summary = measure_origin(origen, fetch_ttfb=ttfb, fetch_psi=psi, fetch_crux=crux)
            except Exception as exc:
                logger.exception("exp789 velocidad %s %s", job_id, empresa.id)
                summary = blank_speed("error_de_medicion")
                summary["psi_motivo"] = str(exc)[:300]
                failed += 1
            db.add(
                Exp789Velocidad(
                    id=str(uuid.uuid4()),
                    job_id=job_id,
                    company_id=empresa.id,
                    celda_id=job.celda_id,
                    franja=job.franja,
                    fecha=progress.get("fecha") or fecha_de(measured_at, "UY"),
                    measured_at=measured_at,
                    psi_score=summary.get("psi_score"),
                    psi_lcp_ms=summary.get("psi_lcp_ms"),
                    psi_tbt_ms=summary.get("psi_tbt_ms"),
                    psi_cls=summary.get("psi_cls"),
                    psi_motivo=summary.get("psi_motivo"),
                    crux_disponible=bool(summary.get("crux_disponible")),
                    crux_lcp_p75=summary.get("crux_lcp_p75"),
                    crux_inp_p75=summary.get("crux_inp_p75"),
                    crux_cls_p75=summary.get("crux_cls_p75"),
                    crux_motivo=summary.get("crux_motivo"),
                    html_bytes=summary.get("html_bytes"),
                    html_truncado=summary.get("html_truncado"),
                    timeout_ms=TIMEOUT_MS,
                )
            )
            for sample in summary.get("samples") or []:
                db.add(
                    Exp789Ttfb(
                        id=str(uuid.uuid4()),
                        job_id=job_id,
                        company_id=empresa.id,
                        celda_id=job.celda_id,
                        franja=job.franja,
                        intento=sample["intento"],
                        user_agent=sample["user_agent"],
                        ttfb_ms=sample.get("ttfb_ms"),
                        timeout_alcanzado=bool(sample.get("timeout_alcanzado")),
                        status=sample.get("status"),
                        measured_at=measured_at,
                    )
                )
            done += 1
            progress["done"] = done
            progress["failed"] = failed
            job.progress = dict(progress)
            job.heartbeat_at = _now()
            flag_modified(job, "progress")
            db.commit()
        job.status = "completed"
        job.finished_at = _now()
        job.error = None
        db.commit()
    except Exception as exc:
        logger.exception("exp789 velocidad %s failed", job_id)
        db.rollback()
        job = db.get(Exp789VelocidadJob, job_id)
        if job is not None:
            job.status = "failed"
            job.error = str(exc)[:2000]
            job.finished_at = _now()
            db.commit()
    finally:
        db.close()


def _fetch_ttfb(url: str, user_agent: str, timeout: float) -> Dict[str, Any]:
    import urllib.error
    import urllib.request

    request = urllib.request.Request(url, headers={"User-Agent": user_agent, "Accept": "text/html"})
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            ttfb_ms = int((time.perf_counter() - started) * 1000)
            body = response.read(HTML_CAP + 1)
            truncated = len(body) > HTML_CAP
            return {
                "ttfb_ms": ttfb_ms,
                "timeout_alcanzado": False,
                "status": getattr(response, "status", None) or response.getcode(),
                "html_bytes": HTML_CAP if truncated else len(body),
                "html_truncado": truncated,
            }
    except urllib.error.HTTPError as exc:
        ttfb_ms = int((time.perf_counter() - started) * 1000)
        return {"ttfb_ms": ttfb_ms, "timeout_alcanzado": False, "status": exc.code, "html_bytes": None, "html_truncado": None}
    except TimeoutError:
        return {"ttfb_ms": None, "timeout_alcanzado": True, "status": None, "html_bytes": None, "html_truncado": None}
    except Exception as exc:
        timed_out = "timed out" in str(exc).lower()
        return {
            "ttfb_ms": None if timed_out else int((time.perf_counter() - started) * 1000),
            "timeout_alcanzado": timed_out,
            "status": None,
            "html_bytes": None,
            "html_truncado": None,
        }


def _fetch_psi(url: str) -> Dict[str, Any]:
    key = _api_key()
    if not key:
        parsed = parse_psi(None)
        parsed["psi_motivo"] = "sin_api_key"
        return parsed
    import json
    import urllib.parse
    import urllib.request

    query = urllib.parse.urlencode({"url": url, "strategy": "mobile", "category": "performance", "key": key})
    try:
        with urllib.request.urlopen(f"https://www.googleapis.com/pagespeedonline/v5/runPagespeed?{query}", timeout=60) as response:
            payload = json.loads(response.read().decode("utf-8", errors="replace"))
        return parse_psi(payload)
    except Exception as exc:
        parsed = parse_psi(None)
        parsed["psi_motivo"] = str(exc)[:300]
        return parsed


def _fetch_crux(origen: str) -> Dict[str, Any]:
    key = _api_key()
    if not key:
        parsed = parse_crux(None, None)
        parsed["crux_motivo"] = "sin_api_key"
        return parsed
    import json
    import urllib.error
    import urllib.request

    body = json.dumps({"origin": origen, "formFactor": "PHONE"}).encode()
    request = urllib.request.Request(
        f"https://chromeuxreport.googleapis.com/v1/records:queryRecord?key={key}",
        data=body,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8", errors="replace"))
        return parse_crux(payload, getattr(response, "status", 200))
    except urllib.error.HTTPError as exc:
        return parse_crux(None, exc.code)
    except Exception as exc:
        parsed = parse_crux(None, None)
        parsed["crux_motivo"] = str(exc)[:300]
        return parsed


def _stale(job) -> bool:
    beat = job.heartbeat_at or job.created_at
    if beat is None:
        return False
    if beat.tzinfo is None:
        beat = beat.replace(tzinfo=timezone.utc)
    return (_now() - beat).total_seconds() > STALE_SECONDS


def _public_job(job) -> Dict[str, Any]:
    return {
        "job_id": job.job_id,
        "celda_id": job.celda_id,
        "status": job.status,
        "franja": job.franja,
        "progress": job.progress or {},
        "usa_ia": False,
        "error": job.error,
    }


def _cell(value: Any) -> Any:
    return "" if value is None else value


def export_velocidad_zip(celda_id: str) -> bytes:
    import csv
    import io
    import zipfile

    from app.dashboard.models import Exp789Ttfb, Exp789Velocidad

    db = _session()
    try:
        velocidades = (
            db.query(Exp789Velocidad)
            .filter(Exp789Velocidad.celda_id == celda_id)
            .order_by(Exp789Velocidad.fecha.asc(), Exp789Velocidad.franja.asc(), Exp789Velocidad.company_id.asc())
            .all()
        )
        ttfbs = (
            db.query(Exp789Ttfb)
            .filter(Exp789Ttfb.celda_id == celda_id)
            .order_by(Exp789Ttfb.company_id.asc(), Exp789Ttfb.franja.asc(), Exp789Ttfb.user_agent.asc(), Exp789Ttfb.intento.asc())
            .all()
        )
        speed_columns = (
            "company_id", "celda_id", "franja", "fecha", "measured_at", "psi_score", "psi_lcp_ms", "psi_tbt_ms",
            "psi_cls", "psi_motivo", "crux_disponible", "crux_lcp_p75", "crux_inp_p75", "crux_cls_p75",
            "crux_motivo", "html_bytes", "html_truncado", "timeout_ms",
        )
        ttfb_columns = (
            "company_id", "celda_id", "franja", "intento", "user_agent", "ttfb_ms", "timeout_alcanzado", "status", "measured_at",
        )

        def render(columns, rows):
            buffer = io.StringIO()
            writer = csv.DictWriter(buffer, fieldnames=list(columns), lineterminator="\n")
            writer.writeheader()
            for row in rows:
                writer.writerow({key: _cell(row.get(key)) for key in columns})
            return buffer.getvalue()

        speed_rows = [
            {
                "company_id": row.company_id,
                "celda_id": row.celda_id,
                "franja": row.franja,
                "fecha": row.fecha,
                "measured_at": row.measured_at.isoformat() if row.measured_at else "",
                "psi_score": row.psi_score,
                "psi_lcp_ms": row.psi_lcp_ms,
                "psi_tbt_ms": row.psi_tbt_ms,
                "psi_cls": row.psi_cls,
                "psi_motivo": row.psi_motivo or "",
                "crux_disponible": "true" if row.crux_disponible else "false",
                "crux_lcp_p75": row.crux_lcp_p75,
                "crux_inp_p75": row.crux_inp_p75,
                "crux_cls_p75": row.crux_cls_p75,
                "crux_motivo": row.crux_motivo or "",
                "html_bytes": row.html_bytes,
                "html_truncado": "" if row.html_truncado is None else ("true" if row.html_truncado else "false"),
                "timeout_ms": row.timeout_ms,
            }
            for row in velocidades
        ]
        ttfb_rows = [
            {
                "company_id": row.company_id,
                "celda_id": row.celda_id,
                "franja": row.franja,
                "intento": row.intento,
                "user_agent": row.user_agent,
                "ttfb_ms": row.ttfb_ms,
                "timeout_alcanzado": "true" if row.timeout_alcanzado else "false",
                "status": row.status,
                "measured_at": row.measured_at.isoformat() if row.measured_at else "",
            }
            for row in ttfbs
        ]
        blob = io.BytesIO()
        with zipfile.ZipFile(blob, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("velocidad.csv", render(speed_columns, speed_rows))
            archive.writestr("ttfb_mediciones.csv", render(ttfb_columns, ttfb_rows))
        return blob.getvalue()
    finally:
        db.close()
