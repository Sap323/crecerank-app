#!/usr/bin/env python3
"""
Genera HTML del mail «tu análisis terminó» sin llamar a Resend.

Uso (desde la raíz del repo):
  python3 scripts/preview_scan_ready_email.py

Opcional: misma base que en producción para el logo y enlaces:
  APP_URL=https://tu-app.com python3 scripts/preview_scan_ready_email.py

Salida: tmp/scan_ready_email_preview_success.html y ..._error.html
Abrí esos archivos en el navegador (doble clic o arrastrar a una pestaña).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:
    pass

# Default local: logo en <img> apuntará a localhost (en el navegador del mail no cargaría; para preview en Chrome sí).
os.environ.setdefault("APP_URL", "http://localhost:5173")


def main() -> None:
    from app.auth.email_resend import build_scan_ready_email

    out_dir = ROOT / "tmp"
    out_dir.mkdir(parents=True, exist_ok=True)

    subj_ok, html_ok, _ = build_scan_ready_email(
        success=True,
        visibility_pct=61.1,
        dashboard_url=f"{os.environ.get('APP_URL', 'http://localhost:5173').rstrip('/')}/dashboard",
        brand_name="Mi marca",
        total_prompts=12,
        total_queries=108,
        mentions_count=66,
        audit_overall=72,
    )
    p_ok = out_dir / "scan_ready_email_preview_success.html"
    p_ok.write_text(html_ok, encoding="utf-8")

    subj_err, html_err, _ = build_scan_ready_email(
        success=False,
        error_message="Tiempo máximo de análisis (Cloro) agotado.",
        dashboard_url=f"{os.environ.get('APP_URL', 'http://localhost:5173').rstrip('/')}/dashboard",
    )
    p_err = out_dir / "scan_ready_email_preview_error.html"
    p_err.write_text(html_err, encoding="utf-8")

    print("Listo. Abrí en el navegador:")
    print(f"  Éxito ({subj_ok}): {p_ok}")
    print(f"  Error ({subj_err}): {p_err}")


if __name__ == "__main__":
    main()
