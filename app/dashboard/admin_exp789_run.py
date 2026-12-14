"""
Recolección de respuestas para los experimentos 7, 8 y 9.

Los tres experimentos leen la misma recolección. No hay un motor por experimento.
Cada prompt se pregunta a ChatGPT, AI Overview y Gemini, con el país de la celda.
El 7 analiza variables de la pyme, el 8 la velocidad y el 9 la cantidad de páginas.
Este módulo solo guarda las respuestas y las menciones. No mide el sitio.
"""
from __future__ import annotations

import logging
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence

from sqlalchemy.orm.attributes import flag_modified

from app.dashboard.admin_exp789_census import (
    _frozen_map,
    _load_prompts,
    _models,
    _record_from_row,
    _session,
    normalize_text,
)

logger = logging.getLogger(__name__)

ENGINES = (
    {"id": "chatgpt", "provider": "chatgpt", "label": "ChatGPT"},
    {"id": "aioverview", "provider": "aioverview", "label": "Google AI Overview"},
    {"id": "gemini", "provider": "gemini", "label": "Gemini"},
)
MIN_NAME_LEN = 8
STALE_SECONDS = 180
TEXT_LIMIT = 20000
_GENERIC_NAMES = {
    "clinica dental",
    "clinica odontologica",
    "odontologo",
    "dentista",
    "policlinica dental",
    "medicina estetica",
    "clinica estetica",
    "centro de estetica",
    "despacho de abogados",
    "estudio juridico",
    "abogado",
    "bufete de abogados",
}
# Palabras de rubro, especialidad o relleno. Si el nombre no deja otra cosa, no es una empresa.
_RUBRO_TOKENS = frozenset(
    {
        "a",
        "de",
        "del",
        "e",
        "el",
        "en",
        "la",
        "las",
        "los",
        "y",
        "dr",
        "dra",
        "doctor",
        "doctora",
        "lic",
        "odontologia",
        "odontologica",
        "odontologico",
        "odontologo",
        "odontologa",
        "dentista",
        "dental",
        "dientes",
        "ortodoncia",
        "ortodoncia",
        "implantologia",
        "endodoncia",
        "periodoncia",
        "protesis",
        "implantes",
        "blanqueamiento",
        "clinica",
        "consultorio",
        "policlinica",
        "medicina",
        "estetica",
        "estetico",
        "esteticos",
        "belleza",
        "abogado",
        "abogada",
        "abogados",
        "juridico",
        "juridica",
        "juridicos",
        "estudio",
        "despacho",
        "bufete",
        "asesoria",
        "legal",
        "integral",
        "general",
        "familiar",
        "uy",
        "uruguay",
        "montevideo",
    }
)


def es_solo_rubro(nombre_normalizado: str) -> bool:
    tokens = [token for token in (nombre_normalizado or "").split() if token]
    if not tokens:
        return True
    return not any(token not in _RUBRO_TOKENS for token in tokens)


