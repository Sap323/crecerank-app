"""Normalización de teléfono móvil según ISO → código de marcación."""
from __future__ import annotations

import re
from typing import Optional, Tuple

# Mismos países que app/setup/ai_logic.COUNTRY_NAMES
COUNTRY_DIAL_CODES: dict[str, str] = {
    "AR": "54",
    "BO": "591",
    "BR": "55",
    "CA": "1",
    "CL": "56",
    "CO": "57",
    "CR": "506",
    "CU": "53",
    "EC": "593",
    "ES": "34",
    "SV": "503",
    "GT": "502",
    "HN": "504",
    "IE": "353",
    "MX": "52",
    "NI": "505",
    "PA": "507",
    "PY": "595",
    "PE": "51",
    "PR": "1",
    "DO": "1",
    "US": "1",
    "UY": "598",
    "VE": "58",
}


def dial_code_for_country(country_iso: str) -> Optional[str]:
    cc = (country_iso or "").strip().upper()[:2]
    if not cc:
        return None
    return COUNTRY_DIAL_CODES.get(cc)


def normalize_local_phone_input(raw: str) -> str:
    """Solo dígitos del número local (sin prefijo internacional)."""
    digits = re.sub(r"\D", "", raw or "")
    if digits.startswith("00"):
        digits = digits[2:]
    return digits.lstrip("0")


def normalize_phone_e164(country_iso: str, local_input: str) -> Tuple[Optional[str], Optional[str]]:
    """
    Devuelve (e164, error). e164 incluye '+' y código de país.
    local_input es lo que ingresa el usuario (sin prefijo de país).
    """
    dial = dial_code_for_country(country_iso)
    if not dial:
        return None, "País no válido para teléfono."
    local = normalize_local_phone_input(local_input)
    if not local:
        return None, "Ingresa tu número de celular."
    if len(local) < 6:
        return None, "El número de celular es demasiado corto."
    if len(local) > 14:
        return None, "El número de celular es demasiado largo."
    full = f"+{dial}{local}"
    if len(re.sub(r"\D", "", full)) > 15:
        return None, "El número de celular no es válido."
    return full, None


def whatsapp_url_for_e164(e164: str) -> str:
    digits = re.sub(r"\D", "", e164 or "")
    return f"https://wa.me/{digits}" if digits else ""
