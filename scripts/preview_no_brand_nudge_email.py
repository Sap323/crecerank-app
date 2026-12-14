#!/usr/bin/env python3
"""
Genera HTML de los mails a cuentas sin marca, sin llamar a Resend.

Uso (desde la raíz del repo):
  python3 scripts/preview_no_brand_nudge_email.py

Salida: tmp/no_brand_nudge_never_started.html y tmp/no_brand_nudge_setup_abandoned.html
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

os.environ["APP_URL"] = "https://app.crecerank.com"


def main() -> None:
    from app.auth.email_resend import (
        KIND_NEVER_STARTED,
        KIND_SETUP_ABANDONED,
        build_no_brand_nudge_email,
    )

    out_dir = ROOT / "tmp"
    out_dir.mkdir(parents=True, exist_ok=True)
    setup = "https://app.crecerank.com/setup"
    local_icon = ROOT / "frontend" / "public" / "email" / "whatsapp.png"

    for kind, name in (
        (KIND_NEVER_STARTED, "Juan"),
        (KIND_SETUP_ABANDONED, "Paula"),
    ):
        subj, html, _ = build_no_brand_nudge_email(kind, name=name, setup_url=setup)
        if local_icon.is_file():
            html = html.replace("https://app.crecerank.com/email/whatsapp.png", local_icon.as_uri())
        path = out_dir / f"no_brand_nudge_{kind}.html"
        path.write_text(html, encoding="utf-8")
        print(f"{subj}: {path}")


if __name__ == "__main__":
    main()