def match_empresas(text: str, empresas: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Nombre completo normalizado, como frase. El puesto es el orden en el texto."""
    haystack = f" {normalize_text(text)} "
    hits: List[Dict[str, Any]] = []
    seen = set()
    for empresa in empresas:
        nombre = (empresa.get("nombre") or "").strip()
        key = (empresa.get("nombre_normalizado") or normalize_text(nombre)).strip()
        if len(key) < MIN_NAME_LEN or key in _GENERIC_NAMES or es_solo_rubro(key) or key in seen:
            continue
        at = haystack.find(f" {key} ")
        if at < 0:
            continue
        seen.add(key)
        hits.append(
            {
                "empresa_id": str(empresa.get("id") or ""),
                "nombre": nombre,
                "posicion_en_respuesta": 0,
                "match_snippet": nombre,
                "_at": at,
            }
        )
    hits.sort(key=lambda item: (item["_at"], item["nombre"].lower()))
    for index, hit in enumerate(hits, start=1):
        hit["posicion_en_respuesta"] = index
        del hit["_at"]
    return hits


def citations_of(result: Dict[str, Any], provider: str) -> List[Dict[str, Any]]:
    from app.dashboard.admin_es_en_experiment import build_experiment_citations
    from app.dashboard.experiment_url_norm import hostname_from_url, normalize_url

    raw_result = result.get("raw") if isinstance(result.get("raw"), dict) else result
    try:
        extracted = build_experiment_citations(provider, raw_result)
    except Exception:
        extracted = []
    out = []
    for item in extracted:
        raw_url = (item.get("cited_url") or "").strip()
        if not raw_url:
            continue
        out.append(
            {
                "cited_url_raw": raw_url,
                "cited_url_normalized": normalize_url(raw_url),
                "cited_domain": hostname_from_url(raw_url),
                "citation_position": item.get("citation_position"),
            }
        )
    return out


def mark_domain_citations(hits: List[Dict[str, Any]], citations: Sequence[Dict[str, Any]], empresas: Sequence[Dict[str, Any]]) -> None:
    from app.dashboard.experiment_url_norm import hostname_from_url

    by_id = {str(item.get("id") or ""): item for item in empresas}
    domains = {item.get("cited_domain") or "" for item in citations}
    domains.discard("")
    for hit in hits:
        empresa = by_id.get(hit.get("empresa_id") or "")
        host = hostname_from_url((empresa or {}).get("website") or "")
        hit["citacion_dominio"] = bool(host) and host in domains


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def _stale(run) -> bool:
    hb = run.heartbeat_at or run.created_at
    if hb is None:
        return True
    if hb.tzinfo is None:
        hb = hb.replace(tzinfo=timezone.utc)
    return (_now() - hb).total_seconds() > STALE_SECONDS


def _query(prompt: str, country: str, provider: str) -> Dict[str, Any]:
    from app.dashboard.cloro_api import _query_one, extract_text_from_cloro_result

    result = _query_one(prompt, country, provider)
    if not isinstance(result, dict):
        return {"success": False, "text": "", "error": "respuesta vacía"}
    text = (result.get("text") or "").strip()
    if not text:
        text = extract_text_from_cloro_result(result).strip()
    return {
        "success": bool(result.get("success")) and bool(text),
        "text": text[:TEXT_LIMIT],
        "error": None if text else (result.get("error") or "sin texto"),
        "raw": result,
    }


def latest_run(celda_id: str) -> Optional[Dict[str, Any]]:
    from app.dashboard.models import Exp789Run

    db = _session()
    try:
        run = (
            db.query(Exp789Run)
            .filter(Exp789Run.celda_id == celda_id)
            .order_by(Exp789Run.created_at.desc())
            .first()
        )
        if run is None:
            return None
        return _public_run(db, run, stale=_stale(run) and run.status in ("queued", "running"))
    finally:
        db.close()


def start_probe(celda_id: str) -> Dict[str, Any]:
    """Un prompt, tres motores. Sirve para ver mención, puesto y citas antes de la celda entera."""
    return start_run(celda_id, probe=True)


def pending_engine_calls(prompts: Sequence[Dict[str, Any]], saved: Sequence[tuple]) -> List[tuple]:
    """Pares prompt × motor que todavía no tienen fila. saved es (prompt_id, provider)."""
    done = {(prompt_id, provider) for prompt_id, provider in saved}
    pending = []
    for prompt in prompts:
        for engine in ENGINES:
            if (prompt["prompt_id"], engine["provider"]) not in done:
                pending.append((prompt, engine))
    return pending


def start_run(celda_id: str, probe: bool = False) -> Dict[str, Any]:
    from app.dashboard.models import Exp789Run, Exp789RunResult

    db = _session()
    try:
        from app.dashboard.admin_exp789_census import ensure_cells

        ensure_cells(db)
        models = _models()
        cell = db.get(models["celda"], celda_id)
        if cell is None:
            raise ValueError("Celda desconocida")
        censo = _frozen_map(db, "censo").get(celda_id)
        prompts = _frozen_map(db, "prompts").get(celda_id)
        prompt_rows = _load_prompts(db, celda_id)
        if censo is None or prompts is None or len(prompt_rows) != 30:
            raise ValueError(
                "Esta celda tiene que tener el censo y los 30 prompts congelados antes de correr."
            )
        existing = (
            db.query(Exp789Run)
            .filter(Exp789Run.celda_id == celda_id, Exp789Run.status.in_(("queued", "running", "interrupted")))
            .order_by(Exp789Run.created_at.desc())
            .first()
        )
        if existing and existing.status in ("queued", "running") and not _stale(existing):
            run_id = existing.run_id
            db.commit()
            return _public_run(db, existing) or {"run_id": run_id, "status": existing.status}
        resume = None
        if existing and (existing.status == "interrupted" or _stale(existing)):
            expected = 1 if (existing.progress or {}).get("prueba") else 30
            saved_n = (
                db.query(Exp789RunResult)
                .filter(Exp789RunResult.run_id == existing.run_id)
                .count()
            )
            if saved_n < expected * len(ENGINES) and bool((existing.progress or {}).get("prueba")) == probe:
                resume = existing
        if resume is not None:
            resume.status = "queued"
            resume.error = None
            resume.finished_at = None
            resume.heartbeat_at = _now()
            db.commit()
            run_id = resume.run_id
        else:
            if existing and existing.status in ("queued", "running") and _stale(existing):
                existing.status = "interrupted"
                existing.error = "La corrida se cortó. Podés lanzar otra."
                existing.finished_at = _now()
            chosen = sorted(prompt_rows, key=lambda row: row["prompt_id"])[:1] if probe else prompt_rows
            total = len(chosen) * len(ENGINES)
            run = Exp789Run(
                run_id=str(uuid.uuid4()),
                celda_id=celda_id,
                status="queued",
                censo_sha256=censo.sha256,
                prompts_sha256=prompts.sha256,
                progress={
                    "total": total,
                    "done": 0,
                    "failed": 0,
                    "engine": None,
                    "prompt_id": None,
                    "prueba": probe,
                },
            )
            db.add(run)
            db.commit()
            run_id = run.run_id
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    threading.Thread(
        target=_execute_run,
        args=(run_id,),
        name=f"exp789-run-{run_id[:8]}",
        daemon=True,
    ).start()
    return latest_run(celda_id) or {"run_id": run_id, "status": "queued", "celda_id": celda_id}


def _execute_run(run_id: str, query: Optional[Callable[..., Dict[str, Any]]] = None) -> None:
    from app.dashboard.models import Exp789Run, Exp789RunResult

    ask = query or _query
    db = _session()
    try:
        run = db.get(Exp789Run, run_id)
        if run is None:
            return
        models = _models()
        cell = db.get(models["celda"], run.celda_id)
        country = ((cell.pais if cell else None) or "UY").upper()
        prompts = sorted(_load_prompts(db, run.celda_id), key=lambda row: row["prompt_id"])
        if (run.progress or {}).get("prueba"):
            prompts = prompts[:1]
        empresas = []
        for row in db.query(models["empresa"]).filter(models["empresa"].celda_id == run.celda_id).all():
            empresa = _record_from_row(row)
            empresa["id"] = row.id
            empresas.append(empresa)
        saved_rows = (
            db.query(Exp789RunResult.prompt_id, Exp789RunResult.provider, Exp789RunResult.success)
            .filter(Exp789RunResult.run_id == run_id)
            .all()
        )
        saved = [(row.prompt_id, row.provider) for row in saved_rows]
        pending = pending_engine_calls(prompts, saved)
        progress = dict(run.progress or {})
        progress["total"] = len(prompts) * len(ENGINES)
        done = len(saved)
        failed = sum(1 for row in saved_rows if not row.success)
        progress["done"] = done
        progress["failed"] = failed
        run.status = "running"
        run.progress = progress
        run.heartbeat_at = _now()
        run.error = None
        flag_modified(run, "progress")
        db.commit()
        for prompt, engine in pending:
            progress["engine"] = engine["id"]
            progress["prompt_id"] = prompt["prompt_id"]
            run.progress = dict(progress)
            run.heartbeat_at = _now()
            flag_modified(run, "progress")
            db.commit()
            try:
                answer = ask(prompt["prompt_es"], country, engine["provider"])
            except Exception as exc:
                logger.exception("exp789 run %s %s failed", run_id, engine["id"])
                answer = {"success": False, "text": "", "error": str(exc)[:500]}
            text = answer.get("text") or ""
            menciones = match_empresas(text, empresas) if answer.get("success") else []
            citas = citations_of(answer, engine["provider"]) if answer.get("success") else []
            mark_domain_citations(menciones, citas, empresas)
            if not answer.get("success"):
                failed += 1
            db.add(
                Exp789RunResult(
                    id=str(uuid.uuid4()),
                    run_id=run_id,
                    celda_id=run.celda_id,
                    prompt_id=prompt["prompt_id"],
                    experiment=engine["id"],
                    provider=engine["provider"],
                    success=bool(answer.get("success")),
                    error=answer.get("error"),
                    texto=text,
                    menciones=menciones,
                    citas=citas,
                )
            )
            done += 1
            progress["done"] = done
            progress["failed"] = failed
            run.progress = dict(progress)
            run.heartbeat_at = _now()
            flag_modified(run, "progress")
            db.commit()
        run.status = "completed"
        run.finished_at = _now()
        run.error = None
        db.commit()
    except Exception as exc:
        logger.exception("exp789 run %s failed", run_id)
        db.rollback()
        run = db.get(Exp789Run, run_id)
        if run is not None:
            run.status = "failed"
            run.error = str(exc)[:2000]
            run.finished_at = _now()
            db.commit()
    finally:
        db.close()


def _public_run(db, run, stale: bool = False) -> Dict[str, Any]:
    from app.dashboard.models import Exp789RunResult

    results = db.query(Exp789RunResult).filter(Exp789RunResult.run_id == run.run_id).all()
    by_engine = []
    totals: Dict[str, Dict[str, Any]] = {}
    for engine in ENGINES:
        rows = [row for row in results if row.provider == engine["provider"]]
        con_mencion = sum(1 for row in rows if row.menciones)
        menciones = sum(len(row.menciones or []) for row in rows)
        by_engine.append(
            {
                "id": engine["id"],
                "provider": engine["provider"],
                "label": engine["label"],
                "respuestas": len(rows),
                "con_mencion": con_mencion,
                "menciones": menciones,
            }
        )
    for row in results:
        for hit in row.menciones or []:
            nombre = hit.get("nombre") or ""
            if not nombre:
                continue
            slot = totals.setdefault(nombre, {"nombre": nombre, "menciones": 0, "motores": set()})
            slot["menciones"] += 1
            slot["motores"].add(row.provider)
    top = sorted(totals.values(), key=lambda item: (-item["menciones"], item["nombre"].lower()))[:15]
    for item in top:
        item["motores"] = sorted(item["motores"])
    return {
        "run_id": run.run_id,
        "celda_id": run.celda_id,
        "status": "interrupted" if stale else run.status,
        "stale": stale,
        "censo_sha256": run.censo_sha256,
        "prompts_sha256": run.prompts_sha256,
        "progress": run.progress or {},
        "error": run.error,
        "created_at": _iso(run.created_at),
        "finished_at": _iso(run.finished_at),
        "motores": by_engine,
        "top_empresas": top,
        "detalle": [
            {
                "provider": row.provider,
                "prompt_id": row.prompt_id,
                "success": row.success,
                "citas": len(row.citas or []),
                "menciones": [
                    {
                        "nombre": hit.get("nombre"),
                        "posicion_en_respuesta": hit.get("posicion_en_respuesta"),
                        "citacion_dominio": hit.get("citacion_dominio"),
                    }
                    for hit in (row.menciones or [])
                ],
            }
            for row in results
        ],
    }


RESPUESTAS_COLUMNS = (
    "run_id",
    "celda_id",
    "prompt_id",
    "prompt_text",
    "engine",
    "prueba",
    "status",
    "error",
    "citas_n",
    "menciones_n",
    "created_at",
)
MENCIONES_COLUMNS = (
    "run_id",
    "celda_id",
    "prompt_id",
    "engine",
    "company_id",
    "nombre_detectado",
    "posicion_en_respuesta",
    "citacion_dominio",
    "match_snippet",
)
CITAS_COLUMNS = (
    "run_id",
    "celda_id",
    "prompt_id",
    "engine",
    "citation_position",
    "cited_url_raw",
    "cited_url_normalized",
    "cited_domain",
)


def _csv_text(columns: Sequence[str], rows: Sequence[Dict[str, Any]]) -> str:
    import csv
    import io

    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(columns), lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({key: "" if row.get(key) is None else row.get(key) for key in columns})
    return buffer.getvalue()


def prompts_zip(respuestas: Sequence[Dict[str, Any]], menciones: Sequence[Dict[str, Any]], citas: Sequence[Dict[str, Any]]) -> bytes:
    import io
    import zipfile

    blob = io.BytesIO()
    with zipfile.ZipFile(blob, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("respuestas.csv", _csv_text(RESPUESTAS_COLUMNS, respuestas))
        archive.writestr("menciones.csv", _csv_text(MENCIONES_COLUMNS, menciones))
        archive.writestr("citas.csv", _csv_text(CITAS_COLUMNS, citas))
    return blob.getvalue()


def export_prompts_zip(celda_id: str) -> bytes:
    from app.dashboard.models import Exp789Run, Exp789RunResult

    db = _session()
    try:
        prompts = {row["prompt_id"]: row.get("prompt_es") or "" for row in _load_prompts(db, celda_id)}
        runs = {
            run.run_id: run
            for run in db.query(Exp789Run).filter(Exp789Run.celda_id == celda_id).all()
        }
        results = (
            db.query(Exp789RunResult)
            .filter(Exp789RunResult.celda_id == celda_id)
            .all()
        )
        results.sort(key=lambda row: (row.prompt_id or "", {"chatgpt": 0, "aioverview": 1, "gemini": 2}.get(row.provider, 9), row.run_id or ""))
        respuestas = []
        menciones = []
        citas = []
        for row in results:
            run = runs.get(row.run_id)
            prueba = "true" if ((run.progress or {}) if run else {}).get("prueba") else "false"
            citas_row = list(row.citas or [])
            menciones_row = list(row.menciones or [])
            respuestas.append(
                {
                    "run_id": row.run_id,
                    "celda_id": row.celda_id,
                    "prompt_id": row.prompt_id,
                    "prompt_text": prompts.get(row.prompt_id, ""),
                    "engine": row.provider,
                    "prueba": prueba,
                    "status": "ok" if row.success else "failed",
                    "error": row.error or "",
                    "citas_n": len(citas_row),
                    "menciones_n": len(menciones_row),
                    "created_at": row.created_at.isoformat() if row.created_at else "",
                }
            )
            for hit in menciones_row:
                flag = hit.get("citacion_dominio")
                menciones.append(
                    {
                        "run_id": row.run_id,
                        "celda_id": row.celda_id,
                        "prompt_id": row.prompt_id,
                        "engine": row.provider,
                        "company_id": hit.get("empresa_id") or "",
                        "nombre_detectado": hit.get("nombre") or "",
                        "posicion_en_respuesta": hit.get("posicion_en_respuesta"),
                        "citacion_dominio": "" if flag is None else ("true" if flag else "false"),
                        "match_snippet": hit.get("match_snippet") or "",
                    }
                )
            for cita in citas_row:
                citas.append(
                    {
                        "run_id": row.run_id,
                        "celda_id": row.celda_id,
                        "prompt_id": row.prompt_id,
                        "engine": row.provider,
                        "citation_position": cita.get("citation_position"),
                        "cited_url_raw": cita.get("cited_url_raw") or "",
                        "cited_url_normalized": cita.get("cited_url_normalized") or "",
                        "cited_domain": cita.get("cited_domain") or "",
                    }
                )
        return prompts_zip(respuestas, menciones, citas)
    finally:
        db.close()
