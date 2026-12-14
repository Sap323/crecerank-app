"""
Estado aproximado de crawlers de IA según robots.txt (User-agent + Disallow: /).
No reemplaza un parser completo de robots; sirve para el panel GEO.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

# (user-agent literal en robots.txt, clave i18n para plataforma)
AI_CRAWLERS: List[tuple[str, str]] = [
    ("GPTBot", "openai"),
    ("OAI-SearchBot", "openai_search"),
    ("ClaudeBot", "anthropic"),
    ("PerplexityBot", "perplexity"),
    ("Google-Extended", "google_gemini"),
    ("Bingbot", "bing"),
    ("Bytespider", "tiktok"),
    ("CCBot", "commoncrawl"),
    ("Applebot-Extended", "apple"),
]


def _extract_ua_block(text: str, ua_literal: str) -> Optional[str]:
    esc = re.escape(ua_literal)
    pat = rf"(?is)^\s*User-agent:\s*{esc}\s*\r?\n(.*?)(?=^\s*User-agent:|\Z)"
    m = re.search(pat, text)
    return m.group(1) if m else None


def _block_disallows_root(block: str) -> bool:
    if not (block or "").strip():
        return False
    for raw in block.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        low = line.lower()
        if low.startswith("disallow:"):
            path = line.split(":", 1)[1].strip().split("#")[0].strip()
            if path == "/" or path == "/*":
                return True
    return False


def build_ai_crawler_access(robots_txt: str) -> List[Dict[str, Any]]:
    """
    Devuelve lista { crawler, platform_key, status } con status allowed | blocked | unknown.
    """
    t = (robots_txt or "").strip()
    if not t or "user-agent" not in t.lower():
        return [
            {"crawler": c, "platform_key": pk, "status": "unknown"}
            for c, pk in AI_CRAWLERS
        ]

    star_block = _extract_ua_block(t, "*")

    out: List[Dict[str, Any]] = []
    for ua, pk in AI_CRAWLERS:
        spec = _extract_ua_block(t, ua)
        block = spec if spec is not None else star_block
        if spec is None and star_block is None:
            out.append({"crawler": ua, "platform_key": pk, "status": "unknown"})
            continue
        body = block or ""
        if _block_disallows_root(body):
            out.append({"crawler": ua, "platform_key": pk, "status": "blocked"})
        else:
            out.append({"crawler": ua, "platform_key": pk, "status": "allowed"})

    return out
