"""
Ejecuta un análisis: SCAN_MAX_PROMPTS prompts (default 1), modelos Cloro según plan
(ChatGPT, AI Overview, Gemini; plan admin también Perplexity), ×RUNS_PER_LLM cada uno.
Puede ejecutarse en background (POST /dashboard/run) para no bloquear al usuario.
"""
import gc
import logging
import os
import threading
import time
import ctypes
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.orm.attributes import flag_modified

from app.database import SessionLocal
from app.auth.models import User
from app.setup.models import Brand, AnalysisPrompt
from app.plans import PLAN_ADMIN, effective_plan, max_prompt_slots_for_user, user_shows_chatgpt_ads
from app.dashboard.models import Scan, ScanResult, RawResponse
from app.dashboard.cloro_api import (
    CloroPoolTimeout,
    extract_text_from_cloro_result,
    run_queries_concurrent,
)
from app.dashboard.llm_scan_config import (
    build_cloro_tasks_for_prompts,
    get_brand_runs_per_llm,
    runs_per_llm_for_scan,
)
from app.dashboard.sources_panel import load_or_build_sources_panel, _schedule_sources_panel_rebuild
from app.dashboard.analytics import (
    compute_visibility,
    get_brand_mention_and_position_batch,
    extract_competitors_from_responses,
    reaggregate_competitors_after_prompt_rows_removed,
)
from app.audit.service import record_audit_event
from app.dashboard.geo_recommendations import _primary_brand_name
from app.dashboard.scan_api_costs import persist_scan_api_costs, scan_cost_tracking
from app.dashboard.scan_phase_timings import ScanPhaseTimer, persist_phase_timings, queue_wait_ms
from app.public_env import get_app_url

logger = logging.getLogger(__name__)

try:
    _LIBC = ctypes.CDLL("libc.so.6")
except Exception:
    _LIBC = None

_APPEND_BUSY_BRANDS: set = set()
_APPEND_BUSY_LOCK = threading.Lock()


def set_brand_append_busy(brand_id: str, busy: bool) -> None:
    with _APPEND_BUSY_LOCK:
        if busy:
            _APPEND_BUSY_BRANDS.add(brand_id)
        else:
            _APPEND_BUSY_BRANDS.discard(brand_id)


def is_brand_append_busy(brand_id: str) -> bool:
    with _APPEND_BUSY_LOCK:
        return brand_id in _APPEND_BUSY_BRANDS


_PROMPT_RECALC_BUSY_BRANDS: set = set()
_PROMPT_RECALC_BUSY_LOCK = threading.Lock()


def set_brand_prompt_recalc_busy(brand_id: str, busy: bool) -> None:
    with _PROMPT_RECALC_BUSY_LOCK:
        if busy:
            _PROMPT_RECALC_BUSY_BRANDS.add(brand_id)
        else:
            _PROMPT_RECALC_BUSY_BRANDS.discard(brand_id)


def is_brand_prompt_recalc_busy(brand_id: str) -> bool:
    with _PROMPT_RECALC_BUSY_LOCK:
        return brand_id in _PROMPT_RECALC_BUSY_BRANDS


def prompt_delete_recalc_background_task(
    scan_ids: List[str],
    brand_id: str,
    adopt_prompt_ids: Optional[List[str]] = None,
) -> None:
    """
    Tras borrar prompts o moverlos de set: recalcula agregados solo de los scans
    recibidos (el último completado de cada set). Omite prompts borrados y los que
    ya no pertenecen al set de ese scan. Si `adopt_prompt_ids` viene, antes copia
    al scan de destino las respuestas que esos prompts ya tenían en otro análisis,
    sin un scan nuevo. Los análisis anteriores conservan sus números originales.
    Una sesión por scan.
    """
    try:
        for sid in scan_ids:
            db = SessionLocal()
            try:
                deleted_ids = [
                    row[0]
                    for row in db.query(AnalysisPrompt.id)
                    .filter(
                        AnalysisPrompt.brand_id == brand_id,
                        AnalysisPrompt.deleted_at.isnot(None),
                    )
                    .all()
                ]
                scan = db.query(Scan).filter(Scan.id == sid).first()
                outside: set[str] = set()
                if scan is not None and adopt_prompt_ids:
                    from app.dashboard.prompt_set_adopt import adopt_results_for_scan

                    adopt_results_for_scan(db, scan, adopt_prompt_ids)
                if scan is not None:
                    from app.dashboard.prompt_sets import load_prompt_ids_outside_scan_set, prompt_set_of

                    result_ids = [
                        row[0]
                        for row in db.query(ScanResult.prompt_id)
                        .filter(ScanResult.scan_id == sid)
                        .distinct()
                        .all()
                    ]
                    outside = load_prompt_ids_outside_scan_set(
                        db, result_ids, prompt_set_of(scan)
                    )
                exclude = list({*deleted_ids, *outside})
                recompute_completed_scan_aggregates(
                    db, sid, after_prompt_delete=True, exclude_prompt_ids=exclude or None
                )
                db.commit()
            except Exception:
                logger.exception("prompt_delete_recompute falló scan_id=%s", sid)
                try:
                    db.rollback()
                except Exception:
                    pass
            finally:
                db.close()
    finally:
        set_brand_prompt_recalc_busy(brand_id, False)


def _gc_after_heavy_phase(phase: str) -> None:
    """
    Tras fases que cargan muchas respuestas LLM / JSON en RAM, sugerir al GC que compacte el heap.
    En instancias chicas (p. ej. 2GB) reduce acumulación entre subfases del mismo análisis (best-effort).
    """
    if os.getenv("SCAN_SKIP_GC", "").strip().lower() in ("1", "true", "yes", "on"):
        return
    try:
        gc.collect()
    except Exception:
        logger.debug("gc.collect omitido (%s)", phase, exc_info=True)
        return

    # En Linux/glibc, devolver páginas libres al SO baja el RSS en idle
    # tras análisis pesados (JSON/textos largos), reduciendo el baseline de RAM.
    if os.getenv("SCAN_MALLOC_TRIM", "1").strip().lower() in ("0", "false", "no", "off"):
        return
    if _LIBC is None:
        return
    try:
        _LIBC.malloc_trim(0)
    except Exception:
        logger.debug("malloc_trim omitido (%s)", phase, exc_info=True)


def _scan_max_runtime_minutes_int(*, for_admin: bool = False) -> int:
    """
    Tope del pool Cloro (entero minutos, acotado).
    Admin (más prompts × LLMs): SCAN_MAX_RUNTIME_MINUTES_ADMIN (default 240),
    nunca por debajo del tope base SCAN_MAX_RUNTIME_MINUTES (default 120).
    """
    try:
        m = int(os.getenv("SCAN_MAX_RUNTIME_MINUTES", "120"))
    except ValueError:
        m = 120
    m = max(5, min(24 * 60, m))
    if not for_admin:
        return m
    try:
        admin_m = int(os.getenv("SCAN_MAX_RUNTIME_MINUTES_ADMIN", "240"))
    except ValueError:
        admin_m = 240
    admin_m = max(5, min(24 * 60, admin_m))
    return max(m, admin_m)


def _scan_max_runtime_seconds(*, for_admin: bool = False) -> float:
    """Tope de tiempo para el pool de llamadas a Cloro (prompts × modelos × repeticiones)."""
    return float(_scan_max_runtime_minutes_int(for_admin=for_admin) * 60)


def _brand_owner_is_admin_plan(db: Session, brand: Brand) -> bool:
    user = db.query(User).filter(User.id == brand.user_id).first()
    return bool(user and effective_plan(user) == PLAN_ADMIN)


def _scan_cloro_payload_builder(db: Session, brand: Brand):
    """Conversación de anuncios solo en ChatGPT y solo para los planes que la ven."""
    from app.dashboard.cloro_async import build_scan_async_payload

    user = db.query(User).filter(User.id == brand.user_id).first()
    return build_scan_async_payload(user_shows_chatgpt_ads(user))


def _stale_abandon_running_minutes_effective() -> int:
    """
    Minutos desde run_started_at para tratar execution_status=running como colgado.
    Nunca por debajo del tope admin + margen: un scan admin legítimo no debe abandonarse
    antes de que expire su deadline de Cloro (GET /dashboard/scan-running llama abandon_stale).
    """
    try:
        raw = (os.getenv("SCAN_STALE_ABANDON_AFTER_MINUTES") or "20").strip()
        minutes = int(raw)
    except ValueError:
        minutes = 20
    minutes = max(10, min(24 * 60, minutes))
    cap = _scan_max_runtime_minutes_int(for_admin=True)
    return max(minutes, cap + 15)


def _stale_abandon_finalizing_minutes_effective() -> int:
    """
    Minutos desde el inicio del scan (run_started_at / started_at) mientras finalizing.
    El reloj no se reinicia al pasar de Cloro a fuentes: debe cubrir fase Cloro + post-Cloro.
    """
    try:
        raw_f = (os.getenv("SCAN_STALE_FINALIZING_AFTER_MINUTES") or "180").strip()
        min_f = int(raw_f)
    except ValueError:
        min_f = 180
    min_f = max(45, min(24 * 60, min_f))
    cap = _scan_max_runtime_minutes_int(for_admin=True)
    return max(min_f, cap + 60)


