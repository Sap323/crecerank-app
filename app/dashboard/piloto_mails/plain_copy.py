"""Copy en lenguaje simple para recomendaciones del piloto / GEO.

Regla: títulos y textos que ve el cliente sin jerga técnica ni abreviaturas
(GA4, GSC, Bing Webmaster, msvalidate, DNS, schema, etc.). Tú, no vos.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

# Checks que el cliente (o su equipo) debe hacer fuera de CreceRank.
CLIENT_OWNED_CHECK_IDS = frozenset(
    {
        "ga4_connected",
        "ga4",
        "gsc",
        "bing_webmaster",
        "conversion_events",
    }
)

# title / summary_fail / summary_pass / detail / howto (pasos claros si lo hace el cliente)
PLAIN_CHECKS: Dict[str, Dict[str, str]] = {
    "ga4": {
        "title": "Medir las visitas del sitio",
        "summary_fail": "No vimos una herramienta de medición de visitas en la página de inicio.",
        "summary_pass": "El sitio ya mide visitas (herramienta de analítica detectada).",
        "detail": "Sirve para saber cuánta gente llega y desde dónde, incluidas las respuestas de las IAs.",
        "howto": (
            "Qué es: un contador de visitas del sitio (el de Google es el más usado).\n"
            "Por qué importa: sin eso no puedes ver si las IAs te mandan tráfico.\n"
            "Cómo hacerlo: 1) Entra a analytics.google.com con la cuenta de Google del negocio. "
            "2) Crea una propiedad para tu sitio si aún no tienes. "
            "3) Copia el código que te dan e instálalo en todas las páginas (o pídeselo a quien administra la web). "
            "4) En CreceRank, en el panel de la marca, pulsa conectar Google Analytics."
        ),
    },
    "ga4_connected": {
        "title": "Conectar las visitas del sitio a CreceRank",
        "summary_fail": "Todavía no conectaste la medición de visitas con CreceRank.",
        "summary_pass": "Las visitas del sitio ya están conectadas a CreceRank.",
        "detail": "Así podemos mostrarte cuánto tráfico llega desde ChatGPT y otras IAs.",
        "howto": (
            "Qué es: un enlace de solo lectura entre tu medición de visitas y CreceRank.\n"
            "Por qué importa: sin ese enlace no vemos cuántas personas llegan desde las IAs.\n"
            "Cómo hacerlo: 1) Entra a CreceRank con la cuenta del negocio. "
            "2) Abre el panel de tu marca. "
            "3) Pulsa el botón de Google Analytics y autoriza el acceso. "
            "4) Elige la propiedad correcta del sitio. Puedes quitar el acceso cuando quieras."
        ),
    },
    "gsc": {
        "title": "Registrar el sitio en el buscador de Google",
        "summary_fail": (
            "Desde afuera no pudimos confirmar el registro en Google. "
            "Si ya lo hiciste de otra forma, puede no verse; si no, conviene registrarlo."
        ),
        "summary_pass": "El sitio aparece registrado en el buscador de Google.",
        "detail": "Te da datos de búsqueda y ayuda a que Google entienda tu sitio; no sube solo la visibilidad en IA.",
        "howto": (
            "Qué es: la herramienta gratis de Google para dueños de sitios (Search Console).\n"
            "Por qué importa: ves qué buscan las personas y si Google lee bien tus páginas.\n"
            "Cómo hacerlo: 1) Entra a search.google.com/search-console. "
            "2) Añade la dirección de tu sitio. "
            "3) Confirma que eres el dueño con el método que te ofrezca Google (a veces basta con Analytics). "
            "4) Envía el mapa del sitio cuando te lo pida."
        ),
    },
    "bing_webmaster": {
        "title": "Registrar el sitio en el buscador de Microsoft",
        "summary_fail": (
            "Desde afuera no pudimos confirmar el registro en el buscador de Microsoft. "
            "Si ya lo hiciste de otra forma, puede no verse; si no, conviene registrarlo."
        ),
        "summary_pass": "El sitio aparece registrado en el buscador de Microsoft.",
        "detail": "ChatGPT se apoya mucho en ese buscador: conviene tener el sitio bien registrado ahí.",
        "howto": (
            "Qué es: la herramienta gratis de Microsoft para dueños de sitios (el equivalente a la de Google).\n"
            "Por qué importa: ChatGPT usa ese buscador; si tu sitio no está registrado, es más difícil que te encuentre y te cite.\n"
            "Cómo hacerlo: 1) Entra a bing.com/webmasters e inicia sesión con una cuenta Microsoft. "
            "2) Añade la dirección de tu sitio. "
            "3) Si ya tienes el sitio en Google, a veces puedes importarlo en un clic. "
            "4) Si no, confirma que eres el dueño con el método que te ofrezcan. "
            "5) Envía el mapa del sitio."
        ),
    },
    "conversion_events": {
        "title": "Marcar las acciones importantes del sitio",
        "summary_fail": "Falta marcar como importantes acciones como pedir presupuesto, comprar o contactar.",
        "summary_pass": "Las acciones clave del sitio ya están marcadas para medirlas.",
        "detail": "Así sabes si el tráfico desde IAs termina en consultas o ventas.",
        "howto": (
            "Qué es: decirle a la medición de visitas qué cuenta como éxito (pedido, compra, formulario).\n"
            "Por qué importa: sin eso solo ves visitas, no si convierten.\n"
            "Cómo hacerlo: 1) Entra a la medición de visitas de Google del negocio. "
            "2) Ve a Eventos o Conversiones. "
            "3) Marca como conversión el envío de formulario, el clic en WhatsApp o la compra. "
            "4) Si no sabes hacerlo, pídeselo a quien administra la web o a CreceRank."
        ),
    },
    "h1_tag": {
        "title": "Un solo título principal claro en la home",
        "summary_fail": "La home no tiene un título principal claro, o tiene varios.",
        "summary_pass": "La home tiene un solo título principal claro.",
        "detail": "Ese título ayuda a personas e IAs a entender de qué trata el negocio en un vistazo.",
        "howto": "",
    },
    "about_page": {
        "title": "Publicar una página Sobre nosotros",
        "summary_fail": "No encontramos una página Sobre nosotros enlazada desde la home.",
        "summary_pass": "Hay una página Sobre nosotros visible.",
        "detail": "Las IAs confían más en marcas que cuentan quiénes son, trayectoria y contacto.",
        "howto": (
            "Qué es: una página que explica quién es la empresa, a quién ayuda y cómo contactarla.\n"
            "Por qué importa: sin eso las IAs dudan de la marca y citan menos.\n"
            "Cómo hacerlo: 1) Crea la página en tu web (Sobre nosotros / Quiénes somos). "
            "2) Cuenta historia, equipo, zona y contacto. "
            "3) Enlázala desde el menú o el pie de todas las páginas."
        ),
    },
    "blog_presence": {
        "title": "Publicar un blog con guías útiles",
        "summary_fail": "No encontramos un blog con artículos que las IAs puedan citar.",
        "summary_pass": "Hay un blog visible con artículos.",
        "detail": "Las guías y casos dan a las IAs material concreto para recomendarte.",
        "howto": (
            "Qué es: una sección de artículos (guías, dudas frecuentes, casos) en tu propio sitio.\n"
            "Por qué importa: sin contenido propio, las IAs citan a otros.\n"
            "Cómo hacerlo: 1) Activa o crea la sección Blog. "
            "2) Publica guías que respondan lo que pregunta tu cliente. "
            "3) Enlaza el blog desde el menú."
        ),
    },
    "blog_authors": {
        "title": "Mostrar quién escribe cada artículo",
        "summary_fail": "Los artículos no muestran bien al autor (nombre, foto y bio).",
        "summary_pass": "Los artículos muestran autor con ficha clara.",
        "detail": "Nombre, foto corta y bio suben la confianza de quien lee y de las IAs.",
        "howto": (
            "Qué es: la ficha de la persona que firma el artículo.\n"
            "Por qué importa: sin autor real baja la credibilidad.\n"
            "Cómo hacerlo: 1) Elige un autor real del equipo. "
            "2) Añade nombre, foto y 2–3 líneas de bio. "
            "3) Repítelo en cada artículo del blog."
        ),
    },
    "internal_linking": {
        "title": "Enlazar mejor las páginas entre sí",
        "summary_fail": "La home tiene pocos enlaces a otras páginas del mismo sitio.",
        "summary_pass": "La home enlaza bien a otras páginas del sitio.",
        "detail": "Más enlaces internos ayudan a personas e IAs a encontrar tus servicios.",
        "howto": "",
    },
}


def plain_check(check_id: str) -> Dict[str, str]:
    return dict(PLAIN_CHECKS.get(str(check_id or "").strip(), {}) or {})


def plain_title(check_id: str, fallback: str = "") -> str:
    row = plain_check(check_id)
    return str(row.get("title") or fallback or check_id).strip()


def plain_summary(check_id: str, *, ok: bool, fallback: str = "") -> str:
    row = plain_check(check_id)
    key = "summary_pass" if ok else "summary_fail"
    return str(row.get(key) or fallback or "").strip()


def plain_detail(check_id: str, fallback: str = "") -> str:
    row = plain_check(check_id)
    return str(row.get("detail") or fallback or "").strip()


def plain_howto(check_id: str) -> str:
    return str(plain_check(check_id).get("howto") or "").strip()


def is_client_owned_check(check_id: str) -> bool:
    return str(check_id or "").strip() in CLIENT_OWNED_CHECK_IDS


def client_facing_result(
    check_id: str,
    *,
    summary: str = "",
    owner_only: bool = False,
) -> str:
    """Texto listo para mail / piloto: qué pasa + howto si lo hace el cliente."""
    from app.dashboard.piloto_mails.owner_only import OWNER_ONLY_NOTE

    bits = []
    summ = (summary or plain_summary(check_id, ok=False)).strip()
    detail = plain_detail(check_id)
    howto = plain_howto(check_id) if owner_only or is_client_owned_check(check_id) else ""
    if summ:
        bits.append(summ)
    if detail and detail.lower() not in summ.lower():
        bits.append(detail)
    if howto:
        bits.append(howto)
    if owner_only or is_client_owned_check(check_id):
        if OWNER_ONLY_NOTE.lower() not in "\n".join(bits).lower():
            bits.append(OWNER_ONLY_NOTE)
    return "\n\n".join(bits).strip()


def apply_plain_to_check_row(row: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Reescribe title/summary/detail de un check GEO si hay copy plano."""
    out = dict(row or {})
    cid = str(out.get("id") or out.get("check_id") or "").strip()
    if not cid or cid not in PLAIN_CHECKS:
        return out
    ok = bool(out.get("ok")) or str(out.get("status") or "").lower() == "pass"
    out["title"] = plain_title(cid, str(out.get("title") or ""))
    out["summary"] = plain_summary(cid, ok=ok, fallback=str(out.get("summary") or ""))
    out["detail"] = plain_detail(cid, fallback=str(out.get("detail") or ""))
    if is_client_owned_check(cid):
        out["owner_only"] = True
    return out
