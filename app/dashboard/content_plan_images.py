"""
Imágenes demo para el plan de contenidos (admin): solo post GMB (titular + CTA en imagen).
Usa Images API con gpt-image-2 (configurable vía OPENAI_CONTENT_PLAN_IMAGE_MODEL).
"""
from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

_DEFAULT_IMAGE_MODEL = "gpt-image-2"


def _clip(s: str, n: int) -> str:
    t = (s or "").replace("\n", " ").strip()
    return t[:n] if t else ""


def _image_model() -> str:
    return (os.getenv("OPENAI_CONTENT_PLAN_IMAGE_MODEL") or _DEFAULT_IMAGE_MODEL).strip()


def _image_quality() -> str:
    q = (os.getenv("CONTENT_PLAN_IMAGE_QUALITY") or "low").strip().lower()
    allowed = {"low", "medium", "high", "standard", "hd", "auto"}
    return q if q in allowed else "low"


def _gmb_prompt(brand: str, domain: str, title: str, subtitle: str, objective: str) -> str:
    return (
        "Square 1:1 graphic for a Google Business Profile post. Must show TWO readable text blocks in Spanish: "
        "(1) a bold HEADLINE (max 7 words) summarizing the offer or news; "
        "(2) a separate CTA line (max 5 words) like “Llamá hoy”, “Reservá online”, “Pedí presupuesto”. "
        "Large typography, high contrast, simple icon or clean photo-style illustration, plenty of whitespace. "
        "No paragraphs, no bullet lists, no tiny legal text. "
        "Do NOT draw any company logo, seal, crest, app icon, or fictional brand mark — you do not have the real logo and inventing one is wrong. "
        "Plain text name in a small corner is OK if subtle. "
        f"Headline topic: {_clip(title, 70)}. Context: {_clip(subtitle, 90)}. Extra angle: {_clip(objective, 80)}. "
        f"Business name small plain text only (optional): {_clip(brand or domain, 45)}."
    )


def _generate_one(client, *, model: str, prompt: str, size: str, quality: str) -> tuple[str, str]:
    """
    GPT Image (gpt-image-*) no acepta response_format (siempre devuelve b64_json).
    DALL·E 2/3 sí usa response_format; no mezclar con output_format de GPT Image.
    """
    ml = (model or "").lower()
    kwargs: Dict[str, Any] = {
        "model": model,
        "prompt": prompt,
        "size": size,
        "quality": quality,
        "n": 1,
    }
    if "dall-e" in ml:
        kwargs["response_format"] = "b64_json"
        mime = "image/png"
    else:
        kwargs["output_format"] = "jpeg"
        mime = "image/jpeg"
    resp = client.images.generate(**kwargs)
    if not resp.data:
        raise ValueError("empty images response")
    item = resp.data[0]
    b64 = getattr(item, "b64_json", None) or ""
    if not b64:
        raise ValueError("missing b64_json")
    return mime, b64


def attach_visual_assets_to_plan(
    ideas: List[Dict[str, Any]],
    *,
    brand_display: str,
    domain: str,
) -> Dict[str, Any]:
    """
    Agrega `visual_assets` solo a ideas gmb (un JPEG con titular + CTA).
    Requiere OPENAI_API_KEY; si falta, retorna meta sin mutar ideas.
    """
    out_meta: Dict[str, Any] = {
        "attempted": False,
        "model": _image_model(),
        "generated": 0,
        "errors": [],
    }
    errors: List[str] = out_meta["errors"]

    try:
        from app.setup.ai_logic import _client

        client = _client()
    except ValueError as e:
        out_meta["skipped_reason"] = str(e)
        return out_meta

    model = _image_model()
    quality = _image_quality()
    out_meta["attempted"] = True
    out_meta["quality"] = quality

    for idea in ideas:
        if not isinstance(idea, dict):
            continue
        ch = str(idea.get("channel") or "")
        idea_id = str(idea.get("idea_id") or "")
        title = str(idea.get("title") or "")
        subtitle = str(idea.get("subtitle") or "")
        objective = str(idea.get("objective") or "")
        brand = (brand_display or domain or "brand").strip()

        assets: List[Dict[str, Any]] = []

        def push_asset(kind: str, mime: str, b64: str, slide_index: Optional[int] = None) -> None:
            row: Dict[str, Any] = {
                "kind": kind,
                "mime": mime,
                "data_base64": b64,
            }
            if slide_index is not None:
                row["slide_index"] = slide_index
            assets.append(row)

        if ch == "gmb":
            try:
                prompt = _gmb_prompt(brand, domain, title, subtitle, objective)
                mime, b64 = _generate_one(
                    client,
                    model=model,
                    prompt=prompt,
                    size="1024x1024",
                    quality=quality,
                )
                push_asset("gmb_post_image", mime, b64)
            except Exception as e:
                msg = f"{idea_id or ch} post: {e}"
                logger.warning("content_plan image gen: %s", msg)
                errors.append(msg[:500])
        else:
            continue

        if assets:
            idea["visual_assets"] = assets
            out_meta["generated"] += len(assets)

    return out_meta