def build_and_store_geo_for_scan(db: Session, scan_id: str) -> None:
    """Ejecuta recomendaciones GEO una vez al inicio del análisis y las guarda en el scan (todos los planes, incl. prueba; el paywall es solo de UI en /accionables-geo)."""
    scan = db.query(Scan).filter(Scan.id == scan_id).first()
    if not scan:
        return
    brand = (
        db.query(Brand)
        .options(joinedload(Brand.variations), joinedload(Brand.keywords))
        .filter(Brand.id == scan.brand_id)
        .first()
    )
    if not brand:
        return
    try:
        from app.dashboard.geo_recommendations import build_geo_recommendations

        scan.geo_recommendations_cache = build_geo_recommendations(brand)
    except Exception as e:
        logger.exception("GEO snapshot falló para scan %s: %s", scan_id, e)
        from app.dashboard.dataforseo_client import configured as _dfs_ok

        scan.geo_recommendations_cache = {
            "url": brand.url or "",
            "domain": "",
            "brand_name_used": None,
            "dataforseo_configured": _dfs_ok(),
            "checks": [],
            "geo_error": (str(e) or "error")[:500],
            "audit_summary": {"pillars": [], "overall": 0},
            "ai_crawler_access": [],
        }
    db.commit()
    db.refresh(scan)


def scan_max_prompts() -> int:
    """Compat env; preferí límites por plan vía max_prompt_slots_for_plan."""
    try:
        return max(1, int(os.getenv("SCAN_MAX_PROMPTS", "1")))
    except ValueError:
        return 1


def count_non_empty_prompts_for_brand(db: Session, brand_id: str) -> int:
    """
    Filas con consulta con texto (sin filtrar por plan).
    El setup sincroniza hasta max_slots filas; las vacías no consumen cupo en planes no admin.
    """
    return (
        db.query(AnalysisPrompt)
        .filter(
            AnalysisPrompt.brand_id == brand_id,
            AnalysisPrompt.deleted_at.is_(None),
            func.trim(AnalysisPrompt.text) != "",
        )
        .count()
    )


def count_prompt_slots_used_for_dashboard(db: Session, brand_id: str, user: User) -> int:
    """
    Cupos usados para badge / append: prompts con texto no vacío marcados «incluir en el análisis».
    """
    return (
        db.query(AnalysisPrompt)
        .filter(
            AnalysisPrompt.brand_id == brand_id,
            AnalysisPrompt.deleted_at.is_(None),
            AnalysisPrompt.included_in_scan.is_(True),
            func.trim(AnalysisPrompt.text) != "",
        )
        .count()
    )


def prompts_for_scan_execution(
    db: Session,
    brand: Brand,
    *,
    prompt_set: str = "primary",
) -> List[AnalysisPrompt]:
    """Prompts que se ejecutan: incluidos, con texto, del set pedido; tope por plan."""
    from app.dashboard.prompt_sets import filter_prompts_for_execution

    user = db.query(User).filter(User.id == brand.user_id).first()
    if not user:
        raise ValueError("User not found")
    plan = effective_plan(user)
    n = max_prompt_slots_for_user(user)
    sel = filter_prompts_for_execution(
        brand.analysis_prompts,
        prompt_set=prompt_set,
        unlimited=plan == PLAN_ADMIN,
        max_slots=n,
    )
    if not sel:
        raise ValueError("Seleccioná al menos un prompt incluido en el análisis.")
    return sel


def analysis_prompt_snapshot_from_brand(
    db: Session,
    brand: Brand,
    *,
    prompt_set: str = "primary",
) -> Optional[str]:
    """Texto de los prompts del análisis al iniciar (separador ||)."""
    try:
        prompts = prompts_for_scan_execution(db, brand, prompt_set=prompt_set)
    except ValueError:
        return None
    if not prompts:
        return None
    parts = [(p.text or "").strip() for p in prompts]
    if not any(parts):
        return None
    return "||".join(parts)


def _extract_item_text(item: dict) -> str:
    """
    Texto de respuesta para persistir y analizar menciones.
    Preferimos `text` / `answer` del payload (lo que suele mostrar la UI) antes que el markdown más largo
    con citas y enlaces. Evita visibilidad basada en contenido que el usuario no ve en el chat.
    """
    if not isinstance(item, dict):
        return ""

    def _add(candidates: List[str], s: object) -> None:
        if isinstance(s, str) and s.strip():
            candidates.append(s.strip())

    def _primary_visible(root: dict) -> List[str]:
        out: List[str] = []
        for key in ("text", "answer"):
            v = root.get(key)
            if isinstance(v, str) and v.strip():
                out.append(v.strip())
        return out

    prim = _primary_visible(item)
    if prim:
        return prim[0]

    candidates: List[str] = []
    _add(candidates, item.get("text"))
    _add(candidates, item.get("markdown"))
    _add(candidates, item.get("answer"))
    _add(candidates, item.get("body"))
    _add(candidates, extract_text_from_cloro_result(item))

    for key in ("chatgpt", "aioverview", "gemini", "perplexity", "google", "result"):
        sub = item.get(key)
        if isinstance(sub, dict):
            ps = _primary_visible(sub)
            if ps:
                return ps[0]
            _add(candidates, sub.get("text"))
            _add(candidates, sub.get("markdown"))
            _add(candidates, sub.get("answer"))
            _add(candidates, extract_text_from_cloro_result(sub))

    if not candidates:
        return ""
    return max(candidates, key=len)


def execute_scan_for_scan_id(db: Session, scan_id: str) -> Scan:
    scan = db.query(Scan).filter(Scan.id == scan_id).first()
    if not scan:
        raise ValueError("Scan not found")
    if scan.finished_at is not None:
        raise ValueError("Scan already finished")

    ex = getattr(scan, "execution_status", None)
    if ex == "queued":
        raise ValueError("Scan is queued")
    if ex in ("completed", "failed"):
        raise ValueError("Scan already finished")

    brand = db.query(Brand).filter(Brand.id == scan.brand_id).first()
    if not brand:
        raise ValueError("Brand not found")

    from app.dashboard.prompt_sets import prompt_set_of

    variations = [v.variation for v in brand.variations]
    prompts = prompts_for_scan_execution(db, brand, prompt_set=prompt_set_of(scan))
    if not prompts:
        raise ValueError("No analysis prompts configured")
    if not variations:
        raise ValueError("No brand variations configured")

    country = brand.country_iso

    from app.corpus.replay import replay_for_brand

    live_prompts, corpus_tuples, corpus_meta = replay_for_brand(db, brand, prompts)
    if corpus_meta:
        sm_corpus = dict(scan.summary) if isinstance(getattr(scan, "summary", None), dict) else {}
        sm_corpus["corpus_prompts"] = corpus_meta
        scan.summary = sm_corpus
        flag_modified(scan, "summary")
        db.commit()

    tasks = build_cloro_tasks_for_prompts(db, brand, live_prompts)

    from app.dashboard.cloro_async import cloro_transport_mode_label

    for_admin = _brand_owner_is_admin_plan(db, brand)
    runtime_min = _scan_max_runtime_minutes_int(for_admin=for_admin)
    logger.info(
        "Scan %s: Cloro transport=%s tasks=%s runtime_min=%s admin=%s",
        scan_id,
        cloro_transport_mode_label(),
        len(tasks),
        runtime_min,
        for_admin,
    )

    phase_timer = ScanPhaseTimer()
    qw = queue_wait_ms(scan)
    if qw is not None:
        phase_timer.set_ms("queue_wait_ms", qw)

    is_fast = bool(getattr(scan, "fast_scan", False))
    on_item_complete = None
    runs_per_llm = get_brand_runs_per_llm(brand, db=db)
    sm_runs = dict(scan.summary) if isinstance(getattr(scan, "summary", None), dict) else {}
    sm_runs["runs_per_llm"] = runs_per_llm
    scan.summary = sm_runs
    flag_modified(scan, "summary")
    db.commit()
    if is_fast:
        from app.dashboard.fast_scan_persist import (
            init_fast_scan_progress,
            persist_incremental_cloro_item,
        )
        from app.setup.analysis_provider_pref import get_brand_scan_providers

        expected_providers = get_brand_scan_providers(db, brand)
        init_fast_scan_progress(
            db,
            scan,
            expected_tasks=len(tasks) + len(corpus_tuples),
            expected_providers=expected_providers,
            prompt_ids=[p.id for p in prompts],
            runs_per_llm=runs_per_llm,
        )
        vars_copy = list(variations)

        def on_item_complete(pid, ptext, prov, ri, item, _sid=scan_id, _vars=vars_copy):
            persist_incremental_cloro_item(_sid, pid, ptext, prov, ri, item, _vars)

        for pid, ptext, prov, ri, item in corpus_tuples:
            persist_incremental_cloro_item(scan_id, pid, ptext, prov, ri, item, vars_copy)

    deadline = time.monotonic() + _scan_max_runtime_seconds(for_admin=for_admin)
    with phase_timer.phase("cloro_fetch_ms"):
        if tasks:
            results = run_queries_concurrent(
                country,
                tasks,
                deadline_monotonic=deadline,
                scan_id=scan_id,
                scan_source=getattr(scan, "source", None),
                db=db,
                payload_builder=_scan_cloro_payload_builder(db, brand),
                on_item_complete=on_item_complete,
            )
        else:
            results = []
    extra_corpus = [] if is_fast else corpus_tuples
    results_sorted = sorted(list(results) + extra_corpus, key=lambda x: (x[0], x[2], x[3]))
    del results
    _gc_after_heavy_phase("post_cloro_fetch")
    db.refresh(scan)
    if scan.finished_at is not None:
        logger.warning(
            "Scan %s: omitir guardado de resultados (ya finalizado, p. ej. cancelación admin tras Cloro)",
            scan_id,
        )
        del results_sorted
        _gc_after_heavy_phase("aborted_post_cloro")
        return scan
    ex_now = (getattr(scan, "execution_status", None) or "").strip() or None
    if ex_now and ex_now != "running":
        logger.warning(
            "Scan %s: omitir guardado de resultados (estado=%s, p. ej. admin forzó fallo)",
            scan_id,
            ex_now,
        )
        del results_sorted
        _gc_after_heavy_phase("aborted_post_cloro")
        return scan
    from app.dashboard.fast_scan_persist import existing_result_keys, refine_mentions_openai

    already = existing_result_keys(db, scan.id) if is_fast else set()
    pending_items = [
        row
        for row in results_sorted
        if (row[0], (row[2] or "").strip().lower(), int(row[3])) not in already
    ]
    texts = [_extract_item_text(item) for (_, _, _, _, item) in pending_items]
    with phase_timer.phase("brand_mentions_ms"):
        if is_fast:
            mention_position_list = []
        else:
            mention_position_list = get_brand_mention_and_position_batch(texts, variations)

    with phase_timer.phase("persist_results_ms"):
        from app.dashboard.cloro_query_fanout import (
            load_brand_fanout_cache,
            save_brand_fanout_cache,
            upsert_fanout_in_cache,
            _queries_from_stored_extracts,
            FANOUT_FETCH_PROVIDERS,
        )

        fanout_cache = load_brand_fanout_cache(brand)
        for i, (prompt_id, prompt_text, provider, run_index, item) in enumerate(pending_items):
            mentioned, position = mention_position_list[i] if i < len(mention_position_list) else (False, None)
            body = _extract_item_text(item)
            if not (body or "").strip():
                mentioned, position = False, None
            scan_result = ScanResult(
                scan_id=scan.id,
                prompt_id=prompt_id,
                provider=provider,
                run_index=run_index,
                brand_mentioned=mentioned,
                position=position,
                raw_text=body or item.get("text"),
            )
            db.add(scan_result)
            db.flush()
            extracts = item.get("cloro_extracts") if isinstance(item, dict) else None
            raw_row = RawResponse(
                scan_result_id=scan_result.id,
                provider=provider,
                prompt=prompt_text,
                response_text=body,
                sources=item.get("sources"),
                cloro_extracts=extracts,
                cloro_task_id=item.get("cloro_task_id") if isinstance(item, dict) else None,
                cloro_request_id=item.get("cloro_request_id") if isinstance(item, dict) else None,
            )
            db.add(raw_row)
            db.flush()
            prov_l = (provider or "").strip().lower()
            if prov_l in FANOUT_FETCH_PROVIDERS:
                queries = _queries_from_stored_extracts(extracts)
                if queries:
                    upsert_fanout_in_cache(
                        fanout_cache,
                        prompt_id=prompt_id,
                        prompt_text=prompt_text,
                        provider=prov_l,
                        queries=queries,
                        source="scan",
                        scan_id=scan.id,
                        run_index=run_index,
                        raw_response_id=raw_row.id,
                    )
        save_brand_fanout_cache(db, brand, fanout_cache)

        db.commit()
        if is_fast:
            db.refresh(scan)
            try:
                refine_mentions_openai(db, scan, variations)
                db.commit()
            except Exception:
                logger.exception("refine mentions post-persist falló scan=%s", scan.id)
    del results_sorted
    del texts
    del mention_position_list
    _gc_after_heavy_phase("post_cloro_persist")
    return _complete_scan_after_llm_results(db, scan, brand, variations, phase_timer)


