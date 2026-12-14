"""Logo de marca blanca: se guarda como PNG chico para el membrete del PDF."""
from __future__ import annotations

from io import BytesIO

MAX_LOGO_BYTES = 1_500_000


def normalize_white_label_logo(raw: bytes) -> bytes:
    if not raw:
        raise ValueError("Elegí un archivo de imagen.")
    if len(raw) > MAX_LOGO_BYTES:
        raise ValueError("El logo pesa demasiado. Usá una imagen de hasta 1,5 MB.")
    from PIL import Image, UnidentifiedImageError

    try:
        image = Image.open(BytesIO(raw))
        image.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("El archivo no es una imagen PNG, JPG o WebP.") from exc
    image = image.convert("RGBA")
    image.thumbnail((800, 320))
    out = BytesIO()
    image.save(out, format="PNG")
    data = out.getvalue()
    if not data or len(data) > MAX_LOGO_BYTES:
        raise ValueError("No se pudo guardar el logo.")
    return data
