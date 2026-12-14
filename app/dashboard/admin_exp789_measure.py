"""
Medición de sitios para los experimentos 7, 8 y 9.

No llama a ChatGPT, Gemini, AI Overview ni a ningún otro modelo.
Cada fetch sale del servidor, con una sola IP de salida, y un fallo queda
como fallo. La ronda 1 no se reescribe.
"""
from __future__ import annotations

import hashlib
import logging
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence
from urllib.parse import urlparse

from sqlalchemy.orm.attributes import flag_modified

from app.dashboard.admin_exp789_census import _frozen_map, _models, _now, _session

logger = logging.getLogger(__name__)

IP_BUCKET = "unica-salida"
TIMEOUT_S = 12
MAX_SITEMAP_CHILDREN = 15
MIN_CONTENT_BYTES = 512
STALE_SECONDS = 900
USER_AGENTS = {
    "chrome": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "gptbot": (
        "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; "
        "GPTBot/1.3; +https://openai.com/gptbot"
    ),
    "script": "python-requests/2.32.0",
}
_CHALLENGE = ("just a moment", "cf-browser-verification", "__cf_chl", "attention required")
_LOC = re.compile(r"<loc>\s*([^<]+)\s*</loc>", re.I)


def origin_of(website: str) -> str:
    raw = (website or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = "https://" + raw
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    return f"{parsed.scheme}://{parsed.netloc}".rstrip("/")


def classify_body(status: Optional[int], body: bytes, timeout: bool, error: Optional[str]) -> str:
    if timeout or error or status is None:
        return "failed"
    if status in (401, 403):
        return "hard_block"
    if status in (202, 429, 503):
        return "challenge"
    text = body[:8000].decode("utf-8", errors="ignore").lower()
    if any(marker in text for marker in _CHALLENGE):
        return "challenge"
    if status == 200 and len(body) >= MIN_CONTENT_BYTES:
        return "ok"
    if status == 200:
        return "challenge"
    return "failed"


def cohort_of(tiene_web: bool, origen: str, home: Sequence[str], robots_gptbot: str) -> Dict[str, Optional[str]]:
    if not tiene_web:
        return {"cohorte": "D", "cohorte_motivo": "sin_web"}
    if not origen:
        return {"cohorte": None, "cohorte_motivo": "web_invalida"}
    if robots_gptbot == "disallow":
        return {"cohorte": "C", "cohorte_motivo": "robots_disallow_gptbot"}
    labels = list(home)
    if labels and all(label == "ok" for label in labels):
        return {"cohorte": "A", "cohorte_motivo": "200_contenido_en_los_tres_ua"}
    if labels and all(label == "hard_block" for label in labels):
        return {"cohorte": "C", "cohorte_motivo": "401_o_403_en_los_tres_ua"}
    if any(label in ("challenge", "failed", "hard_block") for label in labels):
        return {"cohorte": "B", "cohorte_motivo": "no_determinable:" + ",".join(labels)}
    return {"cohorte": None, "cohorte_motivo": "sin_intentos"}


def robots_gptbot(text: str) -> str:
    agent = "*"
    groups: Dict[str, List[str]] = {}
    for line in (text or "").splitlines():
        raw = line.split("#", 1)[0].strip()
        if not raw or ":" not in raw:
            continue
        key, value = raw.split(":", 1)
        key = key.strip().lower()
        value = value.strip()
        if key == "user-agent":
            agent = value.lower()
            groups.setdefault(agent, [])
        elif key == "disallow":
            groups.setdefault(agent, []).append(value)
    for name in ("gptbot", "*"):
        rules = groups.get(name)
        if rules is None:
            continue
        if "/" in rules:
            return "disallow"
        return "allow"
    return "no_mencionado"


def sitemap_locs(xml_text: str) -> Dict[str, Any]:
    locs = [item.strip() for item in _LOC.findall(xml_text or "") if item.strip()]
    is_index = "<sitemapindex" in (xml_text or "").lower()
    return {"locs": locs, "is_index": is_index}


def _frozen_census(db, celda_id: str):
    frozen = _frozen_map(db, "censo").get(celda_id)
    if frozen is None:
        raise ValueError("Esta celda tiene que tener el censo congelado antes de medir.")
    return frozen


def latest_medicion(celda_id: str) -> Optional[Dict[str, Any]]:
    from app.dashboard.models import Exp789MedicionJob, Exp789SitioMedicion

    db = _session()
    try:
        job = (
            db.query(Exp789MedicionJob)
            .filter(Exp789MedicionJob.celda_id == celda_id)
            .order_by(Exp789MedicionJob.created_at.desc())
            .first()
        )
        if job is None:
            return None
        if job.status in ("queued", "running") and _stale(job):
            job.status = "interrupted"
            job.error = "La medición se cortó. Podés lanzar otra. Lo ya medido de esta ronda se conserva."
            job.finished_at = _now()
            db.commit()
        rows = db.query(Exp789SitioMedicion).filter(Exp789SitioMedicion.job_id == job.job_id).all()
        counts: Dict[str, int] = {}
        for row in rows:
            key = row.cohorte or "sin_cohorte"
            counts[key] = counts.get(key, 0) + 1
        return _public_job(job, counts)
    finally:
        db.close()


def start_medicion(celda_id: str, *, fetch: Optional[Callable[..., Dict[str, Any]]] = None, inline: bool = False) -> Dict[str, Any]:
    from app.dashboard.models import Exp789MedicionJob

    db = _session()
    try:
        frozen = _frozen_census(db, celda_id)
        models = _models()
        empresas = db.query(models["empresa"]).filter(models["empresa"].celda_id == celda_id).count()
        if empresas == 0:
            raise ValueError("Esta celda no tiene empresas en el censo.")
        existing = (
            db.query(Exp789MedicionJob)
            .filter(Exp789MedicionJob.celda_id == celda_id, Exp789MedicionJob.status.in_(("queued", "running")))
            .order_by(Exp789MedicionJob.created_at.desc())
            .first()
        )
        if existing and not _stale(existing):
            job_id = existing.job_id
            db.commit()
            return _public_job(existing, {})
        if existing and _stale(existing):
            existing.status = "interrupted"
            existing.error = "La medición se cortó. Podés lanzar otra."
            existing.finished_at = _now()
        done_rounds = (
            db.query(Exp789MedicionJob.measurement_round)
            .filter(Exp789MedicionJob.celda_id == celda_id, Exp789MedicionJob.status == "completed")
            .all()
        )
        used = {row[0] for row in done_rounds}
        if 1 not in used:
            measurement_round = 1
        elif 2 not in used:
            first = (
                db.query(Exp789MedicionJob)
                .filter(
                    Exp789MedicionJob.celda_id == celda_id,
                    Exp789MedicionJob.measurement_round == 1,
                    Exp789MedicionJob.status == "completed",
                )
                .order_by(Exp789MedicionJob.finished_at.desc())
                .first()
            )
            finished = first.finished_at if first else None
            if finished is not None and finished.tzinfo is None:
                finished = finished.replace(tzinfo=timezone.utc)
            if finished is None or (_now() - finished).total_seconds() < 24 * 3600:
                raise ValueError("La ronda 2 se mide al menos 24 horas después de la ronda 1.")
            measurement_round = 2
        else:
            raise ValueError("Esta celda ya tiene las dos rondas. No se reescribe la ronda 1.")
        con_web = (
            db.query(models["empresa"])
            .filter(models["empresa"].celda_id == celda_id, models["empresa"].tiene_web.is_(True))
            .count()
        )
        job = Exp789MedicionJob(
            job_id=str(uuid.uuid4()),
            celda_id=celda_id,
            status="queued",
            measurement_round=measurement_round,
            censo_sha256=frozen.sha256,
            progress={
                "total": empresas,
                "done": 0,
                "con_web": con_web,
                "sin_web": empresas - con_web,
                "failed": 0,
                "usa_ia": False,
                "costo_api_usd": 0,
                "ip_bucket": IP_BUCKET,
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
    if inline:
        _execute(job_id, fetch=fetch)
    else:
        threading.Thread(
            target=_execute,
            args=(job_id,),
            kwargs={"fetch": fetch},
            name=f"exp789-medir-{job_id[:8]}",
            daemon=True,
        ).start()
    return latest_medicion(celda_id) or {"job_id": job_id, "status": "queued", "celda_id": celda_id}


def _execute(job_id: str, fetch: Optional[Callable[..., Dict[str, Any]]] = None) -> None:
    from app.dashboard.models import Exp789Acceso, Exp789MedicionJob, Exp789SitioMedicion

    getter = fetch or _fetch
    db = _session()
    try:
        job = db.get(Exp789MedicionJob, job_id)
        if job is None:
            return
        models = _models()
        empresas = (
            db.query(models["empresa"])
            .filter(models["empresa"].celda_id == job.celda_id)
            .order_by(models["empresa"].id.asc())
            .all()
        )
        progress = dict(job.progress or {})
        already = {
            row[0]
            for row in db.query(Exp789SitioMedicion.company_id)
            .filter(
                Exp789SitioMedicion.celda_id == job.celda_id,
                Exp789SitioMedicion.measurement_round == job.measurement_round,
            )
            .all()
        }
        pending = [empresa for empresa in empresas if empresa.id not in already]
        done = len(empresas) - len(pending)
        failed = 0
        progress["done"] = done
        progress["failed"] = failed
        job.status = "running"
        job.heartbeat_at = _now()
        job.progress = progress
        flag_modified(job, "progress")
        db.commit()
        for empresa in pending:
            progress["company_id"] = empresa.id
            job.progress = dict(progress)
            job.heartbeat_at = _now()
            flag_modified(job, "progress")
            db.commit()
            try:
                summary, attempts = measure_company(
                    website=empresa.website or "",
                    tiene_web=bool(empresa.tiene_web),
                    fetch=getter,
                )
            except Exception as exc:
                logger.exception("exp789 medir %s %s", job_id, empresa.id)
                summary = {
                    "tiene_web": bool(empresa.tiene_web),
                    "origen": origin_of(empresa.website or ""),
                    "cohorte": None,
                    "cohorte_motivo": "error_de_medicion",
                    "sitemap_urls": None,
                    "sitemap_truncado": None,
                }
                attempts = []
                failed += 1
                summary["error"] = str(exc)[:500]
            if not empresa.tiene_web:
                pass
            elif summary.get("cohorte") is None:
                failed += 1
            measured_at = _now()
            db.add(
                Exp789SitioMedicion(
                    id=str(uuid.uuid4()),
                    job_id=job_id,
                    company_id=empresa.id,
                    celda_id=job.celda_id,
                    measurement_round=job.measurement_round,
                    tiene_web=bool(summary["tiene_web"]),
                    origen=summary.get("origen") or "",
                    cohorte=summary.get("cohorte"),
                    cohorte_motivo=summary.get("cohorte_motivo") or "",
                    sitemap_urls=summary.get("sitemap_urls"),
                    sitemap_truncado=summary.get("sitemap_truncado"),
                    measured_at=measured_at,
                )
            )
            for attempt in attempts:
                db.add(
                    Exp789Acceso(
                        id=str(uuid.uuid4()),
                        job_id=job_id,
                        company_id=empresa.id,
                        celda_id=job.celda_id,
                        measurement_round=job.measurement_round,
                        url=attempt["url"],
                        user_agent=attempt["user_agent"],
                        ip_bucket=IP_BUCKET,
                        intento=attempt["intento"],
                        checked_at=measured_at,
                        status=attempt.get("status"),
                        body_bytes=attempt.get("body_bytes"),
                        response_ms=attempt.get("response_ms"),
                        server=attempt.get("server"),
                        cf_ray=attempt.get("cf_ray"),
                        x_robots_tag=attempt.get("x_robots_tag"),
                        vary=attempt.get("vary"),
                        body_hash=attempt.get("body_hash"),
                        clasificacion=attempt["clasificacion"],
                        timeout_alcanzado=bool(attempt.get("timeout_alcanzado")),
                        error=attempt.get("error"),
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
        logger.exception("exp789 medir %s failed", job_id)
        db.rollback()
        job = db.get(Exp789MedicionJob, job_id)
        if job is not None:
            job.status = "failed"
            job.error = str(exc)[:2000]
            job.finished_at = _now()
            db.commit()
    finally:
        db.close()


def measure_company(*, website: str, tiene_web: bool, fetch: Callable[..., Dict[str, Any]]) -> Dict[str, Any]:
    origen = origin_of(website)
    if not tiene_web:
        return {
            "tiene_web": False,
            "origen": "",
            "cohorte": "D",
            "cohorte_motivo": "sin_web",
            "sitemap_urls": None,
            "sitemap_truncado": None,
            "attempts": [],
        }, []
    if not origen:
        return {
            "tiene_web": True,
            "origen": "",
            "cohorte": None,
            "cohorte_motivo": "web_invalida",
            "sitemap_urls": None,
            "sitemap_truncado": None,
        }, []
    attempts: List[Dict[str, Any]] = []
    home_labels = []
    for name in ("chrome", "gptbot", "script"):
        attempt = _attempt(fetch, origen + "/", name)
        attempts.append(attempt)
        home_labels.append(attempt["clasificacion"])
    robots = _attempt(fetch, origen + "/robots.txt", "script")
    attempts.append(robots)
    robots_label = "no_mencionado"
    if robots.get("clasificacion") == "ok" and robots.get("body") is not None:
        robots_label = robots_gptbot(robots["body"].decode("utf-8", errors="ignore"))
    sitemap = _attempt(fetch, origen + "/sitemap.xml", "script")
    attempts.append(sitemap)
    sitemap_urls = None
    sitemap_truncado = None
    if sitemap.get("status") == 200 and sitemap.get("body") is not None:
        parsed = sitemap_locs(sitemap["body"].decode("utf-8", errors="ignore"))
        if parsed["is_index"]:
            children = parsed["locs"]
            sitemap_truncado = len(children) > MAX_SITEMAP_CHILDREN
            count = 0
            for child in children[:MAX_SITEMAP_CHILDREN]:
                child_attempt = _attempt(fetch, child, "script")
                attempts.append(child_attempt)
                if child_attempt.get("status") == 200 and child_attempt.get("body") is not None:
                    count += len(sitemap_locs(child_attempt["body"].decode("utf-8", errors="ignore"))["locs"])
            sitemap_urls = count
        else:
            sitemap_urls = len(parsed["locs"])
            sitemap_truncado = False
    decision = cohort_of(True, origen, home_labels, robots_label)
    summary = {
        "tiene_web": True,
        "origen": origen,
        "cohorte": decision["cohorte"],
        "cohorte_motivo": decision["cohorte_motivo"],
        "sitemap_urls": sitemap_urls,
        "sitemap_truncado": sitemap_truncado,
    }
    stored = [{key: value for key, value in attempt.items() if key != "body"} for attempt in attempts]
    return summary, stored


def _attempt(fetch: Callable[..., Dict[str, Any]], url: str, user_agent: str) -> Dict[str, Any]:
    last: Dict[str, Any] = {}
    for intento in (1, 2, 3):
        started = time.monotonic()
        try:
            result = fetch(url, USER_AGENTS[user_agent], TIMEOUT_S)
        except Exception as exc:
            result = {"status": None, "body": b"", "headers": {}, "error": str(exc)[:300], "timeout_alcanzado": False}
        elapsed = int((time.monotonic() - started) * 1000)
        body = result.get("body") or b""
        if isinstance(body, str):
            body = body.encode("utf-8")
        headers = {str(key).lower(): str(value) for key, value in (result.get("headers") or {}).items()}
        timeout = bool(result.get("timeout_alcanzado"))
        error = result.get("error")
        status = result.get("status")
        last = {
            "url": url,
            "user_agent": user_agent,
            "intento": intento,
            "status": status,
            "body_bytes": len(body) if status is not None else None,
            "response_ms": result.get("response_ms") if result.get("response_ms") is not None else elapsed,
            "server": headers.get("server"),
            "cf_ray": headers.get("cf-ray"),
            "x_robots_tag": headers.get("x-robots-tag"),
            "vary": headers.get("vary"),
            "body_hash": hashlib.sha256(body).hexdigest() if status is not None else None,
            "clasificacion": classify_body(status, body, timeout, error),
            "timeout_alcanzado": timeout,
            "error": error,
            "body": body,
        }
        if last["clasificacion"] != "failed":
            return last
        if intento < 3:
            time.sleep(0.2 * (2 ** (intento - 1)))
    return last


def _fetch(url: str, user_agent: str, timeout: float) -> Dict[str, Any]:
    import urllib.error
    import urllib.request

    request = urllib.request.Request(url, headers={"User-Agent": user_agent, "Accept": "*/*"})
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read(1_000_000)
            headers = {key: value for key, value in response.headers.items()}
            return {
                "status": getattr(response, "status", None) or response.getcode(),
                "body": body,
                "headers": headers,
                "response_ms": int((time.monotonic() - started) * 1000),
                "timeout_alcanzado": False,
                "error": None,
            }
    except urllib.error.HTTPError as exc:
        body = exc.read(1_000_000) if exc.fp else b""
        headers = {key: value for key, value in exc.headers.items()} if exc.headers else {}
        return {
            "status": exc.code,
            "body": body,
            "headers": headers,
            "response_ms": int((time.monotonic() - started) * 1000),
            "timeout_alcanzado": False,
            "error": None,
        }
    except TimeoutError:
        return {"status": None, "body": b"", "headers": {}, "response_ms": int(timeout * 1000), "timeout_alcanzado": True, "error": "timeout"}
    except Exception as exc:
        timed_out = "timed out" in str(exc).lower()
        return {
            "status": None,
            "body": b"",
            "headers": {},
            "response_ms": int((time.monotonic() - started) * 1000),
            "timeout_alcanzado": timed_out,
            "error": str(exc)[:300],
        }


def _stale(job) -> bool:
    beat = job.heartbeat_at or job.created_at
    if beat is None:
        return False
    if beat.tzinfo is None:
        beat = beat.replace(tzinfo=timezone.utc)
    return (_now() - beat).total_seconds() > STALE_SECONDS


SITIOS_COLUMNS = (
    "company_id",
    "celda_id",
    "empresa",
    "website",
    "tiene_web",
    "cohorte",
    "cohorte_motivo",
    "origen",
    "sitemap_urls",
    "sitemap_truncado",
    "measurement_round",
    "measured_at",
)


def sitios_csv(rows: Sequence[Dict[str, Any]]) -> str:
    import csv
    import io

    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=SITIOS_COLUMNS, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({key: "" if row.get(key) is None else row.get(key) for key in SITIOS_COLUMNS})
    return buffer.getvalue()


def export_sitios_csv(celda_id: str) -> str:
    from app.dashboard.models import Exp789SitioMedicion

    db = _session()
    try:
        models = _models()
        empresas = {
            row.id: row
            for row in db.query(models["empresa"]).filter(models["empresa"].celda_id == celda_id).all()
        }
        mediciones = (
            db.query(Exp789SitioMedicion)
            .filter(Exp789SitioMedicion.celda_id == celda_id)
            .order_by(Exp789SitioMedicion.measurement_round.asc(), Exp789SitioMedicion.company_id.asc())
            .all()
        )
        rows = []
        for item in mediciones:
            empresa = empresas.get(item.company_id)
            rows.append(
                {
                    "company_id": item.company_id,
                    "celda_id": item.celda_id,
                    "empresa": (empresa.nombre if empresa else "") or "",
                    "website": (empresa.website if empresa else "") or "",
                    "tiene_web": "true" if item.tiene_web else "false",
                    "cohorte": item.cohorte or "",
                    "cohorte_motivo": item.cohorte_motivo or "",
                    "origen": item.origen or "",
                    "sitemap_urls": item.sitemap_urls,
                    "sitemap_truncado": None if item.sitemap_truncado is None else ("true" if item.sitemap_truncado else "false"),
                    "measurement_round": item.measurement_round,
                    "measured_at": item.measured_at.isoformat() if item.measured_at else "",
                }
            )
        return sitios_csv(rows)
    finally:
        db.close()


def _public_job(job, counts: Dict[str, int]) -> Dict[str, Any]:
    progress = job.progress or {}
    return {
        "job_id": job.job_id,
        "celda_id": job.celda_id,
        "status": job.status,
        "measurement_round": job.measurement_round,
        "censo_sha256": job.censo_sha256,
        "progress": progress,
        "cohortes": counts,
        "usa_ia": False,
        "costo_api_usd": 0,
        "error": job.error,
    }