def _complete_scan_after_llm_results(
    db: Session,
    scan: Scan,
    brand: Brand,
    variations: List[str],
    phase_timer: ScanPhaseTimer,
) -> Scan:
    """Visibilidad, competidores, fuentes y finished_at (tras persistir respuestas LLM)."""
    scan_id = scan.id
    is_fast = bool(getattr(scan, "fast_scan", False))
    with phase_timer.phase("visibility_ms"):
        visibility_pct, summary = compute_visibility(db, scan.id)
        if summary is None:
            summary = {}
        old_sm_cloro = dict(scan.summary) if isinstance(scan.summary, dict) else {}
        summary = dict(summary)
        from app.dashboard.cloro_async_activity import merge_summary_preserving_cloro_async

        summary = merge_summary_preserving_cloro_async(old_sm_cloro, summary)
        if isinstance(old_sm_cloro.get("progressive"), dict):
            summary["progressive"] = old_sm_cloro["progressive"]
        if old_sm_cloro.get("runs_per_llm") is not None and summary.get("runs_per_llm") is None:
            summary["runs_per_llm"] = old_sm_cloro["runs_per_llm"]
        # URL al momento del análisis: columna al crear el scan (no la marca actual al terminar)
        col = (getattr(scan, "brand_url_at_scan", None) or "").strip()
        summary["brand_url"] = col or (brand.url or "").strip()
        snap_prompt = getattr(scan, "analysis_prompt_text_at_scan", None)
        if snap_prompt:
            summary["analysis_prompt_text_at_scan"] = snap_prompt
        if visibility_pct is not None and float(visibility_pct) <= 0:
            summary["zero_visibility_tutorial"] = True
        scan.visibility_pct = visibility_pct
        scan.summary = summary
    with phase_timer.phase("competitors_ms"):
        try:
            competitors, competitors_by_prompt, competitors_by_provider, competitors_by_prompt_by_provider = extract_competitors_from_responses(
                db, scan.id, variations, top_n=10, brand_url=brand.url
            )
            summary = dict(scan.summary or {})
            summary["competitors"] = competitors
            summary["competitors_by_prompt"] = competitors_by_prompt
            summary["competitors_by_provider"] = competitors_by_provider
            summary["competitors_by_prompt_by_provider"] = competitors_by_prompt_by_provider
            scan.summary = summary
        except Exception:
            logger.exception("No se pudieron calcular competidores para scan %s", scan.id)
    if is_fast:
        from app.dashboard.fast_scan_persist import join_geo_audit_background, refresh_progressive_from_db

        try:
            refresh_progressive_from_db(db, scan, cloro_done=True, competitors_ready=True)
            db.commit()
        except Exception:
            logger.exception("progressive competitors_ready falló scan=%s", scan.id)
        join_geo_audit_background(scan_id)
    _gc_after_heavy_phase("post_competitors")

    # Lista de fuentes ya, antes de OpenAI de nombre de marca / GEO, para que el dashboard las vea al toque.
    scan.execution_status = "finalizing"
    db.commit()
    db.refresh(scan)
    if getattr(scan, "execution_status", None) != "finalizing":
        logger.warning(
            "Scan %s: no se precargan fuentes (estado=%s; p. ej. admin forzó fallo)",
            scan_id,
            getattr(scan, "execution_status", None),
        )
        return scan

    with phase_timer.phase("sources_panel_ms"):
        try:
            db.refresh(scan)
            load_or_build_sources_panel(db, brand, scan, list_only=True)
        except Exception as e:
            logger.warning("Precarga de fuentes citadas falló (scan %s): %s", scan.id, e, exc_info=True)
        if is_fast:
            from app.dashboard.fast_scan_persist import refresh_progressive_from_db

            try:
                refresh_progressive_from_db(db, scan, sources_ready=True)
                db.commit()
            except Exception:
                logger.exception("progressive sources_ready falló scan=%s", scan.id)
    _gc_after_heavy_phase("post_sources_panel")

    with phase_timer.phase("brand_display_name_ms"):
        try:
            from app.dashboard.analytics import infer_brand_display_name_openai

            b2 = (
                db.query(Brand)
                .options(joinedload(Brand.keywords), joinedload(Brand.variations))
                .filter(Brand.id == brand.id)
                .first()
            )
            if b2:
                kws = [k.keyword for k in (b2.keywords or [])]
                vars_ = [v.variation for v in (b2.variations or [])]
                disp = infer_brand_display_name_openai(b2.url, vars_, kws)
                if disp:
                    summary = dict(scan.summary or {})
                    summary["brand_display_name_ai"] = disp
                    scan.summary = summary
        except Exception as e:
            logger.warning("Nombre de marca para UI (OpenAI) omitido (scan %s): %s", scan.id, e)

    db.commit()
    db.refresh(scan)
    if getattr(scan, "execution_status", None) == "failed":
        logger.warning(
            "Scan %s: worker detenido tras commit parcial (admin marcó fallo durante post-Cloro)",
            scan_id,
        )
        return scan

    with phase_timer.phase("geo_sources_ms"):
        try:
            from app.dashboard.source_actionability import merge_actionable_source_checks_into_scan_geo

            merge_actionable_source_checks_into_scan_geo(db, scan, brand, variations)
            db.commit()
            db.refresh(scan)
        except Exception as e:
            logger.warning("Fusión GEO por fuentes citadas falló (scan %s): %s", scan.id, e)

    if getattr(scan, "execution_status", None) == "failed":
        logger.warning(
            "Scan %s: worker detenido tras GEO/fuentes (admin marcó fallo)",
            scan_id,
        )
        return scan

    with phase_timer.phase("content_plan_ms"):
        # Accionables GEO y el plan por fechas se arman a mano desde Accionables, no al terminar el scan.
        logger.info("Scan %s: omitir content plan post-scan (accionables GEO manuales)", scan_id)
        if is_fast:
            from app.dashboard.fast_scan_persist import refresh_progressive_from_db

            try:
                refresh_progressive_from_db(db, scan, content_ready=True)
                db.commit()
            except Exception:
                logger.exception("progressive content_ready falló scan=%s", scan.id)

    db.refresh(scan)
    if getattr(scan, "execution_status", None) != "finalizing":
        logger.warning(
            "Scan %s: no se marca completed (estado=%s tras precarga fuentes)",
            scan_id,
            getattr(scan, "execution_status", None),
        )
        return scan

    with phase_timer.phase("ahrefs_ms"):
        try:
            from app.dashboard.ahrefs_client import (
                persist_scan_summary_competitor_domain_ratings,
                refresh_ahrefs_cache_for_brand,
            )

            db.refresh(brand)
            refresh_ahrefs_cache_for_brand(db, brand, scan=scan)
            db.refresh(scan)
            persist_scan_summary_competitor_domain_ratings(db, scan, brand)
        except Exception as e:
            logger.warning("Ahrefs post-scan omitido (scan %s): %s", scan.id, e)

    db.refresh(scan)
    if getattr(scan, "execution_status", None) != "finalizing":
        logger.warning(
            "Scan %s: no se marca completed (estado=%s tras Ahrefs)",
            scan_id,
            getattr(scan, "execution_status", None),
        )
        return scan

    scan.execution_status = "completed"
    scan.finished_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(scan)

    with phase_timer.phase("dataforseo_ms"):
        try:
            from app.dashboard.dataforseo_client import refresh_dataforseo_panel_cache_for_brand

            db.refresh(brand)
            refresh_dataforseo_panel_cache_for_brand(db, brand)
        except Exception as e:
            logger.warning("DataForSEO post-scan omitido (scan %s): %s", scan.id, e)

    with phase_timer.phase("panel_cache_ms"):
        try:
            from app.dashboard.panel_cache import warm_panel_cache_after_scan

            db.refresh(brand)
            db.refresh(scan)
            warm_panel_cache_after_scan(db, brand, scan)
        except Exception as e:
            logger.warning("Panel cache post-scan omitido (scan %s): %s", scan.id, e)

    try:
        persist_phase_timings(db, scan, phase_timer.as_dict())
    except Exception as e:
        logger.warning("phase_timings no persistidos (scan %s): %s", scan.id, e)

    _gc_after_heavy_phase("post_scan_complete")
    return scan


