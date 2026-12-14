"""Sirve prompts de prueba desde el corpus. El resto sigue en Cloro."""

from __future__ import annotations

from typing import Any, Dict, List, Sequence, Tuple

from sqlalchemy.orm import Session

from app.corpus.lookup import lookup_latest_prompt
from app.corpus.textutil import periodo_label

CorpusTuple = Tuple[str, str, str, int, dict]


def corpus_fields_from_summary(summary: Any, prompt_id: str) -> Dict[str, str]:
    if not isinstance(summary, dict):
        return {}
    rows = summary.get("corpus_prompts")
    if not isinstance(rows, list):
        return {}
    for row in rows:
        if not isinstance(row, dict) or str(row.get("prompt_id")) != str(prompt_id):
            continue
        out: Dict[str, str] = {}
        if row.get("periodo"):
            out["corpus_periodo"] = str(row["periodo"])
        label = row.get("periodo_label") or (
            periodo_label(str(row["periodo"])) if row.get("periodo") else ""
        )
        if label:
            out["corpus_periodo_label"] = label
        if row.get("city"):
            out["corpus_city"] = str(row["city"])
        return out
    return {}


def tuples_from_snapshot(prompt_id: str, prompt_text: str, snapshot: dict) -> List[CorpusTuple]:
    runs = snapshot.get("runs")
    if not isinstance(runs, list) or not runs:
        return []
    out: List[CorpusTuple] = []
    for run in runs:
        if not isinstance(run, dict):
            continue
        provider = (run.get("provider") or "").strip().lower()
        if not provider:
            continue
        try:
            run_index = int(run.get("run_index") or 1)
        except (TypeError, ValueError):
            run_index = 1
        item = {
            "provider": provider,
            "prompt": prompt_text,
            "success": bool(run.get("success")),
            "text": run.get("text") or "",
            "sources": run.get("sources") if isinstance(run.get("sources"), list) else [],
            "cloro_extracts": run.get("cloro_extracts") if isinstance(run.get("cloro_extracts"), dict) else None,
            "from_corpus": True,
            "corpus_periodo": snapshot.get("periodo"),
        }
        out.append((prompt_id, prompt_text, provider, run_index, item))
    return out


def replay_for_brand(db: Session, brand, prompts: Sequence[Any]) -> Tuple[list, List[CorpusTuple], list]:
    """Devuelve prompts que siguen en vivo, tuplas del corpus y metadatos del mes."""
    from app.auth.models import User
    from app.plans import is_trial_plan_user

    live = list(prompts)
    if not prompts:
        return live, [], []
    user = db.query(User).filter(User.id == brand.user_id).first()
    if not is_trial_plan_user(user):
        return live, [], []
    country = (getattr(brand, "country_iso", None) or "").upper()
    kept = []
    tuples: List[CorpusTuple] = []
    meta = []
    for prompt in prompts:
        snapshot = lookup_latest_prompt(country, getattr(prompt, "text", "") or "")
        built = tuples_from_snapshot(prompt.id, prompt.text, snapshot or {})
        if not built:
            kept.append(prompt)
            continue
        tuples.extend(built)
        periodo = (snapshot or {}).get("periodo") or ""
        meta.append(
            {
                "prompt_id": prompt.id,
                "periodo": periodo,
                "periodo_label": (snapshot or {}).get("periodo_label") or periodo_label(periodo),
                "city": (snapshot or {}).get("city"),
                "rubro": (snapshot or {}).get("rubro"),
            }
        )
    return kept, tuples, meta
