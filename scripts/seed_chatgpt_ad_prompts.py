#!/usr/bin/env python3
"""Carga idempotente de uno o más CSV de prompts de anuncios."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.database import SessionLocal  # noqa: E402
from app.auth import models as auth_models  # noqa: E402,F401
from app.setup import models as setup_models  # noqa: E402,F401
from app.billing import models as billing_models  # noqa: E402,F401
from app.dashboard.chatgpt_ad_seed_prompts import load_seed_csvs  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("csv", nargs="+", type=Path)
    parser.add_argument(
        "--idioma",
        default="",
        help="Idioma para CSV legacy sin columna idioma (ej. es-MX).",
    )
    args = parser.parse_args()
    db = SessionLocal()
    try:
        print(
            json.dumps(
                load_seed_csvs(args.csv, db, default_language=args.idioma),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
