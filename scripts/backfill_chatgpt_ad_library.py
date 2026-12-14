#!/usr/bin/env python3
"""Carga raw_responses.cloro_extracts.ads en la biblioteca canónica."""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.database import SessionLocal  # noqa: E402
from app.auth import models as auth_models  # noqa: E402,F401
from app.setup import models as setup_models  # noqa: E402,F401
from app.billing import models as billing_models  # noqa: E402,F401
from app.dashboard.chatgpt_ad_library import AdIngestContext, ingest_cloro_ads  # noqa: E402


HISTORICAL_ADS_SQL = text(
    """
    SELECT
        rr.id AS raw_response_id,
        sr.scan_id AS run_id,
        sr.prompt_id,
        rr.prompt AS prompt_text,
        b.country_iso AS country,
        coalesce(s.finished_at, s.run_started_at, s.started_at) AS captured_at,
        rr.cloro_extracts->'ads' AS ads
    FROM raw_responses rr
    JOIN scan_results sr ON sr.id = rr.scan_result_id
    JOIN scans s ON s.id = sr.scan_id
    JOIN brands b ON b.id = s.brand_id
    WHERE jsonb_typeof(rr.cloro_extracts->'ads') = 'array'
      AND jsonb_array_length(rr.cloro_extracts->'ads') > 0
    ORDER BY captured_at, rr.id
    """
)


def main() -> int:
    totals: Counter[str] = Counter()
    db = SessionLocal()
    try:
        rows = db.execute(HISTORICAL_ADS_SQL).mappings().all()
        for row in rows:
            stats = ingest_cloro_ads(
                row["ads"],
                AdIngestContext(
                    prompt_text=row["prompt_text"],
                    prompt_id=row["prompt_id"],
                    country=row["country"],
                    captured_at=row["captured_at"],
                    run_id=row["run_id"],
                    source_response_id=row["raw_response_id"],
                ),
                db=db,
            )
            totals.update(stats)
        report = {"raw_responses_processed": len(rows), **dict(sorted(totals.items()))}
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
