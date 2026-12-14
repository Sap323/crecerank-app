"""
Visibility and position from scan_results.
Competitor extraction via OpenAI from raw response texts.
"""
import json
import logging
import os
import re
import threading
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse
from collections import Counter, defaultdict
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.dashboard.models import Scan, ScanResult, RawResponse
from app.dashboard.ahrefs_client import domain_from_brand_url
from app.dashboard.scan_api_costs import (
    accumulator_thread_scope,
    current_accumulator,
    record_openai_chat_response,
)

logger = logging.getLogger(__name__)

# Análisis de visibilidad en texto (menciones, categorías, competidores, nombre de marca).
# gpt-4o-mini sale de la API el 2027-01-14; reemplazo oficial: gpt-6-luna.
OPENAI_ANALYTICS_MODEL = os.getenv("OPENAI_ANALYTICS_MODEL", "gpt-6-luna").strip() or "gpt-6-luna"


def _analytics_openai_workers(n_batches: int) -> int:
    """Tandas OpenAI en paralelo (espera de red; el costo es de OpenAI, no CPU de Render)."""
    try:
        configured = max(1, min(8, int(os.getenv("OPENAI_ANALYTICS_WORKERS", "4") or "4")))
    except (TypeError, ValueError):
        configured = 4
    return max(1, min(configured, int(n_batches or 1)))


def _openai_model_id(model: Optional[str] = None) -> str:
    return (model or OPENAI_ANALYTICS_MODEL or "").strip().lower()


def openai_chat_output_limit_kwargs(limit: int = 512, model: Optional[str] = None) -> dict:
    """Límite de tokens de salida: max_completion_tokens en gpt-5/gpt-6, max_tokens en modelos previos."""
    m = _openai_model_id(model)
    if m.startswith("gpt-5") or m.startswith("gpt-6") or m.startswith("o1") or m.startswith("o3") or m.startswith("o4"):
        return {"max_completion_tokens": limit}
    return {"max_tokens": limit}


def openai_chat_sampling_kwargs(temperature: float, model: Optional[str] = None) -> dict:
    """gpt-6-luna y gpt-6-sol rechazan temperature salvo con reasoning_effort=none.

    none mantiene el comportamiento de clasificación y tareas cortas (sin tokens de razonamiento).
    """
    out: Dict[str, Any] = {"temperature": temperature}
    m = _openai_model_id(model)
    if m.startswith("gpt-6-luna") or m.startswith("gpt-6-sol"):
        out["reasoning_effort"] = "none"
    return out


def openai_chat_writing_kwargs(model: Optional[str] = None, temperature: Optional[float] = None) -> dict:
    """Redacción con gpt-6-sol: effort low y sin temperature.

    temperature en Sol solo vale con reasoning_effort=none. low da criterio de escritura
    sin el costo de medium. Luna, si se usa para escribir, sigue en none para aceptar temperature.
    """
    m = (model or "").strip().lower()
    if m.startswith("gpt-6-sol") or m.startswith("gpt-6.1-sol"):
        return {"reasoning_effort": "low"}
    out: Dict[str, Any] = {}
    if temperature is not None:
        out["temperature"] = temperature
    if m.startswith("gpt-6-luna"):
        out["reasoning_effort"] = "none"
    return out


def _normalize_competitor_domain_hostname(raw: Optional[str]) -> Optional[str]:
    """
    Host limpio para favicons y DR (sin protocolo, path, puerto ni www).
    Acepta valores como 'https://www.Ejemplo.com/path', 'ejemplo.com:443', etc.
    """
    if not raw or not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s:
        return None
    s_low = s.lower()
    if "://" in s_low or s_low.startswith("//"):
        try:
            if "://" in s:
                parsed = urlparse(s)
            elif s.startswith("//"):
                parsed = urlparse(f"https:{s}")
            else:
                parsed = urlparse(f"https://{s.split('/')[0]}")
            h = (parsed.hostname or "").strip().lower()
        except Exception:
            h = ""
        if not h:
            s = s_low.replace("https://", "").replace("http://", "").split("/")[0]
        else:
            s = h
    else:
        s = s_low.split("/")[0].split("?")[0].split("#")[0]
    s = (s.split(":")[0] or "").strip().lower()
    if not s:
        return None
    if s.startswith("www."):
        s = s[4:]
    if " " in s or len(s) > 253:
        return None
    return s or None


def _normalize_provider(p: str) -> str:
    if not p or not isinstance(p, str):
        return p if isinstance(p, str) else ""
    s = p.strip().lower()
    if s in ("ai_mode",):
        return "aimode"
    if s in ("bing_aimode", "bing-aimode", "bing_ai_mode", "bingaimode"):
        return "bingaimode"
    if s in ("google", "google_ai_overview", "ai_overview", "aio"):
        return "aioverview"
    return p.strip()


def compute_visibility(
    db: Session,
    scan_id: str,
    exclude_prompt_ids: Optional[List[str]] = None,
) -> tuple[float, dict]:
    """
    From scan_results for this scan, compute visibility_pct and summary.
    `exclude_prompt_ids` omite resultados de prompts soft-borrados.
    Returns (visibility_pct, summary_dict).
    """
    q = db.query(ScanResult).filter(ScanResult.scan_id == scan_id)
    if exclude_prompt_ids:
        q = q.filter(~ScanResult.prompt_id.in_(list(exclude_prompt_ids)))
    results = q.all()
    if not results:
        return 0.0, {}
    total = len(results)
    mentioned = sum(1 for r in results if r.brand_mentioned)
    positions = [r.position for r in results if r.brand_mentioned and r.position is not None]
    avg_position = sum(positions) / len(positions) if positions else None
    visibility_pct = round(100.0 * mentioned / total, 1) if total else 0.0

    by_provider = {}
    for r in results:
        p = _normalize_provider(r.provider)
        if p not in by_provider:
            by_provider[p] = {"total": 0, "mentioned": 0}
        by_provider[p]["total"] += 1
        if r.brand_mentioned:
            by_provider[p]["mentioned"] += 1

    prompt_ids = list({r.prompt_id for r in results})
    prompts_with_mention = 0
    for pid in prompt_ids:
        subset = [r for r in results if r.prompt_id == pid]
        if any(r.brand_mentioned for r in subset):
            prompts_with_mention += 1

    summary = {
        "total_queries": total,
        "mentions_count": mentioned,
        "prompts_with_mention": prompts_with_mention,
        "total_prompts": len(prompt_ids),
        "avg_position": round(avg_position, 1) if avg_position is not None else None,
        "by_provider": by_provider,
    }
    return visibility_pct, summary


