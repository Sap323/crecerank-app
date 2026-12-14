"""Content-studio analysis: SERP length/type, gap status and keyword justifications."""
from __future__ import annotations

import re
from collections import Counter
from typing import Any, Dict, Iterable, List, Optional, Sequence
from urllib.parse import urlparse

from app.dashboard.content_gap_scoring import opportunity_from_top10

_FAKE_DR_REASON = re.compile(
    r"(El DR medio del top 10 es \d+\.?|Average domain rating of the top 10 is \d+\.?)",
    re.I,
)
_OLD_DR_REASON = re.compile(
    r"("
    r"El DR medio(?: de Ahrefs)?(?: \(dominios medidos del top 10\))? es \d+"
    r"|Average (?:Ahrefs )?DR of the measured top-10 domains is \d+"
    r"|Average domain rating of the top 10 is \d+"
    r"|La fuerza de los otros sitios que compiten"
    r"|The other sites competing here score"
    r")",
    re.I,
)
_ZERO_VOL_REASON = re.compile(
    r"(volumen[^\n.]{0,60}\b0\b|search volume[^\n.]{0,60}\b0\b|"
    r"unas 0 búsquedas|about 0 monthly|volumen\s*[:=]?\s*0\b)",
    re.I,
)

MIN_TARGET_WORDS = 800
MAX_TARGET_WORDS = 4000
DEFAULT_TARGET_WORDS = 1500
PAGES_TO_PARSE = 3

_WORD_RE = re.compile(r"\b[\wáéíóúüñÁÉÍÓÚÜÑ']+\b", flags=re.UNICODE)

_TYPE_RULES: Sequence[tuple[str, re.Pattern[str]]] = (
    ("listicle", re.compile(r"\b(mejores|mejor|top\s*\d+|ranking|best|vs\.?)\b", re.I)),
    ("how_to", re.compile(r"\b(c[oó]mo|guia|guía|how to|paso a paso|checklist)\b", re.I)),
    ("comparison", re.compile(r"\b(comparativa|comparaci[oó]n|versus|alternativa|vs)\b", re.I)),
    ("definition", re.compile(r"\b(qu[eé] es|what is|definici[oó]n|significado)\b", re.I)),
    ("review", re.compile(r"\b(opini[oó]n|opiniones|review|rese[nñ]a|vale la pena)\b", re.I)),
    ("local", re.compile(r"\b(cerca|cerca de m[ií]|en [a-záéíóúüñ]+|near me)\b", re.I)),
)


def count_words(text: str) -> int:
    return len(_WORD_RE.findall(text or ""))


def classify_content_type(title: str, markdown: str = "") -> str:
    blob = f"{title or ''} {markdown or ''}"[:4000]
    scores: Counter[str] = Counter()
    for kind, pat in _TYPE_RULES:
        hits = pat.findall(blob)
        if hits:
            scores[kind] += len(hits)
    if not scores:
        headings = len(re.findall(r"^#{1,3}\s+", markdown or "", flags=re.M))
        numbered = len(re.findall(r"^\s*\d+[\.)]\s+", markdown or "", flags=re.M))
        if numbered >= 5:
            return "listicle"
        if headings >= 6:
            return "guide"
        return "guide"
    return scores.most_common(1)[0][0]


def majority_content_type(types: Sequence[str]) -> str:
    cleaned = [str(t or "").strip() or "guide" for t in types if str(t or "").strip()]
    if not cleaned:
        return "guide"
    return Counter(cleaned).most_common(1)[0][0]


def target_word_count(counts: Sequence[Any]) -> int:
    valid = []
    for raw in counts:
        try:
            n = int(round(float(raw)))
        except (TypeError, ValueError):
            continue
        if 200 <= n <= 8000:
            valid.append(n)
    if not valid:
        return DEFAULT_TARGET_WORDS
    avg = int(round(sum(valid) / len(valid)))
    return max(MIN_TARGET_WORDS, min(MAX_TARGET_WORDS, avg))


def host_from_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = "https://" + raw
    try:
        host = (urlparse(raw).netloc or "").lower()
    except Exception:
        return ""
    host = host.split("@")[-1].split(":")[0]
    return host[4:] if host.startswith("www.") else host


def brand_serp_position(brand_host: str, urls: Sequence[Any]) -> Optional[int]:
    host = host_from_url(brand_host)
    if not host:
        return None
    for i, item in enumerate(urls or [], start=1):
        if isinstance(item, dict):
            candidate = host_from_url(str(item.get("domain") or item.get("url") or ""))
        else:
            candidate = host_from_url(str(item or ""))
        if not candidate:
            continue
        if candidate == host or candidate.endswith("." + host) or host.endswith("." + candidate):
            return i
    return None


def gap_status_from_position(position: Optional[int]) -> str:
    if position is None:
        return "gap"
    if position <= 3:
        return "covered"
    return "weak"