def complete_orphaned_fast_scan(scan_id: str) -> Optional[Scan]:
    """Retoma competidores/fuentes si el worker murió tras persistir Cloro (uvicorn --reload, OOM)."""
    from app.dashboard.fast_scan_persist import (
        _lock_for_scan,
        fast_scan_llm_results_complete,
        refine_mentions_openai,
    )

    lock = _lock_for_scan(scan_id)
    if not lock.acquire(blocking=False):
        logger.info("complete_orphaned_fast_scan ya en curso scan=%s", scan_id)
        return None
    db = SessionLocal()
    try:
        scan = db.query(Scan).filter(Scan.id == scan_id).first()
        if not scan or scan.finished_at is not None:
            return scan
        if getattr(scan, "execution_status", None) == "failed":
            return scan
        nres = db.query(func.count(ScanResult.id)).filter(ScanResult.scan_id == scan.id).scalar() or 0
        if not fast_scan_llm_results_complete(scan, int(nres)):
            logger.warning(
                "complete_orphaned_fast_scan omitido (Cloro incompleto) scan=%s results=%s",
                scan_id,
                nres,
            )
            return scan
        brand = (
            db.query(Brand)
            .options(joinedload(Brand.keywords), joinedload(Brand.variations))
            .filter(Brand.id == scan.brand_id)
            .first()
        )
        if not brand:
            logger.warning("complete_orphaned_fast_scan sin marca scan=%s", scan_id)
            return scan
        variations = [v.variation for v in (brand.variations or [])]
        logger.info("Reanudando post-Cloro de fast_scan huérfano scan=%s results=%s", scan_id, nres)
        try:
            refine_mentions_openai(db, scan, variations)
            db.commit()
            db.refresh(scan)
        except Exception:
            logger.exception("refine mentions orphan resume falló scan=%s", scan_id)
        return _complete_scan_after_llm_results(db, scan, brand, variations, ScanPhaseTimer())
    finally:
        db.close()
        lock.release()


def execute_append_prompt_to_completed_scan(db: Session, scan_id: str, prompt_id: str) -> Scan:
    """Un solo prompt; pipeline completo (fuentes síncronas, Ahrefs, DataForSEO)."""
    return execute_append_prompts_to_completed_scan(
        db, scan_id, [prompt_id], light_aggregate=False
    )