def _coerce_mentioned_bool(val) -> bool:
    """
    Interpreta el campo mentioned devuelto por el modelo (JSON boolean, strings en varios idiomas/capitalización).
    """
    if val is True:
        return True
    if val is False or val is None:
        return False
    s = str(val).strip().lower()
    # Inglés / español / valores numéricos que a veces devuelve el modelo
    if s in (
        "true",
        "t",
        "yes",
        "y",
        "1",
        "sí",
        "si",
        "s",
        "verdadero",
        "ok",
        "correcto",
    ):
        return True
    if s in ("false", "f", "no", "n", "0", "falso", "incorrecto"):
        return False
    return False


def _coerce_position_value(val) -> Optional[int]:
    """Entero 1-based o None; descarta boolean y valores inválidos."""
    if val is None or isinstance(val, bool):
        return None
    try:
        x = int(float(val))
    except (TypeError, ValueError):
        return None
    return x if x >= 1 else None


def _strip_urls_and_embedded_assets(raw: str, *, keep_bare_domains: bool = False) -> str:
    """
    Quita URLs, data URIs e imágenes markdown antes de buscar la marca en el texto.
    Evita falsos positivos (p. ej. https://malloy-law.com citado sin nombrar la firma,
    o base64 en ![...](data:...) que por casualidad contiene subcadenas de la variación).
    Los enlaces markdown [texto](url) se eliminan por completo para la verificación de marca:
    si la marca solo aparece como texto de ancla en una cita (no en la respuesta en prosa),
    no debe contar como mención (evita visibilidad 100% falsos).
    """
    if not raw:
        return ""
    t = raw
    # Imágenes markdown (suele incluir base64 enorme)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", t, flags=re.IGNORECASE)
    # Enlaces markdown: quitar ancla + URL (no conservar el texto del ancla para matching de marca)
    t = re.sub(r"\[[^\]]*\]\([^)]+\)", " ", t)
    # URLs http(s) y www
    t = re.sub(r"https?://[^\s\]\)>'\"]+", " ", t, flags=re.IGNORECASE)
    t = re.sub(r"\bwww\.[^\s\]\)>'\"]+", " ", t, flags=re.IGNORECASE)
    # data:... (restos fuera de markdown)
    t = re.sub(r"\bdata:\S+", " ", t, flags=re.IGNORECASE)
    # Dominios desnudos (p. ej. malloy-law.com). Se quitan en el match literal para no
    # contar un host citado. La segunda lectura (Jev) puede conservarlos: a veces el
    # modelo nombra a la marca con el dominio, como en un AI Overview.
    if not keep_bare_domains:
        t = re.sub(
            r"(?i)\b[a-z0-9][a-z0-9.-]{0,251}\.(?:com|net|org|io|law|gov|edu|co|uk|uy|ai|app|info|biz)(?:/[^\s\]\)>'\"]*)?\b",
            " ",
            t,
        )
    # Correos (host con nombre de marca sin mención en prosa)
    t = re.sub(r"(?i)\b[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}\b", " ", t)
    # Bloques base64 largos (Overview a veces incrusta datos en texto): pueden crear subcadenas alfanuméricas falsas.
    t = re.sub(r"[A-Za-z0-9+/]{140,}={0,2}", " ", t)
    return t


def _detach_inline_citation_markers(t: str) -> str:
    """
    Gemini / AI Overview pegan citas al nombre de marca (+1Ranker Studio).
    Sin separar, el límite de palabra falla (…1ranker…) y brand_mentioned queda en false.
    """
    if not t:
        return ""
    s = t
    s = re.sub(r"([.!?…])(\+\d{1,4})", r"\1 \2", s)
    s = re.sub(r"(\+\d{1,4})(?=[A-Za-zÀ-ÿ\u00C0-\u024F])", r"\1 ", s)
    return s


def _text_for_brand_literal_scan(raw: str, *, keep_bare_domains: bool = False) -> str:
    """Texto normalizado solo para verificación literal de marca (sin ruido de URLs/embeds)."""
    stripped = _strip_urls_and_embedded_assets(raw or "", keep_bare_domains=keep_bare_domains)
    stripped = _detach_inline_citation_markers(stripped)
    return _normalize_for_brand_match(stripped)


def _strip_diacritics(s: str) -> str:
    """á/ñ/ü → a/n/u. La variación y el texto se comparan sin tildes."""
    folded = unicodedata.normalize("NFKD", s or "")
    return "".join(ch for ch in folded if unicodedata.category(ch) != "Mn")


def _normalize_for_brand_match(s: str) -> str:
    """NFKC + minúsculas + sin tildes; espacios unicode y saltos → espacio simple."""
    t = _strip_diacritics(unicodedata.normalize("NFKC", (s or "").lower()))
    t = re.sub(
        r"[\u00a0\u1680\u2000-\u200b\u202f\u205f\u3000]",
        " ",
        t,
    )
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _regex_word_match(norm_text: str, token: str) -> bool:
    """Coincidencia de token como palabra completa; también marca pegada (creceranken…)."""
    if not token or len(token) < 2:
        return False
    strict = r"(?<![a-z0-9])" + re.escape(token) + r"(?![a-z0-9])"
    if re.search(strict, norm_text, flags=re.IGNORECASE):
        return True
    # Gemini a veces pega la palabra siguiente (CreceRankEn → creceranken).
    if len(token) >= 5:
        glued = r"(?<![a-z0-9])" + re.escape(token) + r"(?=[a-z]{2,})"
        return bool(re.search(glued, norm_text, flags=re.IGNORECASE))
    return False


def _variation_phrase_for_match(raw_variation: str) -> str:
    """Alias largos «Marca X - descripción…» → solo el nombre principal antes del guión."""
    s = (raw_variation or "").strip()
    if not s:
        return ""
    parts = re.split(r"\s[-–|]\s+", s, maxsplit=1)
    return (parts[0] or "").strip()


def variation_literal_match_in_text(text: str, raw_variation: str) -> bool:
    """Misma regla que brand_mentioned / recálculo; para indicadores por variación en la API."""
    phrase = _variation_phrase_for_match(raw_variation)
    if len(phrase) < 2:
        return False
    norm = _text_for_brand_literal_scan(text or "")
    return _variation_matches_in_normalized_text(norm, phrase)


def variation_literal_hits_for_text(text: str, variations: List[str]) -> List[bool]:
    """Un bool por variación, mismo orden que la lista recibida."""
    return [variation_literal_match_in_text(text, v) for v in (variations or [])]


