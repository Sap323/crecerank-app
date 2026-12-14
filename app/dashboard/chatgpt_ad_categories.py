"""Clasificación determinista de creativos según el contenido del anuncio."""
from __future__ import annotations

import re
import unicodedata
from typing import Any
from urllib.parse import urlsplit


def _normalized(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()


# El orden prioriza categorías específicas antes de mercados más amplios.
CATEGORY_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("hoteles", ("hotel", "hospedaje", "hospedate", "alojamiento", "resort", "booking com", "airbnb", "trivago")),
    ("vuelos", ("aerolinea", "airline", "vuelo", "vuelos", "volaris", "aeromexico", "iberia")),
    ("comida_domicilio", ("uber eats", "rappi", "delivery de comida", "comida a domicilio")),
    ("restaurantes", ("restaurante", "restaurant", "reservar mesa", "opentable")),
    ("supermercados", ("supermercado", "despensa", "walmart", "carrefour", "plaza vea", "lider")),
    ("farmacias", ("farmacia", "medicamento", "inkafarma", "farmacity", "farmashop")),
    ("dental", ("dentista", "dental", "invisalign", "ortodoncia", "brackets")),
    ("optica", ("optica", "lentes graduados", "anteojos", "examen de la vista")),
    ("salud", ("hospital", "clinica", "medico", "doctor", "laboratorio", "analisis clinico")),
    ("suplementos", ("suplemento", "proteina en polvo", "vitamina", "creatina")),
    ("gimnasios", ("gimnasio", "fitness", "calisthenics", "betterme", "smart fit", "basic fit")),
    ("mascotas", ("mascota", "veterin", "croquetas", "petco", "puppis")),
    ("bebes", ("bebe", "pañal", "carriola", "cochecito", "silla para auto")),
    ("maternidad", ("maternidad", "parto", "dar a luz")),
    ("perfumes", ("perfume", "fragancia")),
    ("cuidado_cabello", ("cabello", "hair styling", "glamorous hair", "shampoo", "olaplex", "tymo")),
    ("belleza", ("skincare", "maquillaje", "facial", "glow workout", "protector solar facial", "cosmet")),
    ("moda", ("ropa", "tenis", "zapatillas", "trainer", "suede", "vestido", "shein", "fashion")),
    ("joyeria", ("joyeria", "anillo", "diamante")),
    ("relojes", ("reloj", "apple watch", "smartwatch")),
    ("videojuegos", ("videojuego", "playstation", "xbox", "nintendo", "consola")),
    ("juguetes", ("juguete", "lego")),
    ("electronica", ("laptop", "celular", "movil", "audifono", "smartphone", "tablet")),
    ("electrodomesticos", ("lavadora", "refrigerador", "electrodomestico")),
    ("cocina", ("freidora de aire", "bateria de cocina", "kitchenaid")),
    ("colchones", ("colchon", "luuna", "emma sleep")),
    ("decoracion", ("decoracion", "decorativo", "espejo", "zara home")),
    ("muebles", ("mueble", "amuebl", "ikea")),
    ("jardineria", ("jardin", "vivero", "plantas para interior")),
    ("herramientas", ("herramienta", "taladro", "home depot", "leroy merlin", "sodimac", "nassau", "wire and cable", "residential wire")),
    ("energia_solar", ("panel solar", "energia solar", "sistema solar", "inversion solar", "solarchange")),
    ("aire_acondicionado", ("aire acondicionado", "minisplit")),
    ("seguridad_vehicular", ("rastreo satelital", "custodia virtual", "boton de panico", "gps vehicular")),
    ("seguridad_hogar", ("alarma para casa", "seguridad residencial", "camara de seguridad")),
    ("plomeria", ("plomer", "tuberia", "fuga de agua")),
    ("limpieza", ("limpieza a domicilio", "limpieza profunda")),
    ("lavanderia", ("lavanderia", "tintoreria")),
    ("mudanzas", ("mudanza", "moving")),
    ("almacenamiento", ("minibodega", "self storage", "guardar muebles")),
    ("inmobiliaria", ("departamento", "casa en renta", "inmueble", "real estate")),
    ("llantas", ("llanta", "neumatico", "michelin")),
    ("talleres_auto", ("bateria de tu auto", "baterias domicilio", "power delivery", "powerdelivery", "taller mecanico", "servicio para mi auto", "mantenimiento para mi auto")),
    ("energia", ("endesa", "kwh", "tarifa de luz", "contrata la luz", "luz al mejor precio")),
    ("renta_autos", ("rentar auto", "alquiler de coche", "alquiler de coches", "rent a car", "hertz", "check24")),
    ("movilidad", ("airport ride", "ride with lyft", "lyft", "scooter", "movilidad urbana")),
    ("autos", ("auto usado", "auto seminuevo", "suv", "coche", "kavak", "chileautos")),
    ("autobuses", ("autobus", "ado", "alsa", "flecha bus", "cruz del sur", "turbus")),
    ("cruceros", ("crucero", "royal caribbean")),
    ("trenes", ("billete de tren", "trainline", "thetrainline")),
    ("viajes", ("viaje", "vacaciones", "turismo", "despegar", "expedia")),
    ("parques_tematicos", ("parque de diversiones", "parque tematico", "six flags", "fantasilandia")),
    ("entretenimiento", ("concierto", "ticketmaster", "boletos", "entradas")),
    ("streaming", ("streaming", "netflix", "disney plus", "peliculas y deportes")),
    ("libros", ("libreria", "libro")),
    ("instrumentos_musicales", ("guitarra", "instrumento musical", "teclado musical")),
    ("arte_manualidades", ("materiales de arte", "manualidades", "acuarela")),
    ("flores", ("floreria", "flores a domicilio", "arreglo floral", "interflora")),
    ("seguros", ("seguro", "asegurar", "gnp", "mapfre", "santalucia")),
    ("regalos", ("regalo", "gift")),
    ("bodas", ("boda", "casamiento")),
    ("educacion", ("universidad", "licenciatura", "maestria", "escuela", "colegio", "preparatoria", "primaria", "utel")),
    ("idiomas", ("practica ingles", "tutor de idiomas", "talkpal", "clases de ingles", "escuela de ingles", "open english")),
    ("cursos_online", ("curso en linea", "curso online", "udemy")),
    ("fotografia", ("camara para", "fotografia", "canon")),
    ("deportes", ("articulos deportivos", "padel", "equipo deportivo", "decathlon")),
    ("ciclismo", ("bicicleta", "bicis", "ciclismo", "movo novo")),
    ("camping", ("acampar", "camping", "casa de campaña")),
    ("telecom", ("esim", "holafly", "plan de celular", "telefonia", "telcel", "entel", "antel")),
    ("internet_tv", ("internet y television", "internet en casa", "izzi", "telecentro", "vtr")),
    ("inversiones", ("stock analysis", "stock news", "mercado bursatil", "newsstocks")),
    ("impuestos", ("itin", "internal revenue service", "irs authorized")),
    ("banca", ("tarjeta de credito", "banco", "invertir", "revolut", "uala")),
    ("agencias", ("agencia de marketing", "performance marketing", "publicidad b2b", "tiktok ads", "visibilidad en ia", "ukke digital", "dinametra")),
    ("logistica", ("logistics", "delivery optimization", "route planning", "routing platform", "optimize every delivery", "fareye")),
    ("investigacion_cientifica", ("research purpose", "bioactive molecules", "peptide synthesis", "medchemexpress")),
    ("diseno", ("generador ia logo", "crea tu logo", "texto a video", "videos con ia", "vivideo", "design com")),
    ("software_negocios", ("control de asistencia", "codigo qr", "transcripcion", "software", "crm", "email marketing", "gestion de proyectos", "facturacion", "appchecar", "me qr", "whispertranscribe", "hubspot", "twilio", "octopods", "tradeint", "panjiva", "datos comerciales", "inteligencia comercial", "jotform")),
    ("servicios_funerarios", ("funerario", "funeral", "gayosso")),
)

