"""
Contexto del sitio para el plan de contenidos: texto on-page (DataForSEO content_parsing)
y semillas de búsqueda alineadas al negocio (no usar solo el dominio como keyword).
"""
from __future__ import annotations

import re
from typing import List, Optional, Set, Tuple
from urllib.parse import urlparse

_STOP = frozenset(
    """
    el la los las un una unos unas de del al y o en con por para sin sobre entre
    que como más muy todo todos esta este estos es son fue ser ha he sido está
    the and or with from into your our their this that these those you we they
    a an of to in on at by for as is are was were be been being have has had
    """.split()
)


def home_url_from_brand_url(url: str) -> str:
    u = (url or "").strip()
    if not u:
        return ""
    if not u.startswith(("http://", "https://")):
        u = "https://" + u.lstrip("/")
    try:
        p = urlparse(u)
        host = (p.netloc or "").split("@")[-1].split(":")[0].lower()
        if not host:
            return ""
        return f"{p.scheme or 'https'}://{host}/"
    except Exception:
        return ""


def _domain_stop_tokens(domain: str) -> Set[str]:
    d = (domain or "").strip().lower().replace("www.", "")
    out: Set[str] = set()
    for part in d.replace("-", " ").replace(".", " ").split():
        p = part.strip()
        if len(p) >= 2:
            out.add(p)
    for part in d.split("."):
        p = part.strip()
        if len(p) >= 2:
            out.add(p)
    out.update({"http", "https", "www", "com", "ar", "mx", "net", "org", "io", "app"})
    return out


def _words(s: str) -> List[str]:
    return [w for w in re.split(r"[^\wàáéíóúüñ]+", (s or "").lower()) if len(w) >= 3]


def extract_seeds_from_markdown(md: str, domain: str, *, max_seeds: int = 28) -> List[str]:
    """Frases cortas desde markdown on-page (headers, negritas, primer bloque)."""
    raw = (md or "").strip()
    if not raw:
        return []
    dom_toks = _domain_stop_tokens(domain)
    cut = raw[:14000]
    seeds: List[str] = []
    seen: Set[str] = set()

    def push(phrase: str) -> None:
        t = re.sub(r"\s+", " ", (phrase or "").strip())
        if len(t) < 6 or len(t) > 90:
            return
        tl = t.lower()
        if tl in seen:
            return
        if any(d in tl for d in dom_toks if len(d) >= 4):
            return
        bad = sum(1 for w in _words(t) if w in dom_toks)
        if bad >= max(1, len(_words(t)) // 2):
            return
        seen.add(tl)
        seeds.append(t)

    for m in re.finditer(r"^#{1,3}\s+(.+)$", cut, flags=re.MULTILINE):
        push(m.group(1).strip(" #"))
    for m in re.finditer(r"\*\*([^*]{6,90})\*\*", cut):
        push(m.group(1).strip())
    # primer párrafo sustancial (sin # al inicio de línea)
    para = []
    for line in cut.split("\n"):
        if line.strip().startswith("#"):
            continue
        if line.strip().startswith("|"):
            continue
        t = line.strip()
        if len(t) > 40:
            para.append(t)
        if sum(len(x) for x in para) > 600:
            break
    blob = " ".join(para)[:900]
    for chunk in re.split(r"[.!?]\s+", blob):
        push(chunk.strip())

    return seeds[:max_seeds]


def significant_tokens_from_seeds(seeds: List[str], ahrefs_keywords: List[str], *, max_tokens: int = 40) -> Set[str]:
    toks: Set[str] = set()
    for s in list(seeds or []) + list(ahrefs_keywords or []):
        for w in _words(s):
            if w in _STOP or len(w) < 4:
                continue
            toks.add(w)
    if len(toks) <= max_tokens:
        return toks
    ordered = sorted(toks, key=lambda x: (-len(x), x))
    return set(ordered[:max_tokens])


def build_onpage_excerpt_for_prompt(md: str, *, max_chars: int = 3200) -> str:
    s = re.sub(r"```[\s\S]*?```", " ", md or "")
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"\s+", " ", s).strip()
    if not s:
        return "(sin texto on-page: configurá DataForSEO on-page / URL accesible.)"
    return s[:max_chars]


def fallback_search_phrases_from_prompts(
    prompt_rows: List[Tuple[str, str]],
    brand_display_name: str,
    *,
    max_phrases: int = 6,
) -> List[str]:
    """Último recurso: frases desde prompts y nombre comercial (nunca «temas relacionados al dominio»)."""
    out: List[str] = []
    seen: Set[str] = set()
    name = (brand_display_name or "").strip()
    if name and len(name) >= 3:
        t = _clean_phrase(name)
        if len(t) >= 6 and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t[:80])
    for _, txt in prompt_rows or []:
        for chunk in re.split(r"[.?\n]+", (txt or "").strip()):
            t = _clean_phrase(chunk)
            if len(t) < 12 or len(t) > 88:
                continue
            tl = t.lower()
            if tl in seen:
                continue
            seen.add(tl)
            out.append(t)
            if len(out) >= max_phrases:
                return out
    return out


def _clean_phrase(s: str) -> str:
    t = re.sub(r'[\"<>«»]', " ", s or "")
    t = " ".join(t.split())
    return t.strip()