def _variation_matches_in_normalized_text(norm_text: str, raw_variation: str) -> bool:
    """
    Coincidencia de marca sobre texto ya normalizado (_normalize_for_brand_match).

    - Una sola palabra: debe aparecer como palabra completa (límites; mayúsculas irrelevantes).
    - Varias palabras: frase completa en orden (todos los tokens, también de 1 letra: «Estrategia W»).
      Entre tokens acepta espacio o «&». No basta con una palabra suelta del alias.
    """
    s = (raw_variation or "").strip()
    if len(s) < 2:
        return False
    sl = _normalize_for_brand_match(s)
    # Normalizar & como espacio para alinear "Fielding & Law" con "fielding law"
    sl = re.sub(r"\s*&\s*", " ", sl)
    sl = re.sub(r"\s+", " ", sl).strip()
    if not sl:
        return False

    parts = [p for p in sl.split() if p]
    if not parts:
        return False

    # Una sola palabra en la variación → palabra completa (evita «law» en «flaw»).
    if len(parts) == 1:
        return _regex_word_match(norm_text, parts[0])

    # Variación multi-palabra: frase completa en orden (incluye tokens cortos como «w» en
    # «Estrategia W»). No basta con una palabra suelta («estrategia» sin «w»).
    _between = r"[\s&]+"
    phrase_pat = r"(?<![a-z0-9])" + _between.join(re.escape(t) for t in parts) + r"(?![a-z0-9])"
    return bool(re.search(phrase_pat, norm_text))


def _literal_brand_appears_in_text(text: str, variations: List[str]) -> bool:
    """
    True si alguna variación coincide con el texto (normalizado; ver _variation_matches_in_normalized_text).
    Evita falsos positivos cuando el clasificador OpenAI marca mentioned=true pero el nombre no está en la respuesta.
    Desactivar verificación: env BRAND_MENTION_LITERAL_VERIFY=0
    """
    if os.getenv("BRAND_MENTION_LITERAL_VERIFY", "1").strip().lower() in ("0", "false", "no"):
        return True  # confiar solo en el clasificador
    raw = text or ""
    for v in variations or []:
        if variation_literal_match_in_text(raw, v):
            return True
    return False


def bare_domain_name_candidates(text: str, variations: List[str]) -> List[str]:
    """
    Variantes que solo aparecen como dominio desnudo en la prosa.

    El resaltado del detalle las marca (el dominio sigue en el texto). El match literal
    las quita junto con las URLs, así que brand_mentioned queda en false. Una URL con
    esquema o un enlace markdown no entra: eso ya se eliminó antes.
    """
    raw = text or ""
    if not raw.strip() or not variations:
        return []
    if _literal_brand_appears_in_text(raw, variations):
        return []
    kept = _text_for_brand_literal_scan(raw, keep_bare_domains=True)
    if not kept:
        return []
    out: List[str] = []
    for raw_variation in variations:
        phrase = _variation_phrase_for_match(raw_variation)
        if len(phrase) < 2:
            continue
        if _variation_matches_in_normalized_text(kept, phrase):
            out.append(raw_variation)
    return out


_MD_LINK_RE = re.compile(
    r"\[((?:[^\[\]]|\[[^\]]*\])*)\]\(\s*(https?://[^)\s]+)",
    re.IGNORECASE,
)


def _unwrap_markdown_link_labels(raw: str) -> str:
    """Deja el texto visible del enlace y quita la URL. El detalle muestra el dominio del enlace."""
    return _MD_LINK_RE.sub(r"\1", raw or "")


def _host_from_href(href: str) -> str:
    try:
        host = (urlparse(href).hostname or "").lower()
    except Exception:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host


def _variation_matches_host(variation: str, host: str) -> bool:
    phrase = _normalize_for_brand_match(_variation_phrase_for_match(variation))
    if not host or len(phrase) < 5 or " " in phrase:
        return False
    if phrase == host:
        return True
    return phrase == host.split(".", 1)[0]


def _label_is_the_brand(label_norm: str, phrase: str) -> bool:
    """La etiqueta del enlace es la marca, no un titular que la menciona."""
    if not _variation_matches_in_normalized_text(label_norm, phrase):
        return False
    phrase_norm = _normalize_for_brand_match(phrase)
    extra = label_norm.replace(phrase_norm, " ", 1)
    extra = re.sub(r"[\s\-–|]+", " ", extra).strip()
    return len(extra) <= 12


def linked_brand_name_candidates(text: str, variations: List[str]) -> List[str]:
    """
    Variantes que solo aparecen como texto de un enlace markdown.

    El detalle pinta ese enlace con el dominio (piranhapadelcompany.com) y lo resalta.
    El match literal borra el enlace entero, etiqueta incluida, así que no llama a Jev.
    El dominio del enlace solo entra si la etiqueta ya es una variante de la marca.
    """
    raw = text or ""
    if not raw.strip() or not variations:
        return []
    if _literal_brand_appears_in_text(raw, variations):
        return []
    seen: List[str] = []

    def _add(variation: str) -> None:
        if variation not in seen:
            seen.append(variation)

    for label, href in _MD_LINK_RE.findall(raw):
        label_norm = _normalize_for_brand_match(label)
        if not label_norm:
            continue
        label_hits = []
        for raw_variation in variations:
            phrase = _variation_phrase_for_match(raw_variation)
            if len(phrase) >= 2 and _label_is_the_brand(label_norm, phrase):
                label_hits.append(raw_variation)
        if not label_hits:
            continue
        host = _host_from_href(href)
        for raw_variation in variations:
            if raw_variation in label_hits or _variation_matches_host(raw_variation, host):
                _add(raw_variation)
    return seen


def ambiguous_brand_candidates(text: str, variations: List[str]) -> List[str]:
    """Variantes que el detalle resalta y el match literal no cuenta: dominio suelto o enlace."""
    seen: List[str] = []
    for variation in bare_domain_name_candidates(text, variations) + linked_brand_name_candidates(
        text, variations
    ):
        if variation not in seen:
            seen.append(variation)
    return seen


def find_brand_position(
    text: str,
    variations: List[str],
    *,
    keep_bare_domains: bool = False,
) -> Tuple[bool, Optional[int]]:
    """
    Fallback: check if any variation appears in text; if so return (True, 1-based position).
    Prefer get_brand_mention_and_position_batch (OpenAI) when available.
    keep_bare_domains: la marca está escrita como dominio (marca.com), no como URL.
    """
    raw = text or ""
    text_norm = _text_for_brand_literal_scan(raw, keep_bare_domains=keep_bare_domains)
    for v in variations:
        if not v or len((v or "").strip()) < 2:
            continue
        phrase = _variation_phrase_for_match(v)
        if not _variation_matches_in_normalized_text(text_norm, phrase):
            continue
        parts = re.split(r"[\n•\-*]\s*|\d+\.\s*", text_norm)
        for i, part in enumerate(parts):
            if _variation_matches_in_normalized_text(_normalize_for_brand_match(part), phrase):
                return True, min(i + 1, 10)
        return True, 1
    return False, None


# Batch size for OpenAI mention+position
_POSITION_BATCH_SIZE = 10