CATEGORY_LABELS: dict[str, str] = {
    "hoteles": "Hoteles",
    "vuelos": "Vuelos",
    "comida_domicilio": "Comida a domicilio",
    "restaurantes": "Restaurantes",
    "supermercados": "Supermercados",
    "farmacias": "Farmacias",
    "dental": "Dental",
    "optica": "Óptica",
    "salud": "Salud",
    "suplementos": "Suplementos",
    "gimnasios": "Gimnasios",
    "mascotas": "Mascotas",
    "bebes": "Bebés",
    "maternidad": "Maternidad",
    "perfumes": "Perfumes",
    "cuidado_cabello": "Cuidado del cabello",
    "belleza": "Belleza",
    "moda": "Moda",
    "joyeria": "Joyería",
    "relojes": "Relojes",
    "videojuegos": "Videojuegos",
    "juguetes": "Juguetes",
    "electronica": "Electrónica",
    "electrodomesticos": "Electrodomésticos",
    "cocina": "Cocina",
    "colchones": "Colchones",
    "decoracion": "Decoración",
    "muebles": "Muebles",
    "jardineria": "Jardinería",
    "herramientas": "Herramientas",
    "energia_solar": "Energía solar",
    "aire_acondicionado": "Aire acondicionado",
    "seguridad_vehicular": "Seguridad vehicular",
    "seguridad_hogar": "Seguridad del hogar",
    "plomeria": "Plomería",
    "limpieza": "Limpieza",
    "lavanderia": "Lavandería",
    "mudanzas": "Mudanzas",
    "almacenamiento": "Almacenamiento",
    "inmobiliaria": "Inmobiliaria",
    "llantas": "Llantas",
    "talleres_auto": "Talleres de auto",
    "energia": "Energía",
    "renta_autos": "Renta de autos",
    "movilidad": "Movilidad",
    "autos": "Autos",
    "autobuses": "Autobuses",
    "cruceros": "Cruceros",
    "trenes": "Trenes",
    "viajes": "Agencia de viajes",
    "parques_tematicos": "Parques temáticos",
    "entretenimiento": "Entretenimiento",
    "streaming": "Streaming",
    "libros": "Libros",
    "instrumentos_musicales": "Instrumentos musicales",
    "arte_manualidades": "Arte y manualidades",
    "flores": "Flores",
    "regalos": "Regalos",
    "bodas": "Bodas",
    "educacion": "Educación",
    "idiomas": "Idiomas",
    "cursos_online": "Cursos online",
    "fotografia": "Fotografía",
    "deportes": "Deportes",
    "ciclismo": "Ciclismo",
    "camping": "Camping",
    "telecom": "Telecomunicaciones",
    "internet_tv": "Internet y TV",
    "seguros": "Seguros",
    "inversiones": "Inversiones",
    "impuestos": "Impuestos",
    "banca": "Banca",
    "agencias": "Agencias de marketing",
    "erp": "ERP",
    "ciberseguridad": "Ciberseguridad",
    "nube": "Nube",
    "rrhh": "Recursos humanos",
    "ecommerce": "Ecommerce",
    "automatizacion": "Automatización",
    "analytics": "Analítica",
    "helpdesk": "Mesa de ayuda",
    "pagos": "Pagos",
    "firma_digital": "Firma electrónica",
    "maquinaria": "Maquinaria",
    "equipos_medicos": "Equipos médicos",
    "desarrollo_software": "Software a medida",
    "posgrados": "Posgrados",
    "logistica": "Logística",
    "investigacion_cientifica": "Investigación científica",
    "diseno": "Diseño",
    "software_negocios": "Software para negocios",
    "servicios_funerarios": "Servicios funerarios",
    "otros": "Otros",
}


