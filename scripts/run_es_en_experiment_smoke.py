#!/usr/bin/env python3
"""Smoke: 2 pares ES/EN × 2 motores × 1 rep → imprime runs.csv y citations.csv."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Cargar .env si existe
env_path = ROOT / ".env"
if env_path.is_file():
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v

from app.dashboard.admin_es_en_experiment import (  # noqa: E402
    _execute_es_en_job,
    _jobs,
    _jobs_lock,
    build_citations_csv,
    build_runs_csv,
    start_es_en_experiment_job,
)


def main() -> int:
    if not (os.getenv("CLORO_API_KEY") or "").strip():
        print("CLORO_API_KEY no configurada", file=sys.stderr)
        return 1

    prompts_es = (
        "Cuales son las mejores clinicas dentales en Madrid\n"
        "Que agencias de marketing digital recomiendas en Barcelona"
    )
    prompts_en = (
        "What are the best dental clinics in Madrid Spain\n"
        "Which digital marketing agencies do you recommend in Barcelona"
    )
    providers = ["chatgpt", "gemini"]
    # Evitar spawn + wait: arrancar job y ejecutar en este proceso
    from unittest.mock import patch

    with patch("app.dashboard.admin_es_en_experiment._spawn_worker"):
        job = start_es_en_experiment_job(
            prompts_es,
            prompts_en,
            providers,
            1,
            "smoke-es-en-2x2x1",
        )
    job_id = job["job_id"]
    print(f"job_id={job_id} task_count={job['task_count']}")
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
    print("\n===== runs.csv =====\n")
    print(build_runs_csv(runs))
    print("\n===== citations.csv =====\n")
    print(build_citations_csv(runs))
    out_dir = ROOT / "data" / "admin_es_en_experiment_jobs" / "smoke"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "runs.csv").write_text("\ufeff" + build_runs_csv(runs), encoding="utf-8")
    (out_dir / "citations.csv").write_text("\ufeff" + build_citations_csv(runs), encoding="utf-8")
    print(f"\nSaved under {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