def get_brand_mention_and_position_batch(
    texts: List[str], brand_variations: List[str]
) -> List[Tuple[bool, Optional[int]]]:
    """
    Use OpenAI to detect if the user's brand is mentioned in each response and at which 1-based position.
    Respuestas vacías o solo espacios: nunca se consideran mención (sin llamar al modelo).
    """
    from app.setup.ai_logic import _client

    if not texts:
        return []
    variations_str = ", ".join(b for b in (brand_variations or []) if b and len(b) > 1)
    if not variations_str:
        return [(False, None) for _ in texts]

    stripped = [(t or "").strip() for t in texts]
    n = len(texts)
    out: List[Tuple[bool, Optional[int]]] = [(False, None)] * n
    out_lock = threading.Lock()

    non_empty_idx = [i for i in range(n) if stripped[i]]
    for i in range(n):
        if not stripped[i]:
            out[i] = (False, None)

    if not non_empty_idx:
        return out

    def _parse_batch(batch: List[str], batch_start: int) -> None:
        numbered = "\n\n".join(
            f"[Respuesta {i+1}]\n{(t or '').strip()[:5000]}"
            for i, t in enumerate(batch)
        )
        prompt = f"""La marca del usuario puede aparecer como: {variations_str}.

Para cada respuesta debajo, indicá:
1) ¿Aparece la marca del usuario en la respuesta como empresa/marca recomendada o nombrada explícitamente? (sí/no)
   - mentioned = true SOLO si el texto incluye al menos uno de esos nombres/alias (misma marca), sin importar mayúsculas.
   - Si un alias tiene varias palabras, debe aparecer la frase completa en orden (no basta con una sola palabra suelta del alias).
   - Si la lista recomienda otras marcas y ninguna coincide con los alias anteriores, mentioned = false.
2) Si mentioned es true y la respuesta es una lista ordenada (numerada o con viñetas), ¿en qué posición (1-based) aparece? Si no hay orden, poné 1.

Si una respuesta está vacía o no contiene texto útil, mentioned debe ser false.

Respondé ÚNICAMENTE con un JSON válido, sin markdown. Formato:
{{"1": {{"mentioned": true, "position": 2}}, "2": {{"mentioned": false, "position": null}}, ...}}
Claves "1", "2", ... según [Respuesta N].

Respuestas:

{numbered}"""
        try:
            response = _client().chat.completions.create(
                model=OPENAI_ANALYTICS_MODEL,
                messages=[{"role": "user", "content": prompt}],
                **openai_chat_sampling_kwargs(0.1),
                **openai_chat_output_limit_kwargs(800),
            )
            record_openai_chat_response(response)
            raw = (response.choices[0].message.content or "").strip()
            if raw.startswith("```"):
                lines = raw.split("\n")
                if lines[0].startswith("```"):
                    lines = lines[1:]
                if lines and lines[-1].strip() == "```":
                    lines = lines[:-1]
                raw = "\n".join(lines)
            data = json.loads(raw)
            if not isinstance(data, dict):
                data = {}
            for j in range(len(batch)):
                key = str(j + 1)
                item = data.get(key, data.get(str(j), {}))
                if isinstance(item, dict):
                    mentioned = _coerce_mentioned_bool(item.get("mentioned"))
                    position = _coerce_position_value(item.get("position"))
                    if not batch[j].strip():
                        mentioned, position = False, None
                    elif mentioned and not _literal_brand_appears_in_text(batch[j], brand_variations):
                        logger.debug(
                            "Mención GPT descartada: sin coincidencia literal de variaciones en el texto"
                        )
                        mentioned, position = False, None
                    orig_i = non_empty_idx[batch_start + j]
                    with out_lock:
                        out[orig_i] = (mentioned, position)
                else:
                    orig_i = non_empty_idx[batch_start + j]
                    with out_lock:
                        out[orig_i] = (False, None)
        except (json.JSONDecodeError, KeyError, TypeError):
            for j in range(len(batch)):
                t = batch[j]
                orig_i = non_empty_idx[batch_start + j]
                m, p = find_brand_position(t, brand_variations)
                with out_lock:
                    out[orig_i] = (m, p)

    # Solo enviamos al modelo las respuestas con texto (índices en non_empty_idx)
    only_texts = [stripped[i] for i in non_empty_idx]
    starts = list(range(0, len(only_texts), _POSITION_BATCH_SIZE))
    acc = current_accumulator()

    def _run_position_batch(start: int) -> None:
        with accumulator_thread_scope(acc):
            batch = only_texts[start : start + _POSITION_BATCH_SIZE]
            _parse_batch(batch, start)

    workers = _analytics_openai_workers(len(starts))
    if workers <= 1:
        for start in starts:
            _run_position_batch(start)
    else:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(_run_position_batch, s) for s in starts]
            for fut in as_completed(futs):
                fut.result()

    # Igual que el modal (match literal en el texto): si el modelo negó o el JSON falló pero la marca está en la respuesta, corregir.
    # Evita visibilidad 0% cuando el usuario ve la marca en la vista detalle.
    for i in range(n):
        if not stripped[i]:
            continue
        if out[i][0]:
            continue
        if not _literal_brand_appears_in_text(stripped[i], brand_variations):
            continue
        m, p = find_brand_position(stripped[i], brand_variations)
        out[i] = (True, p if (m and p is not None) else 1)

    # Dominio desnudo en la prosa (el detalle lo resalta y el literal no). Jev dice si es la marca.
    _apply_jev_bare_domain_mentions(stripped, brand_variations, out)

    return out


def _apply_jev_bare_domain_mentions(
    texts: List[str],
    brand_variations: List[str],
    out: List[Tuple[bool, Optional[int]]],
) -> None:
    pending = [
        i
        for i, text in enumerate(texts)
        if text and not out[i][0] and ambiguous_brand_candidates(text, brand_variations)
    ]
    if not pending:
        return
    from app.dashboard.brand_mention_jev import jev_brand_named

    def _one(index: int) -> Tuple[int, Optional[bool]]:
        return index, jev_brand_named(texts[index], brand_variations)

    if len(pending) == 1:
        decided = [_one(pending[0])]
    else:
        workers = min(4, len(pending))
        with ThreadPoolExecutor(max_workers=workers) as ex:
            decided = list(ex.map(_one, pending))
    for index, named in decided:
        if named is not True:
            continue
        mentioned, position = find_brand_position(
            _unwrap_markdown_link_labels(texts[index]),
            brand_variations,
            keep_bare_domains=True,
        )
        out[index] = (True, position if (mentioned and position is not None) else 1)
        logger.info("Jev confirma mención: la marca está nombrada como dominio")


# Batch size for OpenAI competitor extraction (avoid token limits)
_COMPETITOR_BATCH_SIZE = 8

