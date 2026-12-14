"""Versión y zip de la extensión Chrome (un solo origen: la carpeta del manifiesto)."""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_FALLBACK_VERSION = "0.1.18"
_SKIP_NAMES = {".ds_store", "thumbs.db"}


def chatgpt_ad_capture_dir() -> Path:
    return _ROOT / "chrome-extension" / "chatgpt-ad-capture"


def chatgpt_ad_capture_extension_version() -> str:
    manifest = chatgpt_ad_capture_dir() / "manifest.json"
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        version = str(data.get("version") or "").strip()
        if version:
            return version
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        pass
    return _FALLBACK_VERSION


def build_chatgpt_ad_capture_zip() -> bytes:
    """Empaqueta la carpeta fuente. No usar zips estáticos: se quedan en una versión vieja."""
    source = chatgpt_ad_capture_dir()
    if not source.is_dir():
        raise FileNotFoundError(str(source))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(source.rglob("*")):
            if not path.is_file():
                continue
            if path.suffix.lower() == ".zip":
                continue
            if path.name.lower() in _SKIP_NAMES:
                continue
            if "__pycache__" in path.parts:
                continue
            arcname = f"chatgpt-ad-capture/{path.relative_to(source).as_posix()}"
            zf.write(path, arcname)
    payload = buf.getvalue()
    if not payload:
        raise FileNotFoundError("zip de extensión vacío")
    return payload