def analyze_serp_pages(
    urls: Sequence[Dict[str, Any]],
    page_texts: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    texts = page_texts if isinstance(page_texts, dict) else {}
    page_rows: List[Dict[str, Any]] = []
    types: List[str] = []
    counts: List[int] = []
    for row in list(urls or [])[:10]:
        if not isinstance(row, dict):
            continue
        url = str(row.get("url") or "").strip()
        title = str(row.get("title") or "")
        md = str(texts.get(url) or "")
        words = count_words(md) if md else None
        kind = classify_content_type(title, md)
        types.append(kind)
        if words:
            counts.append(words)
        page_rows.append(
            {
                "position": row.get("position"),
                "url": url,
                "domain": row.get("domain"),
                "title": title[:240],
                "word_count": words,
                "content_type": kind,
            }
        )
    return {
        "pages": page_rows,
        "avg_word_count": int(round(sum(counts) / len(counts))) if counts else None,
        "target_word_count": target_word_count(counts),
        "content_type": majority_content_type(types),
        "parsed_pages": len(counts),
    }


def _score_100(value: Any) -> Optional[int]:
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    if 0 <= n <= 100:
        return int(round(n))
    return None


def competitor_strength_line(
    avg_dr: Optional[float],
    brand_dr: Optional[float],
    *,
    english: bool,
) -> Optional[str]:
    avg = _score_100(avg_dr)
    if avg is None:
        return None
    own = _score_100(brand_dr)
    if english:
        if own is not None:
            return f"The other sites competing here score {avg}/100. Yours is {own}/100."
        return f"The other sites competing here score {avg}/100."
    if own is not None:
        return (
            f"La fuerza de los otros sitios que compiten es de {avg}/100. "
            f"Recuerda que la de tu sitio es de {own}/100."
        )
    return f"La fuerza de los otros sitios que compiten es de {avg}/100."


def build_justification(
    *,
    keyword: str,
    english: bool,
    volume: Optional[int],
    gap_status: str,
    position: Optional[int],
    content_type: str,
    target_words: int,
    avg_dr: Optional[float],
    opportunity: Optional[str],
    brand_name: str,
    brand_dr: Optional[float] = None,
) -> Dict[str, Any]:
    type_es = {
        "listicle": "listado / ranking",
        "how_to": "guía paso a paso",
        "comparison": "comparativa",
        "definition": "definición",
        "review": "reseña",
        "local": "intención local",
        "guide": "guía",
    }
    type_en = {
        "listicle": "listicle / ranking",
        "how_to": "how-to guide",
        "comparison": "comparison",
        "definition": "definition",
        "review": "review",
        "local": "local intent",
        "guide": "guide",
    }
    kind = (type_en if english else type_es).get(content_type, content_type or "guide")
    brand = (brand_name or "").strip() or ("the brand" if english else "la marca")
    vol_num = None
    if isinstance(volume, (int, float)) and volume is not None:
        vol_num = int(volume)
    reasons: List[str] = []
    if english:
        if gap_status == "gap":
            reasons.append(f"{brand} is not in the current Google top 10.")
        elif gap_status == "weak":
            reasons.append(f"{brand} ranks around #{position}, below the first three results.")
        else:
            reasons.append(f"{brand} already appears near the top (#{position}).")
        if vol_num is not None and vol_num <= 0:
            reasons.append("Estimated from 50 searches per month.")
        elif vol_num is not None:
            reasons.append(f"Search volume is about {vol_num:,} monthly searches.")
        reasons.append(f"Pages that rank are mostly {kind} pieces, around {target_words} words.")
        if opportunity == "easy":
            reasons.append("Several ranking domains look weak on authority, so a better page can compete.")
        elif opportunity == "medium":
            reasons.append("The SERP is mixed: one or two weaker domains leave room to enter.")
        strength = competitor_strength_line(avg_dr, brand_dr, english=True)
        if strength:
            reasons.append(strength)
    else:
        if gap_status == "gap":
            reasons.append(f"{brand} no aparece hoy en el top 10 de Google.")
        elif gap_status == "weak":
            reasons.append(f"{brand} está cerca del puesto {position}, fuera del podio.")
        else:
            reasons.append(f"{brand} ya aparece arriba (puesto {position}).")
        if vol_num is not None and vol_num <= 0:
            reasons.append("Estimado desde 50 búsquedas al mes.")
        elif vol_num is not None:
            reasons.append(f"El volumen estimado es de unas {vol_num:,} búsquedas al mes.")
        reasons.append(f"Lo que rankea ahora son sobre todo piezas tipo {kind}, de unas {target_words} palabras.")
        if opportunity == "easy":
            reasons.append("Hay dominios flojos en autoridad: un artículo más útil puede entrar.")
        elif opportunity == "medium":
            reasons.append("El SERP está mixto: uno o dos dominios débiles dejan hueco.")
        strength = competitor_strength_line(avg_dr, brand_dr, english=False)
        if strength:
            reasons.append(strength)
    headline = reasons[0] if reasons else (keyword or "")
    return {
        "headline": headline,
        "reasons": reasons,
        "gap_status": gap_status,
        "content_type": content_type,
        "target_word_count": target_words,
        "volume": volume,
        "position": position,
        "opportunity": opportunity,
    }


def ahrefs_avg_dr(values: Sequence[Any], *, min_samples: int = 3) -> Optional[float]:
    """Average only real Ahrefs DRs. Ignore empty / all-100 DFS fallbacks."""
    nums: List[float] = []
    for raw in values or []:
        try:
            n = float(raw)
        except (TypeError, ValueError):
            continue
        if 0 <= n <= 100:
            nums.append(n)
    if len(nums) < max(1, int(min_samples)):
        return None
    return round(sum(nums) / len(nums), 1)


def lookup_authority(ranks: Dict[str, Any], domain: str) -> Optional[float]:
    host = host_from_url(domain)
    if not host or not isinstance(ranks, dict):
        return None
    if host in ranks and ranks[host] is not None:
        try:
            return float(ranks[host])
        except (TypeError, ValueError):
            return None
    for key, val in ranks.items():
        other = host_from_url(str(key))
        if other and (other == host or other.endswith("." + host) or host.endswith("." + other)):
            try:
                return float(val) if val is not None else None
            except (TypeError, ValueError):
                return None
    return None


def sanitize_justification(
    analysis: Dict[str, Any],
    *,
    brand_dr: Optional[float] = None,
) -> Dict[str, Any]:
    """Rewrite old DR lines and drop bogus 'DR medio ... 100' from DFS fallbacks."""
    out = dict(analysis or {})
    just = dict(out.get("justification") or {})
    if out.get("dr_source") != "ahrefs" and out.get("avg_dr") in (100, 100.0, "100"):
        out["avg_dr"] = None
    elif out.get("avg_dr") is not None and out.get("dr_source") != "ahrefs":
        if _score_100(out.get("avg_dr")) is not None:
            out["dr_source"] = "ahrefs"
    use_brand = brand_dr if brand_dr is not None else out.get("brand_dr")
    own = _score_100(use_brand)
    if own is not None:
        out["brand_dr"] = own
    blob = " ".join(str(r) for r in (just.get("reasons") or []) if r)
    english = bool(re.search(r"\b(search volume|already appears|competing here|average)\b", blob, re.I))
    strength = None
    if out.get("dr_source") == "ahrefs" and out.get("avg_dr") is not None:
        strength = competitor_strength_line(out.get("avg_dr"), own, english=english)
    reasons: List[str] = []
    inserted = False
    for raw in just.get("reasons") or []:
        if not isinstance(raw, str):
            continue
        if _OLD_DR_REASON.search(raw) or _FAKE_DR_REASON.search(raw):
            if strength and not inserted:
                reasons.append(strength)
                inserted = True
            continue
        if _ZERO_VOL_REASON.search(raw):
            reasons.append(
                "Estimated from 50 searches per month."
                if raw.lower().startswith("search")
                else "Estimado desde 50 búsquedas al mes."
            )
            continue
        reasons.append(raw)
    if strength and not inserted:
        reasons.append(strength)
    just["reasons"] = reasons
    headline = str(just.get("headline") or "")
    if headline and (
        _FAKE_DR_REASON.search(headline)
        or _OLD_DR_REASON.search(headline)
        or _ZERO_VOL_REASON.search(headline)
    ):
        just["headline"] = reasons[0] if reasons else just["headline"]
    if just.get("volume") in (0, "0", 0.0):
        just["volume"] = None
    out["justification"] = just
    return out


def pack_keyword_analysis(
    *,
    keyword: str,
    brand_host: str,
    brand_name: str,
    english: bool,
    volume: Optional[int],
    urls: Sequence[Dict[str, Any]],
    page_texts: Optional[Dict[str, str]] = None,
    authorities: Optional[Iterable[Any]] = None,
    ahrefs_drs: Optional[Sequence[Any]] = None,
    brand_dr: Optional[float] = None,
) -> Dict[str, Any]:
    serp = analyze_serp_pages(urls, page_texts)
    position = brand_serp_position(brand_host, urls)
    gap = gap_status_from_position(position)
    scored = opportunity_from_top10(authorities or [])
    avg_dr = ahrefs_avg_dr(ahrefs_drs or [])
    own = _score_100(brand_dr)
    just = build_justification(
        keyword=keyword,
        english=english,
        volume=volume,
        gap_status=gap,
        position=position,
        content_type=serp["content_type"],
        target_words=serp["target_word_count"],
        avg_dr=avg_dr,
        opportunity=scored.get("opportunity_status"),
        brand_name=brand_name,
        brand_dr=own,
    )
    return {
        "keyword": keyword,
        "volume": volume,
        "gap_status": gap,
        "brand_position": position,
        "content_type": serp["content_type"],
        "target_word_count": serp["target_word_count"],
        "avg_word_count": serp["avg_word_count"],
        "parsed_pages": serp["parsed_pages"],
        "avg_dr": avg_dr,
        "brand_dr": own,
        "dr_source": "ahrefs" if avg_dr is not None else None,
        "opportunity": scored.get("opportunity_status"),
        "top_urls": serp["pages"],
        "justification": just,
    }