# Plataformas / buscadores / redes demasiado genéricos para listar como competidor de una marca.
_GENERIC_COMPETITOR_NAME_KEYS: frozenset = frozenset({
    "google", "gemini", "chatgpt", "openai", "gpt", "gpt4", "gpt5",
    "claude", "anthropic", "copilot", "bing", "perplexity", "youcom",
    "facebook", "instagram", "meta", "whatsapp", "messenger",
    "twitter", "youtube", "tiktok", "linkedin", "pinterest",
    "snapchat", "reddit", "wikipedia", "threads",
})
_GENERIC_COMPETITOR_DOMAIN_SUFFIXES: frozenset = frozenset({
    "google.com", "google.com.ar", "gemini.google.com",
    "chatgpt.com", "openai.com", "anthropic.com", "claude.ai",
    "facebook.com", "instagram.com", "meta.com", "whatsapp.com",
    "twitter.com", "x.com", "youtube.com", "tiktok.com",
    "linkedin.com", "pinterest.com", "snapchat.com", "reddit.com",
    "wikipedia.org", "bing.com", "copilot.microsoft.com",
    "perplexity.ai", "threads.net",
})


def _normalize_competitor_name_key(name: str) -> str:
    if not name:
        return ""
    ascii_name = (
        unicodedata.normalize("NFKD", str(name))
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    return re.sub(r"[^a-z0-9]+", "", ascii_name)


def _is_generic_competitor_domain(domain: Optional[str]) -> bool:
    host = _normalize_competitor_domain_hostname(domain or "")
    if not host:
        return False
    if host in _GENERIC_COMPETITOR_DOMAIN_SUFFIXES:
        return True
    for suffix in _GENERIC_COMPETITOR_DOMAIN_SUFFIXES:
        if host == suffix or host.endswith("." + suffix):
            return True
    return False


def _is_generic_platform_competitor(name: str, domain: Optional[str] = None) -> bool:
    """True si la marca es una plataforma genérica (Google, Gemini, Instagram, etc.)."""
    raw = (name or "").strip()
    if not raw:
        return False
    if _is_generic_competitor_domain(domain):
        return True
    key = _normalize_competitor_name_key(raw)
    if key in _GENERIC_COMPETITOR_NAME_KEYS:
        return True
    tokens = re.findall(
        r"[a-z0-9]+",
        unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode("ascii").lower(),
    )
    for token in tokens:
        if token in _GENERIC_COMPETITOR_NAME_KEYS:
            if len(token) >= 4 or len(tokens) == 1:
                return True
    return False


def _domain_from_competitor_name(name: str) -> Optional[str]:
    """Si el nombre ya es un dominio/URL, devolver el host normalizado."""
    raw = (name or "").strip()
    if not raw:
        return None
    if re.match(r"^[a-z0-9][a-z0-9.-]*\.[a-z]{2,}(?:\.[a-z]{2,})?$", raw, re.I):
        return _normalize_competitor_domain_hostname(raw)
    if "://" in raw or raw.lower().startswith("www."):
        return _normalize_competitor_domain_hostname(raw)
    return None


def _dedupe_competitor_domain_assignments(competitors: List[dict]) -> None:
    """Un host solo puede pertenecer a un competidor (evita favicons duplicados)."""
    seen: set = set()
    for c in competitors:
        dom = c.get("domain")
        if not dom:
            continue
        host = _normalize_competitor_domain_hostname(str(dom))
        if not host or host in seen:
            c.pop("domain", None)
            continue
        c["domain"] = host
        seen.add(host)


def _source_hosts_for_scan(db: Session, scan_id: str) -> List[str]:
    """Hosts únicos de URLs en fuentes citadas del scan (orden de aparición)."""
    raw = (
        db.query(RawResponse)
        .join(ScanResult, RawResponse.scan_result_id == ScanResult.id)
        .filter(ScanResult.scan_id == scan_id)
        .order_by(RawResponse.id)
        .all()
    )
    out: List[str] = []
    seen: set = set()
    for r in raw:
        for s in r.sources if isinstance(r.sources, list) else []:
            if not isinstance(s, dict):
                continue
            u = (s.get("url") or "").strip()
            if not u:
                continue
            try:
                if "://" not in u:
                    u = "https://" + u
                h = urlparse(u).hostname
                if not h:
                    continue
                h = h.lower().split(":")[0]
                if h.startswith("www."):
                    h = h[4:]
                if h not in seen:
                    seen.add(h)
                    out.append(h)
            except Exception:
                continue
    return out


def _guess_competitor_domain_from_hosts(
    name: str,
    hosts: List[str],
    brand_domain: str,
    used_hosts: Optional[set] = None,
) -> Optional[str]:
    """Empata nombre de competidor con un host citado (ej. Notion → notion.so)."""
    n = _normalize_competitor_name_key(name)
    if len(n) < 3:
        return None
    used = used_hosts or set()
    bd = (brand_domain or "").lower().replace("www.", "")
    for h in hosts:
        hl = h.lower().replace("www.", "")
        if hl in used or (bd and hl == bd):
            continue
        parts = hl.split(".")
        if len(parts) < 2:
            continue
        base = parts[0]
        if len(base) < 3:
            continue
        if n == base:
            return hl
    best: Optional[str] = None
    best_score = 0
    for h in hosts:
        hl = h.lower().replace("www.", "")
        if hl in used or (bd and hl == bd):
            continue
        parts = hl.split(".")
        if len(parts) < 2:
            continue
        base = parts[0]
        if len(base) < 4:
            continue
        if n.startswith(base) or base.startswith(n):
            score = min(len(n), len(base))
            if score > best_score:
                best_score = score
                best = hl
    return best


def _openai_map_competitor_names_to_hosts(
    names: List[str],
    hosts: List[str],
    brand_domain: str,
    used_hosts: Optional[set] = None,
) -> Dict[str, str]:
    """name (exact display) -> hostname; solo hosts presentes en la lista."""
    if not names or not hosts or not (os.getenv("OPENAI_API_KEY") or "").strip():
        return {}
    from app.setup.ai_logic import _client

    used = used_hosts or set()
    hosts_unique = [h for h in dict.fromkeys(hosts) if h not in used][:45]
    if not hosts_unique:
        return {}
    host_set = set(hosts_unique)
    prompt = f"""Marcas competidoras: {json.dumps(names, ensure_ascii=False)}
Hosts que aparecieron SOLO como citas en respuestas (no inventes dominios): {json.dumps(hosts_unique, ensure_ascii=False)}
Dominio de la marca del usuario (no asignar a competidores): "{brand_domain}"

Para cada competidora, si algún host es claramente su sitio oficial, incluí la clave con el nombre exacto de la lista de competidoras y el valor igual a uno de los hosts de la lista. Si no hay match claro, no incluyas esa marca.
Cada host solo puede asignarse a UNA marca (no repitas el mismo host para marcas distintas).

JSON solo, sin markdown. Ejemplo: {{"Notion":"notion.so","Slack":"slack.com"}}"""

    try:
        response = _client().chat.completions.create(
            model=OPENAI_ANALYTICS_MODEL,
            messages=[{"role": "user", "content": prompt}],
            **openai_chat_sampling_kwargs(0.1),
        )
        record_openai_chat_response(response)
        raw = (response.choices[0].message.content or "").strip()
        if raw.startswith("```"):
            lr = raw.split("\n")
            if lr[0].startswith("```"):
                lr = lr[1:]
            if lr and lr[-1].strip() == "```":
                lr = lr[:-1]
            raw = "\n".join(lr)
        data = json.loads(raw)
        if not isinstance(data, dict):
            return {}
        out: Dict[str, str] = {}
        for k, v in data.items():
            if not isinstance(k, str) or not isinstance(v, str):
                continue
            vh = v.strip().lower().replace("www.", "").split("/")[0].split(":")[0]
            if vh in host_set:
                out[k.strip()] = vh
        return out
    except Exception as e:
        logger.warning("OpenAI competitor→host map failed: %s", e)
        return {}


def _enrich_competitor_domains(
    db: Session, scan_id: str, competitors: List[dict], brand_url: Optional[str]
) -> None:
    if not competitors:
        return
    used_hosts: set = set()
    for c in competitors:
        d = c.get("domain")
        if d:
            n = _normalize_competitor_domain_hostname(str(d))
            if n and n not in used_hosts:
                c["domain"] = n
                used_hosts.add(n)
            else:
                c.pop("domain", None)
    for c in competitors:
        if c.get("domain"):
            continue
        dom = _domain_from_competitor_name(c.get("name") or "")
        if dom and dom not in used_hosts:
            c["domain"] = dom
            used_hosts.add(dom)
    hosts = _source_hosts_for_scan(db, scan_id)
    bd = domain_from_brand_url(brand_url or "")
    if hosts:
        for c in competitors:
            if c.get("domain"):
                continue
            dom = _guess_competitor_domain_from_hosts(
                c.get("name") or "", hosts, bd, used_hosts
            )
            if dom:
                c["domain"] = dom
                used_hosts.add(dom)
    still = [c for c in competitors if not c.get("domain")]
    if still and hosts:
        name_list = [c["name"] for c in still]
        mapped = _openai_map_competitor_names_to_hosts(
            name_list, hosts, bd, used_hosts
        )
        if mapped:
            lower_map = {k.lower(): v for k, v in mapped.items()}
            for c in still:
                n = c["name"]
                dom = mapped.get(n) or lower_map.get(n.lower())
                if dom and dom not in used_hosts:
                    c["domain"] = dom
                    used_hosts.add(dom)
    _dedupe_competitor_domain_assignments(competitors)


def _strip_openai_json_fence(text: str) -> str:
    text = (text or "").strip()
    if text.startswith("```"):
        lines = text.split("\n")
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines)
    return text