def execute_append_prompts_to_completed_scan(
    db: Session,
    scan_id: str,
    prompt_ids: List[str],
    *,
    light_aggregate: bool = False,
) -> Scan:
    """
    Ejecuta Cloro solo para los prompts indicados (un pool de tareas) y persiste resultados.
    Recalcula visibilidad y competidores sobre todo el scan.

    light_aggregate=True (varios prompts / modal): invalida caché de fuentes y reconstruye en
    segundo plano; omite Ahrefs/DataForSEO y fusión GEO por citas en esta pasada (menos demora).
    """
    if not prompt_ids:
        raise ValueError("No prompt ids")
    scan = db.query(Scan).filter(Scan.id == scan_id).first()
    if not scan:
        raise ValueError("Scan not found")
    if scan.finished_at is None:
        raise ValueError("Scan is not finished")
    if getattr(scan, "execution_status", None) != "completed":
        raise ValueError("Scan must be in completed status")

    brand = (
        db.query(Brand)
        .options(joinedload(Brand.variations))
        .filter(Brand.id == scan.brand_id)
        .first()
    )
    if not brand:
        raise ValueError("Brand not found")
    variations = [v.variation for v in brand.variations]
    if not variations:
        raise ValueError("No brand variations configured")

    prompts: List[AnalysisPrompt] = []
    for pid in prompt_ids:
        pid = (pid or "").strip()
        if not pid:
            raise ValueError("Empty prompt id")
        dup = (
            db.query(ScanResult)
            .filter(ScanResult.scan_id == scan_id, ScanResult.prompt_id == pid)
            .first()
        )
        if dup:
            raise ValueError(f"This prompt already has results in this scan: {pid}")
        prompt = (
            db.query(AnalysisPrompt)
            .filter(AnalysisPrompt.id == pid, AnalysisPrompt.brand_id == brand.id)
            .first()
        )
        if not prompt:
            raise ValueError("Prompt not found")
        prompts.append(prompt)

    country = brand.country_iso
    from app.corpus.replay import replay_for_brand

    live_prompts, corpus_tuples, corpus_meta = replay_for_brand(db, brand, prompts)
    if corpus_meta:
        sm_corpus = dict(scan.summary) if isinstance(getattr(scan, "summary", None), dict) else {}
        previous = sm_corpus.get("corpus_prompts")
        merged = list(previous) if isinstance(previous, list) else []
        known = {str(row.get("prompt_id")) for row in merged if isinstance(row, dict)}
        for row in corpus_meta:
            if str(row.get("prompt_id")) not in known:
                merged.append(row)
        sm_corpus["corpus_prompts"] = merged
        scan.summary = sm_corpus
        flag_modified(scan, "summary")

    tasks = build_cloro_tasks_for_prompts(
        db, brand, live_prompts, runs_per_llm=runs_per_llm_for_scan(scan, brand, db=db)
    )

    for_admin = _brand_owner_is_admin_plan(db, brand)
    deadline = time.monotonic() + _scan_max_runtime_seconds(for_admin=for_admin)
    live_results = (
        run_queries_concurrent(
            country,
            tasks,
            deadline_monotonic=deadline,
            scan_id=scan_id,
            scan_source=getattr(scan, "source", None),
            db=db,
            payload_builder=_scan_cloro_payload_builder(db, brand),
        )
        if tasks
        else []
    )
    results_sorted = sorted(
        list(live_results) + corpus_tuples,
        key=lambda x: (x[0], x[2], x[3]),
    )
    _gc_after_heavy_phase("append_cloro_fetch")

    texts = [_extract_item_text(item) for (_, _, _, _, item) in results_sorted]
    mention_position_list = get_brand_mention_and_position_batch(texts, variations)

    from app.dashboard.cloro_query_fanout import (
        load_brand_fanout_cache,
        save_brand_fanout_cache,
        upsert_fanout_in_cache,
        _queries_from_stored_extracts,
        FANOUT_FETCH_PROVIDERS,
    )

    fanout_cache_append = load_brand_fanout_cache(brand)
    for i, (pid, prompt_text, provider, run_index, item) in enumerate(results_sorted):
        mentioned, position = mention_position_list[i] if i < len(mention_position_list) else (False, None)
        body = _extract_item_text(item)
        if not (body or "").strip():
            mentioned, position = False, None
        scan_result = ScanResult(
            scan_id=scan.id,
            prompt_id=pid,
            provider=provider,
            run_index=run_index,
            brand_mentioned=mentioned,
            position=position,
            raw_text=body or (item.get("text") if isinstance(item, dict) else None),
        )
        db.add(scan_result)
        db.flush()
        extracts = item.get("cloro_extracts") if isinstance(item, dict) else None
        raw_row = RawResponse(
            scan_result_id=scan_result.id,
            provider=provider,
            prompt=prompt_text,
            response_text=body,
            sources=item.get("sources") if isinstance(item, dict) else None,
            cloro_extracts=extracts,
            cloro_task_id=item.get("cloro_task_id") if isinstance(item, dict) else None,
            cloro_request_id=item.get("cloro_request_id") if isinstance(item, dict) else None,
        )
        db.add(raw_row)
        db.flush()
        prov_l = (provider or "").strip().lower()
        if prov_l in FANOUT_FETCH_PROVIDERS:
            queries = _queries_from_stored_extracts(extracts)
            if queries:
                upsert_fanout_in_cache(
                    fanout_cache_append,
                    prompt_id=pid,
                    prompt_text=prompt_text,
                    provider=prov_l,
                    queries=queries,
                    source="scan",
                    scan_id=scan.id,
                    run_index=run_index,
                    raw_response_id=raw_row.id,
                )
    save_brand_fanout_cache(db, brand, fanout_cache_append)

    db.commit()
    del results_sorted
    del texts
    del mention_position_list
    _gc_after_heavy_phase("append_cloro_persist")

    snap_prev = (getattr(scan, "analysis_prompt_text_at_scan", None) or "").strip()
    for prompt in prompts:
        new_bit = (prompt.text or "").strip()
        if new_bit:
            snap_prev = f"{snap_prev}||{new_bit}" if snap_prev else new_bit
    scan.analysis_prompt_text_at_scan = snap_prev
    flag_modified(scan, "analysis_prompt_text_at_scan")

    visibility_pct, summary_new = compute_visibility(db, scan.id)
    if summary_new is None:
        summary_new = {}
    summary_new = dict(summary_new)
    old_sm = dict(scan.summary) if isinstance(scan.summary, dict) else {}
    from app.dashboard.cloro_async_activity import merge_summary_preserving_cloro_async

    summary_new = merge_summary_preserving_cloro_async(old_sm, summary_new)
    col = (getattr(scan, "brand_url_at_scan", None) or "").strip()
    summary_new["brand_url"] = col or (brand.url or "").strip()
    if old_sm.get("brand_display_name_ai"):
        summary_new["brand_display_name_ai"] = old_sm["brand_display_name_ai"]
    if visibility_pct is not None and float(visibility_pct) <= 0:
        summary_new["zero_visibility_tutorial"] = True
    else:
        summary_new.pop("zero_visibility_tutorial", None)

    scan.visibility_pct = visibility_pct
    scan.summary = summary_new
    try:
        competitors, competitors_by_prompt, competitors_by_provider, competitors_by_prompt_by_provider = extract_competitors_from_responses(
            db, scan.id, variations, top_n=10, brand_url=brand.url
        )
        summary_new = dict(scan.summary or {})
        summary_new["competitors"] = competitors
        summary_new["competitors_by_prompt"] = competitors_by_prompt
        summary_new["competitors_by_provider"] = competitors_by_provider
        summary_new["competitors_by_prompt_by_provider"] = competitors_by_prompt_by_provider
        scan.summary = summary_new
    except Exception:
        logger.exception("Competidores post-append falló scan %s", scan.id)
    _gc_after_heavy_phase("append_competitors")

    if light_aggregate:
        try:
            db.commit()
            db.refresh(scan)
        except Exception:
            logger.exception("commit post-append light scan %s", scan.id)
        scan.sources_analysis_cache = None
        flag_modified(scan, "sources_analysis_cache")
        from app.dashboard.panel_cache import invalidate_panel_cache

        invalidate_panel_cache(scan)
        flag_modified(scan, "panel_cache")
        db.commit()
        db.refresh(scan)
        try:
            _schedule_sources_panel_rebuild(scan.id)
        except Exception as e:
            logger.warning("schedule sources rebuild post-append scan %s: %s", scan.id, e)
        _gc_after_heavy_phase("append_complete")
        return scan

    scan.sources_analysis_cache = None
    flag_modified(scan, "sources_analysis_cache")
    from app.dashboard.panel_cache import invalidate_panel_cache

    invalidate_panel_cache(scan)
    flag_modified(scan, "panel_cache")
    db.commit()
    db.refresh(scan)

    try:
        load_or_build_sources_panel(db, brand, scan, list_only=True)
    except Exception as e:
        logger.warning("Precarga fuentes post-append scan %s: %s", scan.id, e, exc_info=True)
    _gc_after_heavy_phase("append_sources_panel")

    try:
        from app.dashboard.source_actionability import merge_actionable_source_checks_into_scan_geo

        merge_actionable_source_checks_into_scan_geo(db, scan, brand, variations)
        db.commit()
        db.refresh(scan)
    except Exception as e:
        logger.warning("Fusión GEO por fuentes (append) falló scan %s: %s", scan.id, e)

    db.refresh(scan)
    try:
        from app.dashboard.ahrefs_client import persist_scan_summary_competitor_domain_ratings

        db.refresh(brand)
        persist_scan_summary_competitor_domain_ratings(db, scan, brand)
    except Exception as e:
        logger.warning("Ahrefs post-append omitido scan %s: %s", scan.id, e)

    try:
        from app.dashboard.dataforseo_client import refresh_dataforseo_panel_cache_for_brand

        db.refresh(brand)
        refresh_dataforseo_panel_cache_for_brand(db, brand)
    except Exception as e:
        logger.warning("DataForSEO post-append omitido scan %s: %s", scan.id, e)

    db.commit()
    db.refresh(scan)
    _gc_after_heavy_phase("append_complete")
    return scan


def recompute_completed_scan_aggregates(
    db: Session,
    scan_id: str,
    *,
    after_prompt_delete: bool = False,
    exclude_prompt_ids: Optional[List[str]] = None,
) -> None:
    """
    Tras borrar prompts (soft delete) o cambiar datos, recalcula visibilidad,
    resumen y competidores desde respuestas ya guardadas. `exclude_prompt_ids`
    omite los resultados de esos prompts (borrados) en los agregados.

    Si after_prompt_delete=True: solo números agregados en DB (visibilidad, competidores en summary).
    No llama Cloro/Ahrefs/DataForSEO. Mantiene sources_analysis_cache: GET /sources sirve la vista
    previa al instante y reconstruye en segundo plano cuando la huella ya no coincide.
    """
    scan = db.query(Scan).filter(Scan.id == scan_id).first()
    if not scan or scan.finished_at is None:
        return
    if getattr(scan, "execution_status", None) != "completed":
        return

    brand = (
        db.query(Brand)
        .options(joinedload(Brand.variations))
        .filter(Brand.id == scan.brand_id)
        .first()
    )
    if not brand:
        return
    variations = [v.variation for v in brand.variations]

    visibility_pct, summary_new = compute_visibility(
        db, scan.id, exclude_prompt_ids=exclude_prompt_ids
    )
    if summary_new is None:
        summary_new = {}
    summary_new = dict(summary_new)
    old_sm = dict(scan.summary) if isinstance(scan.summary, dict) else {}
    from app.dashboard.cloro_async_activity import merge_summary_preserving_cloro_async

    summary_new = merge_summary_preserving_cloro_async(old_sm, summary_new)
    col = (getattr(scan, "brand_url_at_scan", None) or "").strip()
    summary_new["brand_url"] = col or (brand.url or "").strip()
    if old_sm.get("brand_display_name_ai"):
        summary_new["brand_display_name_ai"] = old_sm["brand_display_name_ai"]
    if visibility_pct is not None and float(visibility_pct) <= 0:
        summary_new["zero_visibility_tutorial"] = True
    else:
        summary_new.pop("zero_visibility_tutorial", None)

    scan.visibility_pct = visibility_pct
    scan.summary = summary_new

    try:
        if after_prompt_delete:
            competitors, competitors_by_prompt = reaggregate_competitors_after_prompt_rows_removed(
                db, scan.id, old_sm, top_n=10, exclude_prompt_ids=exclude_prompt_ids
            )
        else:
            competitors, competitors_by_prompt, competitors_by_provider, competitors_by_prompt_by_provider = extract_competitors_from_responses(
                db, scan.id, variations, top_n=10, brand_url=brand.url
            )
        summary_new = dict(scan.summary or {})
        summary_new["competitors"] = competitors
        summary_new["competitors_by_prompt"] = competitors_by_prompt
        if not after_prompt_delete:
            summary_new["competitors_by_provider"] = competitors_by_provider
            summary_new["competitors_by_prompt_by_provider"] = competitors_by_prompt_by_provider
        scan.summary = summary_new
    except Exception:
        logger.exception("Competidores post-recompute falló scan %s", scan.id)

    if not after_prompt_delete:
        scan.sources_analysis_cache = None
        flag_modified(scan, "sources_analysis_cache")
        from app.dashboard.panel_cache import invalidate_panel_cache

        invalidate_panel_cache(scan)
        flag_modified(scan, "panel_cache")

    if after_prompt_delete:
        return

    try:
        load_or_build_sources_panel(db, brand, scan, list_only=True)
    except Exception as e:
        logger.warning("Precarga fuentes post-recompute scan %s: %s", scan.id, e, exc_info=True)

    try:
        from app.dashboard.source_actionability import merge_actionable_source_checks_into_scan_geo

        merge_actionable_source_checks_into_scan_geo(db, scan, brand, variations)
        db.flush()
    except Exception as e:
        logger.warning("Fusión GEO por fuentes (recompute) falló scan %s: %s", scan.id, e)

    try:
        from app.dashboard.ahrefs_client import persist_scan_summary_competitor_domain_ratings

        db.refresh(brand)
        persist_scan_summary_competitor_domain_ratings(db, scan, brand)
    except Exception as e:
        logger.warning("Ahrefs post-recompute omitido scan %s: %s", scan.id, e)

    try:
        from app.dashboard.dataforseo_client import refresh_dataforseo_panel_cache_for_brand

        db.refresh(brand)
        refresh_dataforseo_panel_cache_for_brand(db, brand)
    except Exception as e:
        logger.warning("DataForSEO post-recompute omitido scan %s: %s", scan.id, e)


