#!/usr/bin/env python3
"""Re-piloto ES vs EN + verificación AIO. Imprime CSV y veredictos."""
from __future__ import annotations

import os
import sys
import time
from collections import Counter
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

env_path = ROOT / ".env"
if env_path.is_file():
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

from app.dashboard.admin_es_en_experiment import (  # noqa: E402
    _execute_es_en_job,
    _jobs,
    _jobs_lock,
    build_citations_csv,
    build_runs_csv,
    start_es_en_experiment_job,
)
from app.dashboard.cloro_api import _query_one  # noqa: E402


def verify_aio() -> None:
    print("\n===== VERIFICACIÓN AIO =====\n")
    probes = [
        ("qué es un CRM", "ES"),
        ("what is intermittent fasting", "US"),
        ("what is a CRM software", "US"),
    ]
    for prompt, cc in probes:
        t0 = time.time()
        res = _query_one(prompt, cc, "aioverview", timeout=120)
        elapsed = round(time.time() - t0, 1)
        shown = res.get("aioverview_shown")
        n_src = len(res.get("sources") or [])
        print(
            f"[{cc}] {prompt!r} → success={res.get('success')} "
            f"aioverview_shown={shown} sources={n_src} "
            f"error={res.get('error')!r} text_len={len(res.get('text') or '')} "
            f"elapsed={elapsed}s completed_at={res.get('completed_at')}"
        )


def run_pilot() -> int:
    prompts_es = "mejores dentistas en madrid"
    prompts_en = "best dentist in madrid"
    providers = ["chatgpt", "aioverview", "gemini", "perplexity"]
    with patch("app.dashboard.admin_es_en_experiment._spawn_worker"):
        job = start_es_en_experiment_job(
            prompts_es,
            prompts_en,
            providers,
            3,
            "piloto-rerun-ajustes",
        )
    job_id = job["job_id"]
    print(f"\n===== PILOTO job_id={job_id} tasks={job['task_count']} =====\n")
    t0 = time.time()
    with _jobs_lock:
        j = _jobs[job_id]
        j["status"] = "running"
        j["started_at"] = j.get("created_at")
    summary = _execute_es_en_job(job_id)
    elapsed = round(time.time() - t0, 1)
    runs = summary.get("runs") or []
    stats = summary.get("stats") or {}
    print(f"elapsed_sec={elapsed} stats={stats}")

    ts = [r.get("executed_at") for r in runs]
    print(f"unique executed_at: {len(set(ts))} / {len(ts)}")
    # Distinct to the second at least across different completions
    by_sec = Counter((t or "")[:19] for t in ts)
    print(f"distinct seconds: {len(by_sec)} (top: {by_sec.most_common(5)})")

    models = Counter(r.get("model_version") for r in runs)
    print(f"model_version values: {dict(models)}")
    empty_models = sum(1 for r in runs if not (r.get("model_version") or "").strip())
    print(f"empty model_version rows: {empty_models}")

    aio = [r for r in runs if r.get("engine") == "aioverview"]
    print(
        "aioverview:",
        [(r.get("status"), r.get("aio_shown"), r.get("citations_count")) for r in aio],
    )

    px = [r for r in runs if r.get("engine") == "perplexity"]
    print("perplexity citations_count:", [r.get("citations_count") for r in px])
    types = Counter()
    for r in px:
        for c in r.get("citations") or []:
            types[c.get("citation_type")] += 1
    print("perplexity citation_type counts:", dict(types))

    runs_csv = build_runs_csv(runs)
    cites_csv = build_citations_csv(runs)
    out_dir = ROOT / "data" / "admin_es_en_experiment_jobs" / "piloto-rerun"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "runs.csv").write_text("\ufeff" + runs_csv, encoding="utf-8")
    (out_dir / "citations.csv").write_text("\ufeff" + cites_csv, encoding="utf-8")
    print(f"\nSaved {out_dir}")
    print("\n===== runs.csv =====\n")
    print(runs_csv)
    print("\n===== citations.csv (first 40 lines) =====\n")
    print("\n".join(cites_csv.splitlines()[:40]))
    return 0


def main() -> int:
    if not (os.getenv("CLORO_API_KEY") or "").strip():
        print("CLORO_API_KEY no configurada", file=sys.stderr)
        return 1
    verify_aio()
    return run_pilot()


if __name__ == "__main__":
    raise SystemExit(main())