def _parse_openai_numbered_brand_lists(data: Any, response_count: int) -> List[List[dict]]:
    if not isinstance(data, dict):
        data = {}
    out: List[List[dict]] = []
    for i in range(response_count):
        key = str(i + 1)
        items = data.get(key, data.get(str(i), []))
        if not isinstance(items, list):
            items = []
        out.append([
            {
                "brand": str(x.get("brand", "")).strip(),
                "position": int(x.get("position") or 1),
                **({"domain": str(x.get("domain", "")).strip()} if x.get("domain") else {}),
            }
            for x in items
            if isinstance(x, dict) and x.get("brand")
        ])
    return out


def extract_recommended_brands_openai(
    response_texts: List[str],
    *,
    exclude_brands: Optional[List[str]] = None,
    context_label: str = "respuestas de asistentes de IA",
) -> List[List[dict]]:
    """
    Extrae marcas recomendadas de un batch de textos vía OpenAI.
    Returns a list of lists: one list per response, each with [{"brand", "position", "domain"?}, ...].
    """
    from app.setup.ai_logic import _client

    exclude = [b.strip() for b in (exclude_brands or []) if b and str(b).strip()]
    exclude_clause = ""
    if exclude:
        exclude_clause = f"\nNO incluyas estas marcas (excluir): {', '.join(exclude)}."
    numbered = "\n\n".join(
        f"[Respuesta {i+1}]\n{(t or '').strip()[:6000]}"
        for i, t in enumerate(response_texts)
    )
    prompt = f"""Analizá las siguientes {context_label} (listas o recomendaciones de marcas/herramientas/servicios).{exclude_clause}

Para cada respuesta, listá SOLO las marcas que aparezcan como recomendaciones u opciones (empresas, productos, herramientas).
NO incluyas plataformas genéricas ni buscadores, redes sociales o asistentes de IA como competidores (Google, Gemini, ChatGPT, OpenAI, Instagram, Facebook, YouTube, TikTok, etc.) salvo que sean el producto competidor directo del usuario.
Si la respuesta es una lista numerada o ordenada, indicá la posición (1-based) de cada marca. Si no hay orden, usá posición 1.
Si conocés el dominio web oficial de esa marca (ej. notion.so, slack.com), incluí el campo opcional "domain" sin https ni www. Si no estás seguro, omití "domain".

Respondé ÚNICAMENTE con un JSON válido, sin markdown ni texto extra. Formato:
{{"1": [{{"brand": "Marca A", "position": 1, "domain": "marca.com"}}, {{"brand": "Marca B", "position": 2}}], "2": [], "3": [{{"brand": "Otra", "position": 1}}]}}
Usá como claves los números "1", "2", "3", ... según el número de [Respuesta N].

Respuestas:

{numbered}"""

    try:
        response = _client().chat.completions.create(
            model=OPENAI_ANALYTICS_MODEL,
            messages=[{"role": "user", "content": prompt}],
            **openai_chat_sampling_kwargs(0.2),
            **openai_chat_output_limit_kwargs(2000),
        )
        record_openai_chat_response(response)
        text = _strip_openai_json_fence(response.choices[0].message.content or "")
        data = json.loads(text)
        return _parse_openai_numbered_brand_lists(data, len(response_texts))
    except ValueError as e:
        logger.warning("Extracción de marcas omitida (OpenAI no configurado o error de cliente): %s", e)
        return [[] for _ in response_texts]
    except (json.JSONDecodeError, KeyError, TypeError):
        return [[] for _ in response_texts]
    except Exception as e:
        logger.warning("OpenAI extracción batch marcas falló: %s", e)
        return [[] for _ in response_texts]


def _extract_competitors_batch_openai(
    response_texts: List[str], brand_variations: List[str]
) -> List[List[dict]]:
    """
    Call OpenAI to extract competitor brands from a batch of LLM response texts.
    Returns a list of lists: one list per response, each list has [{"brand": str, "position": int}, ...].
    """
    return extract_recommended_brands_openai(
        response_texts,
        exclude_brands=list(brand_variations or []),
        context_label="respuestas de asistentes de IA (marcas competidoras, no la del usuario)",
    )


