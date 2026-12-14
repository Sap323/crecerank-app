"""
Accionables de contenido que una regla fija no ve.

Jev solo lee texto que ya descargamos (home y, si existe, la página de precios).
No crawlea, no busca rankings y no escribe el texto del accionable.
Si la respuesta queda a mitad de camino, el check no se muestra.
"""
from __future__ import annotations

import logging
import os
import re
from html import unescape
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

logger = logging.getLogger(__name__)

_YES = 0.72
_NO = 0.28
_MAX_PAGE_CHARS = 8000
_MIN_HOME_CHARS = 400

_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_RE = re.compile(
    r"<(script|style|noscript|svg)\b[^>]*>.*?</\1>",
    re.I | re.DOTALL,
)
_HREF_RE = re.compile(
    r"<a\b[^>]*\bhref=[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>",
    re.I | re.DOTALL,
)
_PRICING_SEGMENT = re.compile(
    r"^(?:precios|pricing|planes|plans|tarifas|prices)$",
    re.I,
)
_PRICING_LABEL = re.compile(
    r"^(?:precios|pricing|planes|plans|tarifas|ver precios|see pricing|our pricing)$",
    re.I,
)

_QUESTIONS: Dict[str, Dict[str, Any]] = {
    "pricing_conflict": {
        "type": "noul",
        "instructions": (
            "¿HOME_TEXT y PRICING_TEXT dan cifras distintas para la misma oferta "
            "(precio, cantidad de prompts, consultas o modelos)?"
        ),
        "criteria": {
            "true": (
                "El mismo plan o la misma oferta aparece con un precio, un cupo "
                "o una cantidad de modelos distintos en cada página."
            ),
            "false": (
                "Las cifras coinciden, solo una página da cifras, "
                "o PRICING_TEXT dice que no hay página de precios."
            ),
        },
    },
    "unattributed_proof": {
        "type": "noul",
        "instructions": (
            "¿HOME_TEXT muestra un testimonio, una cita de cliente o un caso "
            "sin nombre de persona y sin nombre de empresa?"
        ),
        "criteria": {
            "true": "Hay una cita o un resultado de cliente sin persona y sin empresa.",
            "false": "Cada cita identifica persona o empresa, o no hay testimonios.",
        },
    },
    "direct_answer": {
        "type": "noul",
        "instructions": (
            "¿En la primera parte de HOME_TEXT queda dicho qué vende la empresa y a quién se lo vende?"
        ),
        "criteria": {
            "true": "Se entiende el producto y el tipo de cliente.",
            "false": "No se entiende qué vende o para quién es.",
        },
    },
}


def _visible_text(html: str, limit: int = _MAX_PAGE_CHARS) -> str:
    raw = _SCRIPT_RE.sub(" ", html or "")
    raw = _TAG_RE.sub(" ", raw)
    raw = unescape(raw)
    raw = re.sub(r"\s+", " ", raw).strip()
    return raw[: max(0, int(limit))]


def _same_site(url: str, origin: str) -> bool:
    try:
        host = (urlparse(url).hostname or "").lower().removeprefix("www.")
        origin_host = (urlparse(origin).hostname or "").lower().removeprefix("www.")
    except Exception:
        return False
    return bool(host) and host == origin_host


def _path_is_pricing(url: str) -> bool:
    path = urlparse(url).path or ""
    parts = [p for p in path.split("/") if p]
    return any(_PRICING_SEGMENT.match(p) for p in parts)


def find_pricing_page_url(home_html: str, origin: str) -> str:
    """Primera URL del mismo sitio cuyo path o ancla dice precios/pricing/planes."""
    base = (origin or "").rstrip("/") + "/"
    found_label = ""
    for href, inner in _HREF_RE.findall(home_html or ""):
        absolute = urljoin(base, href.strip())
        if not absolute.startswith(("http://", "https://")) or not _same_site(absolute, origin):
            continue
        clean = absolute.split("#", 1)[0].split("?", 1)[0]
        if _path_is_pricing(absolute):
            return clean
        label = re.sub(r"\s+", " ", _TAG_RE.sub(" ", inner)).strip()
        if not found_label and _PRICING_LABEL.match(label):
            found_label = clean
    return found_label


def _noul(answers: Dict[str, Any], key: str) -> Optional[float]:
    cell = answers.get(key)
    if not isinstance(cell, dict):
        return None
    val = cell.get("noul")
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    return float(val)


def _status(noul: Optional[float], *, fail_when_yes: bool) -> Optional[str]:
    """pass/fail solo en los extremos. A mitad de camino no hay accionable."""
    if noul is None:
        return None
    yes_at = float(os.getenv("JEV_NOUL_YES", str(_YES)))
    no_at = float(os.getenv("JEV_NOUL_NO", str(_NO)))
    if noul >= yes_at:
        return "fail" if fail_when_yes else "pass"
    if noul <= no_at:
        return "pass" if fail_when_yes else "fail"
    return None