def append_prompt_background_task(
    scan_id: str,
    prompt_id: str,
    user_email: Optional[str],
    *,
    slot_reuse: str = "new",
    admin_excluded_prev_text: Optional[str] = None,
) -> None:
    append_prompts_background_task(
        scan_id,
        [
            {
                "prompt_id": prompt_id,
                "slot_reuse": slot_reuse,
                "admin_excluded_prev_text": admin_excluded_prev_text,
            }
        ],
        user_email,
        light_aggregate=False,
    )


def append_prompts_background_task(
    scan_id: str,
    jobs: List[dict],
    user_email: Optional[str],
    *,
    light_aggregate: bool = True,
) -> None:
    """jobs: list of {prompt_id, slot_reuse, admin_excluded_prev_text?} en orden de creación."""
    db = SessionLocal()
    notify_email: Optional[str] = None
    brand_id_for_busy: Optional[str] = None
    jobs = jobs or []
    prompt_ids = [str(j.get("prompt_id") or "").strip() for j in jobs if j.get("prompt_id")]
    try:
        scan0 = db.query(Scan).filter(Scan.id == scan_id).first()
        if not scan0:
            return
        brand_id_for_busy = scan0.brand_id
        set_brand_append_busy(brand_id_for_busy, True)
        notify_email = _notify_email_for_scan(db, scan_id) or (user_email or "").strip() or None
        with scan_cost_tracking(scan_id):
            try:
                scan = execute_append_prompts_to_completed_scan(
                    db, scan_id, prompt_ids, light_aggregate=light_aggregate
                )
                db.refresh(scan)
                b = db.query(Brand).options(joinedload(Brand.variations)).filter(Brand.id == scan.brand_id).first()
                record_audit_event(
                    category="scan",
                    action="scan.append_prompt_completed",
                    subject_user_id=b.user_id if b else None,
                    resource_type="scan",
                    resource_id=scan.id,
                    detail={
                        "prompt_ids": prompt_ids,
                        "count": len(prompt_ids),
                        "brand_id": scan.brand_id,
                    },
                )
                if notify_email:
                    try:
                        from app.auth.email_resend import send_scan_ready_email

                        app_url = get_app_url()
                        mail_kw = _email_metrics_for_scan(scan, b) if b else {}
                        set_name = _scan_prompt_set_name(scan)
                        send_scan_ready_email(
                            notify_email,
                            success=True,
                            visibility_pct=scan.visibility_pct,
                            dashboard_url=_scan_ready_page_url(app_url, "/prompts", set_name),
                            prompt_set=set_name,
                            **mail_kw,
                        )
                    except Exception as e:
                        logger.warning("Email post-append-prompt: %s", e)
            finally:
                persist_scan_api_costs(db, scan_id, additive=True)
    except CloroPoolTimeout as e:
        logger.warning("Append prompts scan %s: timeout Cloro: %s", scan_id, e)
        try:
            db.rollback()
        except Exception:
            pass
        rollback_failed_append_prompts_reversed(scan_id, jobs)
        if notify_email:
            try:
                from app.auth.email_resend import send_scan_ready_email

                app_url = get_app_url()
                set_name = _scan_prompt_set_for_id(db, scan_id)
                send_scan_ready_email(
                    notify_email,
                    success=False,
                    error_message=str(e),
                    dashboard_url=_scan_ready_page_url(app_url, "/prompts", set_name),
                    prompt_set=set_name,
                )
            except Exception as mail_err:
                logger.warning("Email fallo append: %s", mail_err)
    except Exception as e:
        logger.exception("Fallo append_prompts_background_task %s: %s", scan_id, e)
        try:
            db.rollback()
        except Exception:
            pass
        rollback_failed_append_prompts_reversed(scan_id, jobs)
        if notify_email:
            try:
                from app.auth.email_resend import send_scan_ready_email

                app_url = get_app_url()
                set_name = _scan_prompt_set_for_id(db, scan_id)
                send_scan_ready_email(
                    notify_email,
                    success=False,
                    error_message=str(e),
                    dashboard_url=_scan_ready_page_url(app_url, "/prompts", set_name),
                    prompt_set=set_name,
                )
            except Exception as mail_err:
                logger.warning("Email fallo append: %s", mail_err)
    finally:
        if brand_id_for_busy:
            set_brand_append_busy(brand_id_for_busy, False)
        db.close()
        try:
            from app.dashboard.scan_queue import schedule_queue_wakeup_if_stalled, try_start_next_queued_scan

            try_start_next_queued_scan()
            schedule_queue_wakeup_if_stalled()
        except Exception:
            logger.exception("scan queue advance after append task")


def rollback_failed_append_prompts_reversed(scan_id: str, jobs: List[dict]) -> None:
    """
    Revoca uno o más appends fallidos (jobs en orden de creación; se revierte al revés).
    Cada job: {prompt_id, slot_reuse, admin_excluded_prev_text?}
    """
    if not jobs:
        return
    db2 = SessionLocal()
    try:
        scan = db2.query(Scan).filter(Scan.id == scan_id).first()
        for job in reversed(jobs):
            prompt_id = str(job.get("prompt_id") or "").strip()
            if not prompt_id:
                continue
            slot_reuse = job.get("slot_reuse") or "new"
            admin_excluded_prev_text = job.get("admin_excluded_prev_text")
            p = db2.query(AnalysisPrompt).filter(AnalysisPrompt.id == prompt_id).first()
            for sr in (
                db2.query(ScanResult)
                .filter(ScanResult.scan_id == scan_id, ScanResult.prompt_id == prompt_id)
                .all()
            ):
                db2.delete(sr)
            if p and slot_reuse == "empty":
                p.text = ""
                db2.add(p)
            elif p and slot_reuse == "admin_excluded":
                p.text = (admin_excluded_prev_text if admin_excluded_prev_text is not None else "") or ""
                p.included_in_scan = False
                db2.add(p)
            elif p:
                db2.delete(p)
        db2.commit()

        brand = (
            db2.query(Brand)
            .options(joinedload(Brand.variations))
            .filter(Brand.id == scan.brand_id)
            .first()
            if scan
            else None
        )
        if scan and brand:
            try:
                from app.dashboard.prompt_sets import prompt_set_of

                snap = analysis_prompt_snapshot_from_brand(
                    db2, brand, prompt_set=prompt_set_of(scan)
                )
                scan.analysis_prompt_text_at_scan = snap
                flag_modified(scan, "analysis_prompt_text_at_scan")
                db2.add(scan)
                db2.commit()
            except Exception:
                logger.exception("analysis_prompt_text_at_scan tras rollback append")
            variations = [v.variation for v in brand.variations]
            vp, sm = compute_visibility(db2, scan_id)
            sm = dict(sm or {})
            old = dict(scan.summary or {}) if isinstance(scan.summary, dict) else {}
            col = (getattr(scan, "brand_url_at_scan", None) or "").strip()
            sm["brand_url"] = col or (brand.url or "").strip()
            if old.get("brand_display_name_ai"):
                sm["brand_display_name_ai"] = old["brand_display_name_ai"]
            scan.visibility_pct = vp
            scan.summary = sm
            try:
                comp, comp_bp, comp_by_p, comp_bp_by_p = extract_competitors_from_responses(
                    db2, scan_id, variations, top_n=10, brand_url=brand.url
                )
                sm2 = dict(scan.summary or {})
                sm2["competitors"] = comp
                sm2["competitors_by_prompt"] = comp_bp
                sm2["competitors_by_provider"] = comp_by_p
                sm2["competitors_by_prompt_by_provider"] = comp_bp_by_p
                scan.summary = sm2
            except Exception:
                logger.exception("competitors recompute after append rollback")
            scan.sources_analysis_cache = None
            flag_modified(scan, "sources_analysis_cache")
            from app.dashboard.panel_cache import invalidate_panel_cache

            invalidate_panel_cache(scan)
            flag_modified(scan, "panel_cache")
            db2.commit()
            try:
                load_or_build_sources_panel(db2, brand, scan, list_only=True)
                db2.commit()
            except Exception:
                logger.exception("sources rebuild after append rollback")
    except Exception:
        logger.exception("rollback_failed_append_prompts_reversed")
        try:
            db2.rollback()
        except Exception:
            pass
    finally:
        db2.close()


def rollback_failed_append_and_recompute_scan(
    scan_id: str,
    prompt_id: str,
    *,
    slot_reuse: str = "new",
    admin_excluded_prev_text: Optional[str] = None,
) -> None:
    """
    Revoca un append fallido: borra resultados de ese prompt en el scan.
    slot_reuse: "new" → borrar fila creada por INSERT; "empty" → limpiar texto de fila vacía reutilizada;
    "admin_excluded" → restaurar texto y desmarcar inclusión (plan Admin).
    """
    rollback_failed_append_prompts_reversed(
        scan_id,
        [
            {
                "prompt_id": prompt_id,
                "slot_reuse": slot_reuse,
                "admin_excluded_prev_text": admin_excluded_prev_text,
            }
        ],
    )


