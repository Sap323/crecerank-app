#!/usr/bin/env python3
"""
Genera HTML de los mails al vencer la prueba, sin llamar a Resend.

Uso (desde la raíz del repo):
  python3 scripts/preview_trial_winback_email.py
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
        KIND_TRIAL_ENDING,
        KIND_TRIAL_EXPIRED_D14,
        KIND_TRIAL_EXPIRED_D2,
        build_trial_winback_email,
    )

    out_dir = ROOT / "tmp"
    out_dir.mkdir(parents=True, exist_ok=True)
    jobs = (
        (KIND_TRIAL_ENDING, "Juan", None),
        (KIND_TRIAL_EXPIRED_D2, "Paula", None),
        (KIND_TRIAL_EXPIRED_D14, "Luis", "Clínica Norte"),
    )
    for kind, name, rival in jobs:
        subj, html, _ = build_trial_winback_email(kind, name=name, rival_name=rival)
        trial_dir = ROOT / "frontend" / "public" / "email" / "trial"
        if trial_dir.is_dir():
            for asset in trial_dir.iterdir():
                if asset.is_file():
                    html = html.replace(
                        f"https://app.crecerank.com/email/trial/{asset.name}",
                        asset.as_uri(),
                    )
        path = out_dir / f"trial_winback_{kind}.html"
        path.write_text(html, encoding="utf-8")
        print(f"{subj}: {path}")


if __name__ == "__main__":
    main()