def _row(
    id_: str,
    title: str,
    relevance: int,
    status: str,
    summary: str,
    detail: str,
) -> Dict[str, Any]:
    return {
        "id": id_,
        "title": title,
        "relevance": relevance,
        "status": status,
        "summary": summary,
        "detail": detail,
        "sources": ["html"],
        "category": "content",
    }


def _state(home_url: str, home_text: str, pricing_url: str, pricing_text: str) -> str:
    pricing_body = pricing_text or "(no hay texto de una página de precios)"
    pricing_label = pricing_url or "no encontrada"
    return (
        f"HOME_URL: {home_url}\n"
        f"HOME_TEXT:\n{home_text}\n\n"
        f"PRICING_URL: {pricing_label}\n"
        f"PRICING_TEXT:\n{pricing_body}"
    )


def build_jev_geo_checks(
    *,
    home_url: str,
    home_html: str,
    pricing_url: str = "",
    pricing_html: str = "",
) -> List[Dict[str, Any]]:
    """Checks pass/fail. Lista vacía si no hay texto, no hay API o Jev no está seguro."""
    from app.dashboard import jev_client

    home_text = _visible_text(home_html)
    if len(home_text) < _MIN_HOME_CHARS:
        return []
    if not jev_client.configured():
        logger.info("TYPESAFE_API_KEY ausente: sin accionables de contenido Jev")
        return []

    pricing_text = _visible_text(pricing_html) if pricing_html else ""
    questions = dict(_QUESTIONS)
    if len(pricing_text) < 80:
        questions = {k: v for k, v in questions.items() if k != "pricing_conflict"}

    try:
        payload = jev_client.system_one(
            _state(home_url, home_text, pricing_url, pricing_text),
            questions,
        )
    except Exception:
        logger.warning("jev geo checks failed", exc_info=True)
        return []

    answers = payload.get("answers") if isinstance(payload, dict) else {}
    if not isinstance(answers, dict):
        return []

    out: List[Dict[str, Any]] = []
    pricing_status = _status(_noul(answers, "pricing_conflict"), fail_when_yes=True)
    if pricing_status and "pricing_conflict" in questions:
        where = pricing_url or "la página de precios"
        out.append(
            _row(
                "pricing_consistency",
                "Coherencia de precios entre la home y la página de precios",
                86,
                pricing_status,
                (
                    "La home y la página de precios no dicen lo mismo sobre el precio o los límites del plan."
                    if pricing_status == "fail"
                    else "La home y la página de precios coinciden en precio y límites."
                ),
                (
                    f"Revisá que el precio, la cantidad de prompts y los modelos digan lo mismo en la home y en {where}."
                    if pricing_status == "fail"
                    else f"Texto comparado: home y {where}."
                ),
            )
        )

    proof_status = _status(_noul(answers, "unattributed_proof"), fail_when_yes=True)
    if proof_status:
        out.append(
            _row(
                "homepage_proof",
                "Testimonios de la home con cliente identificable",
                84,
                proof_status,
                (
                    "Hay un testimonio o caso en la home sin nombre de persona o de empresa."
                    if proof_status == "fail"
                    else "Los testimonios y casos de la home identifican a la persona o a la empresa."
                ),
                (
                    "Agregá el nombre del cliente y la empresa en cada cita. Una frase suelta no le sirve a la IA para citarte."
                    if proof_status == "fail"
                    else "Lectura del texto publicado en la home."
                ),
            )
        )

    answer_status = _status(_noul(answers, "direct_answer"), fail_when_yes=False)
    if answer_status:
        out.append(
            _row(
                "homepage_direct_answer",
                "Respuesta directa en la home (qué ofrece y para quién)",
                88,
                answer_status,
                (
                    "Arriba de la home no queda claro qué vende la marca ni a quién."
                    if answer_status == "fail"
                    else "Arriba de la home se entiende qué ofrece y para quién."
                ),
                (
                    "La primera pantalla tiene que decir el producto y el tipo de cliente, en una frase, sin dar vueltas."
                    if answer_status == "fail"
                    else "Lectura del texto publicado en la home."
                ),
            )
        )
    return out


def pricing_candidates(found_url: str, origin: str) -> List[str]:
    """URL detectada primero; si no hay, /precios y /pricing. Máximo dos intentos los hace el caller."""
    origin = (origin or "").rstrip("/")
    ordered: List[str] = []
    if found_url:
        ordered.append(found_url.split("#", 1)[0])
    for path in ("/precios", "/pricing"):
        cand = origin + path
        if cand not in ordered:
            ordered.append(cand)
    return ordered


def first_readable_pricing(
    candidates: List[str],
    fetch,
) -> Tuple[str, str]:
    """fetch(url) -> (status, html). Se detiene en la primera página legible. Máximo 2 pedidos."""
    for url in candidates[:2]:
        try:
            status, html = fetch(url)
        except Exception:
            logger.debug("pricing fetch failed %s", url, exc_info=True)
            continue
        if status == 200 and (html or "").strip() and len(html) > 400:
            return url, html
    return "", ""