def infer_brand_display_name_openai(
    brand_url: str,
    variations: List[str],
    keywords: Optional[List[str]] = None,
) -> Optional[str]:
    """
    Un nombre comercial legible para tablas (no la URL cruda), vía OpenAI (OPENAI_ANALYTICS_MODEL).
    Se guarda en scan.summary['brand_display_name_ai'] al terminar el análisis.
    """
    from app.setup.ai_logic import _client

    url = (brand_url or "").strip()
    vars_s = ", ".join(str(v).strip() for v in (variations or []) if v and str(v).strip())
    kws_s = ", ".join(str(k).strip() for k in (keywords or []) if k and str(k).strip())
    if not url and not vars_s and not kws_s:
        return None

    prompt = f"""Datos de una marca / negocio:
- URL del sitio: {url or "(sin URL)"}
- Variaciones usadas para detectar menciones en textos (a veces son el dominio): {vars_s or "(ninguna)"}
- Palabras clave configuradas: {kws_s or "(ninguna)"}

A veces la primera variación es solo el dominio (ej. rankerstudio.com) y no el nombre comercial que usaría un humano.

Tarea: devolvé ÚNICAMENTE el nombre de la marca para mostrar en una tabla de competidores.
- Formato corto, sin URL, sin https://, sin www.
- Ejemplos buenos: "Ranker Studio", "López & Humphries", "Mercado Libre".
- Si no podés inferir un nombre distintivo, construí un nombre legible a partir del host (ej. rankerstudio.com → "Ranker Studio").
- Una sola línea, texto plano, sin comillas ni JSON."""

    try:
        response = _client().chat.completions.create(
            model=OPENAI_ANALYTICS_MODEL,
            messages=[{"role": "user", "content": prompt}],
            **openai_chat_sampling_kwargs(0.2),
        )
        record_openai_chat_response(response)
        text = (response.choices[0].message.content or "").strip()
        if text.startswith("```"):
            lines = text.split("\n")
            if lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip().startswith("```"):
                lines = lines[:-1]
            text = "\n".join(lines).strip()
        text = text.split("\n")[0].strip().strip('"').strip("'")
        if "http://" in text.lower() or "https://" in text.lower():
            return None
        if len(text) > 200:
            text = text[:200].rstrip()
        return text if text else None
    except ValueError:
        logger.debug("infer_brand_display_name: OpenAI no configurado")
        return None
    except Exception as e:
        logger.warning("infer_brand_display_name OpenAI falló: %s", e)
        return None


def _competitor_rows_from_aggregate(
    by_brand: dict,
    total_responses: int,
    top_n: int,
) -> List[dict]:
    out = []
    for key, data in by_brand.items():
        name = data["display_name"] or key
        domain = data.get("domain")
        if _is_generic_platform_competitor(name, domain):
            continue
        rids = data["response_ids"]
        positions = data["positions"]
        visibility_pct = round(100.0 * len(rids) / total_responses, 1) if total_responses else 0
        avg_position = round(sum(positions) / len(positions), 1) if positions else None
        row = {
            "name": name,
            "visibility_pct": visibility_pct,
            "avg_position": avg_position,
        }
        if domain:
            row["domain"] = domain
        out.append(row)
    out.sort(key=lambda x: (-x["visibility_pct"], x["avg_position"] or 99))
    _dedupe_competitor_domain_assignments(out)
    return out[:top_n]


def reaggregate_competitors_after_prompt_rows_removed(
    db: Session,
    scan_id: str,
    old_summary: dict,
    top_n: int = 10,
    exclude_prompt_ids: Optional[List[str]] = None,
) -> Tuple[List[dict], Dict[str, List[dict]]]:
    """
    Tras borrar prompts (soft delete): actualiza competitors_by_prompt y la lista global
    solo con datos ya guardados (omitiendo prompts borrados), sin OpenAI ni APIs externas.
    """
    q = db.query(ScanResult).filter(ScanResult.scan_id == scan_id)
    if exclude_prompt_ids:
        q = q.filter(~ScanResult.prompt_id.in_(list(exclude_prompt_ids)))
    results = q.all()
    if not results:
        return [], {}
    counts: Counter = Counter(str(r.prompt_id) for r in results)
    existing_pids = set(counts.keys())
    by_p_raw = old_summary.get("competitors_by_prompt") if isinstance(old_summary, dict) else None
    if not isinstance(by_p_raw, dict):
        oc = old_summary.get("competitors") if isinstance(old_summary.get("competitors"), list) else []
        return [dict(x) for x in oc if isinstance(x, dict)], {}
    new_by_p: Dict[str, List[dict]] = {}
    for k, v in by_p_raw.items():
        sk = str(k)
        if sk not in existing_pids:
            continue
        if isinstance(v, list):
            new_by_p[sk] = [dict(x) for x in v if isinstance(x, dict)]
    total_resp = sum(counts.values())
    if total_resp <= 0:
        return [], new_by_p
    agg: dict = defaultdict(lambda: {"wm": 0.0, "pw": 0.0, "w": 0.0, "dn": None, "dom": None})
    for pid, rows in new_by_p.items():
        n = counts.get(pid, 0)
        if not n:
            continue
        for row in rows:
            name = (row.get("name") or "").strip()
            if not name:
                continue
            key = name.lower()
            try:
                vis = float(row.get("visibility_pct") or 0)
            except (TypeError, ValueError):
                vis = 0.0
            m = vis / 100.0 * n
            pos = row.get("avg_position")
            a = agg[key]
            a["wm"] += m
            a["w"] += m
            if pos is not None and m > 0:
                try:
                    a["pw"] += float(pos) * m
                except (TypeError, ValueError):
                    pass
            if a["dn"] is None:
                a["dn"] = name
            if not a["dom"] and row.get("domain"):
                a["dom"] = str(row.get("domain") or "").strip() or None
    global_rows: List[dict] = []
    for key, a in agg.items():
        if a["w"] <= 0:
            continue
        pct = round(100.0 * a["wm"] / total_resp, 1)
        avg_pos = round(a["pw"] / a["w"], 1) if a["w"] > 0 and a["pw"] > 0 else None
        gr = {
            "name": a["dn"] or key,
            "visibility_pct": pct,
            "avg_position": avg_pos,
        }
        if a["dom"]:
            gr["domain"] = a["dom"]
        global_rows.append(gr)
    global_rows.sort(key=lambda x: (-x["visibility_pct"], x["avg_position"] or 99))
    return global_rows[:top_n], new_by_p