def run_scan(db: Session, brand_id: str) -> Scan:
    """Crea un scan y lo ejecuta en la misma petición (compatibilidad)."""
    brand = db.query(Brand).filter(Brand.id == brand_id).first()
    if not brand:
        raise ValueError("Brand not found")
    now = datetime.now(timezone.utc)
    from app.dashboard.prompt_sets import PROMPT_SET_PRIMARY

    scan = Scan(
        brand_id=brand.id,
        brand_url_at_scan=(brand.url or "").strip() or None,
        analysis_prompt_text_at_scan=analysis_prompt_snapshot_from_brand(
            db, brand, prompt_set=PROMPT_SET_PRIMARY
        ),
        execution_status="running",
        run_started_at=now,
        prompt_set=PROMPT_SET_PRIMARY,
    )
    db.add(scan)
    db.commit()
    db.refresh(scan)
    return execute_scan_for_scan_id(db, scan.id)


_STALE_SCAN_MESSAGE = (
    "Este análisis quedó a medias y el sistema lo cerró solo: suele ocurrir tras un reinicio o "
    "deploy del servidor, si el proceso se interrumpió, o si llevaba demasiado tiempo sin "
    "completarse. No siempre es por falta de memoria. Ejecutá un análisis nuevo."
)

QUEUE_CANCELLED_BY_ADMIN = "Análisis quitado de la cola (admin)."

BLOCKING_CANCELLED_BY_ADMIN = (
    "Análisis detenido manualmente por un administrador (panel Actividad · cola global). "
    "Si el servidor seguía llamando a los modelos, esos resultados no se guardaron."
)


def _is_admin_cancel_message(message: str) -> bool:
    m = (message or "").strip()
    return m in (QUEUE_CANCELLED_BY_ADMIN, BLOCKING_CANCELLED_BY_ADMIN)


def abandon_stale_blocking_scans_global(
    db: Session,
    *,
    max_age_minutes: Optional[int] = None,
) -> int:
    """
    Igual que abandon_stale_in_progress_scans_for_brand pero para todas las marcas.
    Libera la cola global cuando un scan quedó running/finalizing sin worker (OOM, deploy, hilo muerto).

    max_age_minutes: si se indica, running y finalizing usan el mismo umbral (p. ej. reconciliación automática de cola).
    """
    if max_age_minutes is not None:
        minutes = max(10, min(24 * 60, int(max_age_minutes)))
        min_f = minutes
    else:
        minutes = _stale_abandon_running_minutes_effective()
        min_f = _stale_abandon_finalizing_minutes_effective()
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    cutoff_finalizing = datetime.now(timezone.utc) - timedelta(minutes=min_f)
    stale_clause = or_(
        and_(
            Scan.execution_status == "running",
            or_(
                and_(Scan.run_started_at.isnot(None), Scan.run_started_at < cutoff),
                and_(Scan.run_started_at.is_(None), Scan.started_at < cutoff),
            ),
        ),
        and_(
            Scan.execution_status == "finalizing",
            or_(
                and_(Scan.run_started_at.isnot(None), Scan.run_started_at < cutoff_finalizing),
                and_(Scan.run_started_at.is_(None), Scan.started_at < cutoff_finalizing),
            ),
        ),
        and_(Scan.execution_status.is_(None), Scan.started_at < cutoff),
    )
    rows = (
        db.query(Scan.id, Scan.started_at, Scan.brand_id)
        .filter(Scan.finished_at.is_(None), stale_clause)
        .all()
    )
    n = 0
    for sid, started_at, bid in rows:
        logger.warning(
            "Scan colgado abandonado (cola global): scan_id=%s brand_id=%s started_at=%s",
            sid,
            bid,
            started_at,
        )
        mark_scan_failed(db, sid, _STALE_SCAN_MESSAGE)
        n += 1
    return n


def abandon_stale_in_progress_scans_for_brand(db: Session, brand_id: str) -> None:
    """
    Scans con finished_at NULL pero started_at muy antiguo = el worker murió sin marcar fallo (OOM, deploy, etc.).
    Umbrales efectivos: ver _stale_abandon_running_minutes_effective y _stale_abandon_finalizing_minutes_effective
    (coherentes con el tope admin SCAN_MAX_RUNTIME_MINUTES_ADMIN).
    """
    minutes = _stale_abandon_running_minutes_effective()
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    min_f = _stale_abandon_finalizing_minutes_effective()
    cutoff_finalizing = datetime.now(timezone.utc) - timedelta(minutes=min_f)
    stale = (
        db.query(Scan.id, Scan.started_at)
        .filter(
            Scan.brand_id == brand_id,
            Scan.finished_at.is_(None),
            or_(
                and_(
                    Scan.execution_status == "running",
                    or_(
                        and_(Scan.run_started_at.isnot(None), Scan.run_started_at < cutoff),
                        and_(Scan.run_started_at.is_(None), Scan.started_at < cutoff),
                    ),
                ),
                and_(
                    Scan.execution_status == "finalizing",
                    or_(
                        and_(Scan.run_started_at.isnot(None), Scan.run_started_at < cutoff_finalizing),
                        and_(Scan.run_started_at.is_(None), Scan.started_at < cutoff_finalizing),
                    ),
                ),
                and_(Scan.execution_status.is_(None), Scan.started_at < cutoff),
            ),
        )
        .all()
    )
    for row in stale:
        sid = row[0]
        logger.warning(
            "Scan colgado abandonado (sin finished_at): scan_id=%s brand_id=%s started_at=%s",
            sid,
            brand_id,
            row[1],
        )
        mark_scan_failed(db, sid, _STALE_SCAN_MESSAGE)


def _scan_prompt_set_name(scan: Optional[Scan]) -> str:
    from app.dashboard.prompt_sets import prompt_set_of

    return prompt_set_of(scan) if scan is not None else "primary"


def _scan_prompt_set_for_id(db: Session, scan_id: str) -> str:
    scan = db.query(Scan).filter(Scan.id == scan_id).first()
    return _scan_prompt_set_name(scan)


def _scan_ready_page_url(app_url: str, path: str, prompt_set: str) -> str:
    url = f"{app_url}{path}"
    if prompt_set == "secondary":
        return f"{url}?prompt_set=secondary"
    return url


def _prompt_rows_for_first_analysis_email(db: Session, scan: Scan) -> list:
    """Texto y visibilidad de cada prompt del scan (misma agregación que el panel)."""
    from collections import defaultdict

    from app.dashboard.routes import _aggregate_prompt_visibility_from_scan_results

    results = db.query(ScanResult).filter(ScanResult.scan_id == scan.id).all()
    by_prompt: dict = defaultdict(list)
    for row in results:
        if row.prompt_id:
            by_prompt[row.prompt_id].append(row)
    if not by_prompt:
        snap = (getattr(scan, "analysis_prompt_text_at_scan", None) or "").strip()
        return [{"text": part.strip(), "visibility_pct": None} for part in snap.split("||") if part.strip()]

    prompts = (
        db.query(AnalysisPrompt)
        .filter(AnalysisPrompt.id.in_(list(by_prompt.keys())))
        .order_by(AnalysisPrompt.order.asc(), AnalysisPrompt.id.asc())
        .all()
    )
    by_id = {prompt.id: prompt for prompt in prompts}
    ordered_ids = [prompt.id for prompt in prompts]
    for prompt_id in by_prompt:
        if prompt_id not in by_id:
            ordered_ids.append(prompt_id)
    rows = []
    for prompt_id in ordered_ids:
        prompt = by_id.get(prompt_id)
        text = ((prompt.text if prompt else "") or "").strip() or "—"
        visibility = _aggregate_prompt_visibility_from_scan_results(by_prompt[prompt_id]).get("visibility_pct")
        rows.append({"text": text, "visibility_pct": visibility})
    return rows


def _email_metrics_for_scan(scan: Scan, brand: Brand) -> dict:
    """Campos extra para el email post-análisis (prompts, apariciones, auditoría GEO)."""
    sm = scan.summary if isinstance(scan.summary, dict) else {}
    tp, tq, mc = sm.get("total_prompts"), sm.get("total_queries"), sm.get("mentions_count")
    overall = None
    geo = getattr(scan, "geo_recommendations_cache", None)
    if isinstance(geo, dict):
        au = geo.get("audit_summary")
        if isinstance(au, dict) and au.get("overall") is not None:
            try:
                overall = int(round(float(au["overall"])))
            except (TypeError, ValueError):
                overall = None

    def _int_or_none(v):
        if v is None:
            return None
        try:
            i = int(v)
            return i if i >= 0 else None
        except (TypeError, ValueError):
            return None

    return {
        "brand_name": _primary_brand_name(brand),
        "total_prompts": _int_or_none(tp),
        "total_queries": _int_or_none(tq),
        "mentions_count": _int_or_none(mc),
        "audit_overall": overall,
    }