def category_label(slug: Any) -> str:
    key = str(slug or "").strip().lower()
    if not key:
        return CATEGORY_LABELS["otros"]
    if key in CATEGORY_LABELS:
        return CATEGORY_LABELS[key]
    return key.replace("_", " ").strip().capitalize()


def classify_ad_category(
    *,
    title: Any,
    body: Any,
    destination_url: Any,
    advertiser_name: Any = "",
    advertiser_domain: Any = "",
) -> str:
    destination = str(destination_url or "")
    host = urlsplit(destination).hostname or ""
    haystack = _normalized(
        " ".join(
            str(value or "")
            for value in (
                title,
                body,
                destination,
                host,
                advertiser_name,
                advertiser_domain,
            )
        )
    )
    for category, keywords in CATEGORY_RULES:
        if any(_normalized(keyword) in haystack for keyword in keywords):
            return category
    return "otros"


def backfill_ad_categories(db: Any) -> int:
    from app.dashboard.models import ChatgptAd, ChatgptAdAdvertiser

    updated = 0
    rows = (
        db.query(ChatgptAd, ChatgptAdAdvertiser)
        .join(ChatgptAdAdvertiser, ChatgptAdAdvertiser.id == ChatgptAd.advertiser_id)
        .all()
    )
    for ad, advertiser in rows:
        category = classify_ad_category(
            title=ad.title,
            body=ad.body,
            destination_url=ad.dest_url_normalized,
            advertiser_name=advertiser.name,
            advertiser_domain=advertiser.domain,
        )
        if ad.category != category:
            ad.category = category
            updated += 1
    if updated:
        db.commit()
    return updated