def extract_competitors_from_responses(
    db: Session,
    scan_id: str,
    brand_variations: List[str],
    top_n: int = 10,
    brand_url: Optional[str] = None,
    provider_filter=None,
) -> Tuple[List[dict], Dict[str, List[dict]], Dict[str, List[dict]], Dict[str, Dict[str, List[dict]]]]:
    """
    OpenAI sobre textos de respuesta: competidores del escaneo completo y desglose por prompt_id.
    También devuelve desglose por provider (competitors_by_provider, competitors_by_prompt_by_provider).
    provider_filter: str o lista; si se indica, solo procesa respuestas de esos LLM (lazy recompute).
    """
    variations_lower = {v.strip().lower() for v in (brand_variations or []) if v and len(v) > 1}
    rows_qpp = (
        db.query(RawResponse, ScanResult.prompt_id, ScanResult.provider)
        .join(ScanResult, RawResponse.scan_result_id == ScanResult.id)
        .filter(ScanResult.scan_id == scan_id)
        .order_by(RawResponse.id)
        .all()
    )
    if provider_filter:
        if isinstance(provider_filter, str):
            allowed = {_normalize_provider(provider_filter)}
        else:
            allowed = {_normalize_provider(p) for p in provider_filter}
        allowed.discard("")
        rows_qpp = [
            (r, pid, prov)
            for r, pid, prov in rows_qpp
            if _normalize_provider(prov) in allowed
        ]
    if not rows_qpp:
        return [], {}, {}, {}

    raw = [r for r, _, _ in rows_qpp]
    prompt_ids = [pid for _, pid, _ in rows_qpp]
    providers_row = [_normalize_provider(prov) for _, _, prov in rows_qpp]
    total_responses = len(raw)
    total_per_prompt = Counter(prompt_ids)
    total_per_provider: Counter = Counter(providers_row)
    total_per_prompt_provider: Counter = Counter(zip(providers_row, prompt_ids))

    by_brand = defaultdict(lambda: {"response_ids": set(), "positions": [], "display_name": None, "domain": None})
    by_prompt_brand: Dict[str, dict] = defaultdict(
        lambda: defaultdict(lambda: {"response_ids": set(), "positions": [], "display_name": None, "domain": None})
    )
    by_provider_brand: Dict[str, dict] = defaultdict(
        lambda: defaultdict(lambda: {"response_ids": set(), "positions": [], "display_name": None, "domain": None})
    )
    by_prompt_provider_brand: Dict[str, Dict[str, dict]] = defaultdict(
        lambda: defaultdict(
            lambda: defaultdict(
                lambda: {"response_ids": set(), "positions": [], "display_name": None, "domain": None}
            )
        )
    )

    starts = list(range(0, len(raw), _COMPETITOR_BATCH_SIZE))
    acc = current_accumulator()
    extracted_by_start: Dict[int, List[List[dict]]] = {}

    def _run_competitor_batch(start: int) -> Tuple[int, List[List[dict]]]:
        batch = raw[start : start + _COMPETITOR_BATCH_SIZE]
        texts = [r.response_text or "" for r in batch]
        with accumulator_thread_scope(acc):
            return start, _extract_competitors_batch_openai(texts, list(brand_variations or []))

    workers = _analytics_openai_workers(len(starts))
    if workers <= 1:
        for start in starts:
            s, ext = _run_competitor_batch(start)
            extracted_by_start[s] = ext
    else:
        logger.info(
            "competitors openai parallel batches=%s workers=%s model=%s",
            len(starts),
            workers,
            OPENAI_ANALYTICS_MODEL,
        )
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(_run_competitor_batch, s) for s in starts]
            for fut in as_completed(futs):
                start, ext = fut.result()
                extracted_by_start[start] = ext

    for start in starts:
        batch_prompt_ids = prompt_ids[start : start + _COMPETITOR_BATCH_SIZE]
        batch_providers = providers_row[start : start + _COMPETITOR_BATCH_SIZE]
        extractions = extracted_by_start.get(start) or []
        for i, row_list in enumerate(extractions):
            response_idx = start + i
            pid = batch_prompt_ids[i]
            prov = batch_providers[i]
            for item in row_list:
                name = (item.get("brand") or "").strip()
                if not name or len(name) < 2:
                    continue
                if name.lower() in variations_lower:
                    continue
                dom = _normalize_competitor_domain_hostname(item.get("domain") or "")
                if _is_generic_platform_competitor(name, dom):
                    continue
                key = name.lower()
                pos_val = int(item.get("position") or 1)

                b = by_brand[key]
                b["response_ids"].add(response_idx)
                b["positions"].append(pos_val)
                if b["display_name"] is None:
                    b["display_name"] = name
                if dom and b["domain"] is None:
                    b["domain"] = dom

                pb = by_prompt_brand[pid][key]
                pb["response_ids"].add(response_idx)
                pb["positions"].append(pos_val)
                if pb["display_name"] is None:
                    pb["display_name"] = name
                if dom and pb["domain"] is None:
                    pb["domain"] = dom

                if prov:
                    bp = by_provider_brand[prov][key]
                    bp["response_ids"].add(response_idx)
                    bp["positions"].append(pos_val)
                    if bp["display_name"] is None:
                        bp["display_name"] = name
                    if dom and bp["domain"] is None:
                        bp["domain"] = dom

                    ppb = by_prompt_provider_brand[prov][pid][key]
                    ppb["response_ids"].add(response_idx)
                    ppb["positions"].append(pos_val)
                    if ppb["display_name"] is None:
                        ppb["display_name"] = name
                    if dom and ppb["domain"] is None:
                        ppb["domain"] = dom

    out_global = _competitor_rows_from_aggregate(by_brand, total_responses, top_n)
    _enrich_competitor_domains(db, scan_id, out_global, brand_url)

    competitors_by_prompt: Dict[str, List[dict]] = {}
    for pid, tpp in total_per_prompt.items():
        sub = by_prompt_brand.get(pid) or {}
        rows_p = _competitor_rows_from_aggregate(sub, tpp, top_n) if sub else []
        if rows_p:
            _enrich_competitor_domains(db, scan_id, rows_p, brand_url)
        competitors_by_prompt[str(pid)] = rows_p

    competitors_by_provider: Dict[str, List[dict]] = {}
    for prov, tprov in total_per_provider.items():
        if not prov:
            continue
        sub = by_provider_brand.get(prov) or {}
        rows_p = _competitor_rows_from_aggregate(sub, tprov, top_n) if sub else []
        if rows_p:
            _enrich_competitor_domains(db, scan_id, rows_p, brand_url)
        competitors_by_provider[prov] = rows_p

    competitors_by_prompt_by_provider: Dict[str, Dict[str, List[dict]]] = {}
    for (prov, pid), tpp in total_per_prompt_provider.items():
        if not prov:
            continue
        sub = (by_prompt_provider_brand.get(prov) or {}).get(pid) or {}
        rows_p = _competitor_rows_from_aggregate(sub, tpp, top_n) if sub else []
        if rows_p:
            _enrich_competitor_domains(db, scan_id, rows_p, brand_url)
        competitors_by_prompt_by_provider.setdefault(prov, {})[str(pid)] = rows_p

    return out_global, competitors_by_prompt, competitors_by_provider, competitors_by_prompt_by_provider
