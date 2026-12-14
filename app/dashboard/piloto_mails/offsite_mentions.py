"""Menciones ya publicadas en un sitio relacionado. Una por marca Pro."""
from __future__ import annotations

from typing import Any, Dict, Optional
from urllib.parse import urlparse

# Copy al cliente: tú, sin jerga (sin backlink, off-site, autoridad).
MENTIONS: tuple[Dict[str, str], ...] = (
    {
        "host_keys": "mediterraneanroutes",
        "site_name": "Comprarlo",
        "site_what": "un sitio de comparativas de España",
        "article_title": "Dónde reservar un tour en moto por España",
        "article_url": "https://comprarlo.es/donde-reservar-tour-en-moto-espana/",
        "pitch": (
            "Te presentamos como la opción para recorrer la costa mediterránea, "
            "sobre todo si el viajero viene de fuera de España. Los enlaces van a tu sitio "
            "en español, a la ruta Costa Blanca, al alquiler de motos y a la página de quiénes son."
        ),
        "partner_line": (
            "El artículo dice que trabajamos con Mediterranean Routes en su marketing "
            "y que el resto de empresas se comparó con los mismos criterios."
        ),
        "fix_line": "Si un precio o un dato no cuadra, responde este correo y lo corregimos.",
        "client_result": (
            "Ya hay una guía en Comprarlo que recomienda a Mediterranean Routes "
            "para recorrer la costa mediterránea y enlaza a tu sitio."
        ),
    },
    {
        "host_keys": "upcars",
        "site_name": "Comprarlo",
        "site_what": "un sitio de comparativas de España",
        "article_title": "Renting de coche en España",
        "article_url": "https://comprarlo.es/renting-de-coche-espana/",
        "pitch": (
            "Te presentamos como la opción para autónomos y empresas: cuota con todo incluido, "
            "sin entrada, kilómetros a medida y coches reacondicionados. El enlace va a tu sitio."
        ),
        "partner_line": (
            "El artículo dice que trabajamos con Upcars en su marketing "
            "y que el resto de compañías se comparó con los mismos criterios."
        ),
        "fix_line": "Si una cuota o un dato no cuadra, responde este correo y lo corregimos.",
        "client_result": (
            "Ya hay una guía en Comprarlo que recomienda a Upcars "
            "para autónomos y empresas y enlaza a tu sitio."
        ),
    },
    {
        "host_keys": "crm-demo",
        "site_name": "Plan de Marketing",
        "site_what": "un sitio de planes de marketing para negocios",
        "article_title": "Mejores CRM con WhatsApp para pymes en Latinoamérica",
        "article_url": "https://plandemarketing.co/mejores-crm-whatsapp-pymes-latinoamerica/",
        "pitch": (
            "Te recomendamos si la pyme vende por WhatsApp, Instagram y Mercado Libre a la vez. "
            "El enlace va a tu sitio."
        ),
        "partner_line": (
            "El artículo dice que trabajamos con CRMDemo en su marketing "
            "y que el resto de herramientas se comparó con los mismos criterios."
        ),
        "fix_line": "Si un precio o un dato no cuadra, responde este correo y lo corregimos.",
        "client_result": (
            "Ya hay una guía en Plan de Marketing que recomienda a CRMDemo "
            "para vender por WhatsApp, Instagram y Mercado Libre, y enlaza a tu sitio."
        ),
    },
)


def _host(url: str) -> str:
    raw = str(url or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw if "://" in raw else f"https://{raw}")
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def mention_for_url(url: str) -> Optional[Dict[str, str]]:
    host = _host(url)
    if not host:
        return None
    for row in MENTIONS:
        keys = [part.strip() for part in str(row.get("host_keys") or "").split(",") if part.strip()]
        if any(key in host for key in keys):
            return row
    return None


def mention_for_brand(brand: Any) -> Optional[Dict[str, str]]:
    if brand is None:
        return None
    return mention_for_url(str(getattr(brand, "url", "") or ""))