def _notify_email_for_scan(db: Session, scan_id: str) -> Optional[str]:
    """
    Email del dueño de la marca asociada al scan.
    Misma fuente para análisis manual (POST /dashboard/run) y automático (cron / cola global).
    """
    row = (
        db.query(User.email)
        .join(Brand, Brand.user_id == User.id)
        .join(Scan, Scan.brand_id == Brand.id)
        .filter(Scan.id == scan_id)
        .first()
    )
    if not row:
        return None
    em = (row[0] or "").strip()
    return em or None


def mark_scan_failed(db: Session, scan_id: str, message: str) -> None:
    scan = db.query(Scan).filter(Scan.id == scan_id).first()
    if not scan:
        return
    brand = db.query(Brand).filter(Brand.id == scan.brand_id).first()
    scan.execution_status = "failed"
    scan.finished_at = datetime.now(timezone.utc)
    col = (getattr(scan, "brand_url_at_scan", None) or "").strip()
    snap_url = col or (((brand.url or "").strip()) if brand else "")
    prev = dict(scan.summary or {}) if isinstance(scan.summary, dict) else {}
    scan.summary = {
        **prev,
        "error": (message or "")[:2000],
        "brand_url": snap_url,
        "admin_cancelled": _is_admin_cancel_message(message),
    }
    db.commit()
    uid = brand.user_id if brand else None
    record_audit_event(
        category="scan",
        action="scan.failed",
        subject_user_id=uid,
        resource_type="scan",
        resource_id=scan_id,
        detail={"error": (message or "")[:500]},
    )


def _retry_scan_once_after_failure(scan_id: str, error_message: str) -> bool:
    """
    Reintenta una sola vez el mismo scan (mismo id), sin validar plan.
    Devuelve True si terminó en completed.
    """
    db = SessionLocal()
    try:
        scan = db.query(Scan).filter(Scan.id == scan_id).first()
        if not scan:
            return False
        sm = dict(scan.summary or {}) if isinstance(scan.summary, dict) else {}
        if sm.get("admin_cancelled"):
            return False
        if sm.get("auto_retry_attempted"):
            return False
        sm["auto_retry_attempted"] = True
        sm["auto_retry_error"] = (error_message or "")[:500]
        scan.summary = sm
        flag_modified(scan, "summary")

        # Limpieza defensiva por si hubo persistencia parcial antes del error.
        result_ids = [rid for (rid,) in db.query(ScanResult.id).filter(ScanResult.scan_id == scan_id).all()]
        if result_ids:
            db.query(RawResponse).filter(RawResponse.scan_result_id.in_(result_ids)).delete(
                synchronize_session=False
            )
            db.query(ScanResult).filter(ScanResult.id.in_(result_ids)).delete(synchronize_session=False)

        scan.visibility_pct = None
        scan.sources_analysis_cache = None
        from app.dashboard.panel_cache import invalidate_panel_cache

        invalidate_panel_cache(scan)
        flag_modified(scan, "panel_cache")
        scan.finished_at = None
        scan.execution_status = "running"
        db.commit()

        with scan_cost_tracking(scan_id):
            try:
                execute_scan_for_scan_id(db, scan_id)
            finally:
                persist_scan_api_costs(db, scan_id, additive=False)
        db.refresh(scan)
        return getattr(scan, "execution_status", None) == "completed"
    except Exception:
        logger.exception("Scan %s: falló el reintento automático", scan_id)
        try:
            db.rollback()
        except Exception:
            pass
        return False
    finally:
        db.close()


def run_scan_background_task(scan_id: str, user_email: Optional[str]) -> None:
    db = SessionLocal()
    notify_email: Optional[str] = None
    try:
        scan0 = db.query(Scan).filter(Scan.id == scan_id).first()
        if not scan0 or scan0.execution_status != "running":
            logger.warning(
                "run_scan_background_task omitido scan_id=%s status=%s",
                scan_id,
                getattr(scan0, "execution_status", None),
            )
            return
        # Cola pasa user_email al encolar; re-leer desde BD asegura aviso también para cron y edge cases.
        notify_email = _notify_email_for_scan(db, scan_id) or (user_email or "").strip() or None
        if not notify_email:
            logger.warning(
                "Scan %s: sin email de notificación (dueño de marca); no se enviará correo al terminar",
                scan_id[:8],
            )
        with scan_cost_tracking(scan_id):
            try:
                scan = execute_scan_for_scan_id(db, scan_id)
                db.refresh(scan)
                if getattr(scan, "execution_status", None) == "failed":
                    logger.info(
                        "Scan %s quedó en failed (cancelación admin u otro); no se envía mail de éxito.",
                        scan_id,
                    )
                    return
                b = db.query(Brand).options(joinedload(Brand.variations)).filter(Brand.id == scan.brand_id).first()
                record_audit_event(
                    category="scan",
                    action="scan.completed",
                    subject_user_id=b.user_id if b else None,
                    resource_type="scan",
                    resource_id=scan.id,
                    detail={
                        "visibility_pct": scan.visibility_pct,
                        "brand_id": scan.brand_id,
                    },
                )
                if notify_email:
                    try:
                        from app.auth.email_resend import send_scan_ready_email

                        app_url = get_app_url()
                        mail_kw = _email_metrics_for_scan(scan, b) if b else {}
                        set_name = _scan_prompt_set_name(scan)
                        send_scan_ready_email(
                            notify_email,
                            success=True,
                            visibility_pct=scan.visibility_pct,
                            dashboard_url=_scan_ready_page_url(app_url, "/dashboard", set_name),
                            prompt_set=set_name,
                            **mail_kw,
                        )
                    except Exception as e:
                        logger.warning("No se pudo enviar email post-análisis: %s", e)
                if b and b.user_id:
                    try:
                        from app.auth.email_resend import notify_admin_first_analysis_whatsapp

                        owner = db.query(User).filter(User.id == b.user_id).first()
                        if owner and (owner.phone or "").strip() and not owner.phone_whatsapp_notify_sent_at:
                            from app.auth.signup_source import (
                                first_auth_action_by_user,
                                signup_source_payload,
                            )

                            signup_src = signup_source_payload(
                                owner,
                                first_auth_action=first_auth_action_by_user(db, [owner.id]).get(owner.id),
                            )
                            try:
                                prompt_rows = _prompt_rows_for_first_analysis_email(db, scan)
                            except Exception:
                                logger.warning(
                                    "Scan %s: no se pudieron armar prompts para el aviso de primer análisis",
                                    scan_id,
                                    exc_info=True,
                                )
                                prompt_rows = []
                            notify_admin_first_analysis_whatsapp(
                                user_email=notify_email or owner.email,
                                user_name=owner.name,
                                phone_e164=owner.phone,
                                brand_name=_primary_brand_name(b),
                                brand_url=(b.url or "").strip(),
                                scan_id=scan.id,
                                visibility_pct=scan.visibility_pct,
                                signup_channel=signup_src.get("signup_channel"),
                                signup_utm_source=signup_src.get("signup_utm_source"),
                                prompt_rows=prompt_rows,
                            )
                            owner.phone_whatsapp_notify_sent_at = datetime.now(timezone.utc)
                            db.commit()
                    except Exception as e:
                        logger.warning("No se pudo enviar aviso WhatsApp primer análisis: %s", e)
            finally:
                persist_scan_api_costs(db, scan_id, additive=False)
    except CloroPoolTimeout as e:
        logger.warning("Scan %s: tiempo máximo de análisis (Cloro): %s", scan_id, e)
        try:
            db.rollback()
        except Exception:
            pass
        if _retry_scan_once_after_failure(scan_id, str(e)):
            logger.info("Scan %s: reintento automático completado OK tras timeout", scan_id)
            return
        db2 = SessionLocal()
        try:
            mark_scan_failed(db2, scan_id, str(e))
        finally:
            db2.close()
        if notify_email:
            try:
                from app.auth.email_resend import send_scan_ready_email

                app_url = get_app_url()
                set_name = _scan_prompt_set_for_id(db, scan_id)
                send_scan_ready_email(
                    notify_email,
                    success=False,
                    error_message=str(e),
                    dashboard_url=_scan_ready_page_url(app_url, "/dashboard", set_name),
                    prompt_set=set_name,
                )
            except Exception as mail_err:
                logger.warning("No se pudo enviar email de fallo de análisis: %s", mail_err)
    except Exception as e:
        logger.exception("Fallo scan en background %s: %s", scan_id, e)
        try:
            db.rollback()
        except Exception:
            pass
        if _retry_scan_once_after_failure(scan_id, str(e)):
            logger.info("Scan %s: reintento automático completado OK tras excepción", scan_id)
            return
        db2 = SessionLocal()
        try:
            mark_scan_failed(db2, scan_id, str(e))
        finally:
            db2.close()
        if notify_email:
            try:
                from app.auth.email_resend import send_scan_ready_email

                app_url = get_app_url()
                set_name = _scan_prompt_set_for_id(db, scan_id)
                send_scan_ready_email(
                    notify_email,
                    success=False,
                    error_message=str(e),
                    dashboard_url=_scan_ready_page_url(app_url, "/dashboard", set_name),
                    prompt_set=set_name,
                )
            except Exception as mail_err:
                logger.warning("No se pudo enviar email de fallo de análisis: %s", mail_err)
    finally:
        db.close()
        try:
            from app.dashboard.scan_queue import (
                schedule_queue_wakeup_if_stalled,
                try_start_next_queued_scan,
            )

            try_start_next_queued_scan()
            schedule_queue_wakeup_if_stalled()
        except Exception:
            logger.exception("scan queue advance after background task")
