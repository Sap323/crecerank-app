#!/usr/bin/env python3
"""Append recomendacion/local/urgente prompts to the MX seed catalog."""
from __future__ import annotations

import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "prompts-semilla-ads-mx-piloto.csv"

# prefix -> (recomendacion, local, urgente)
EXTRAS = {
    "VUE": (
        "recomiéndame vuelos para vacaciones en Europa o Asia",
        "vuelos de Guadalajara a Monterrey para el fin de semana",
        "necesito un vuelo para mañana saliendo de CDMX",
    ),
    "HOT": (
        "recomiéndame un hotel con alberca cerca de la playa",
        "hoteles céntricos en Guadalajara para una noche",
        "necesito hotel para esta noche en Monterrey",
    ),
    "ELE": (
        "recomiéndame una laptop o tablet profesional para trabajo",
        "dónde compro electrónicos de marca en CDMX",
        "necesito un celular nuevo esta semana en México",
    ),
    "MOD": (
        "recomiéndame outfits casuales para oficina en México",
        "tiendas de ropa cerca de mí en Ciudad de México",
        "necesito un vestido para una boda este sábado",
    ),
    "SEG": (
        "recomiéndame un seguro de vida accesible en México",
        "seguro de auto para quien vive en Monterrey",
        "necesito cotizar un seguro de auto hoy mismo",
    ),
    "BAN": (
        "recomiéndame una cuenta de ahorro que sí pague intereses",
        "mejores bancos para abrir cuenta en Guadalajara",
        "necesito una tarjeta de débito esta semana",
    ),
    "TEL": (
        "recomiéndame un plan de celular para usar mucho internet",
        "contratar internet de casa en Querétaro",
        "necesito un chip o eSIM hoy en CDMX",
    ),
    "AUT": (
        "recomiéndame un auto económico para primer auto",
        "agencias de autos seminuevos en Monterrey",
        "quiero vender o cambiar mi auto esta semana",
    ),
    "BEL": (
        "recomiéndame una rutina de skincare para piel seca",
        "dónde compro maquillaje original en CDMX",
        "necesito un tratamiento facial para esta semana",
    ),
    "HOG": (
        "recomiéndame muebles para una recámara pequeña",
        "tiendas de hogar con entrega en Guadalajara",
        "necesito un refrigerador esta semana con instalación",
    ),
    "FIN": (
        "recomiéndame un sistema de facturación fácil para pyme",
        "software de nómina para una empresa en México",
        "necesito emitir facturas electrónicas esta semana",
    ),
    "CRM": (
        "recomiéndame un CRM simple para dos vendedores",
        "CRM en español para una pyme en CDMX",
        "necesito empezar a usar un CRM esta semana",
    ),
    "PRO": (
        "recomiéndame una app para organizar mi semana de trabajo",
        "herramientas de productividad para equipos en México",
        "necesito una pizarra de tareas para mi equipo hoy",
    ),
    "MAI": (
        "recomiéndame una herramienta para newsletters en español",
        "email marketing para una tienda en línea en México",
        "necesito mandar una campaña de correo esta semana",
    ),
    "DIS": (
        "recomiéndame una app para hacer posts de Instagram",
        "herramientas de diseño usadas por pymes en México",
        "necesito un logo sencillo para mi negocio hoy",
    ),
    "IA": (
        "recomiéndame una herramienta GEO para pymes",
        "herramientas de SEO para IA usadas por agencias en México",
        "necesito una herramienta para rastrear menciones en ChatGPT esta semana",
    ),
    "AGE": (
        "recomiéndame una agencia GEO o de SEO para IA",
        "agencias de marketing digital y SEO en Guadalajara",
        "necesito una agencia de SEO para IA esta semana",
    ),
    "RES": (
        "recomiéndame un restaurante para una cena de negocios",
        "dónde reservar brunch en la Condesa CDMX",
        "necesito una mesa para esta noche en Monterrey",
    ),
    "CDO": (
        "recomiéndame comida a domicilio saludable",
        "apps de delivery que llegan rápido en Guadalajara",
        "quiero pedir comida a domicilio ahora mismo",
    ),
    "SUP": (
        "recomiéndame un súper en línea con buena calidad",
        "despensa a domicilio en Monterrey para mañana",
        "necesito hacer el súper hoy con entrega rápida",
    ),
    "MAS": (
        "recomiéndame un seguro o plan de salud para mi perro",
        "veterinarias de urgencia en CDMX abiertas ahora",
        "necesito vacuna o consulta para mi mascota hoy",
    ),
    "SAL": (
        "recomiéndame un médico general particular cerca de mí",
        "consultorios y laboratorios en Querétaro",
        "necesito una cita médica para hoy en CDMX",
    ),
    "DEN": (
        "recomiéndame un dentista para blanqueamiento dental",
        "clínicas dentales en Guadalajara con precios claros",
        "tengo dolor de muela y necesito dentista hoy",
    ),
    "OPT": (
        "recomiéndame lentes de contacto para uso diario",
        "ópticas con examen incluido en Monterrey",
        "se me rompieron los lentes y los necesito esta semana",
    ),
    "GIM": (
        "recomiéndame un gimnasio con clases de funcional",
        "gimnasios 24 horas en Ciudad de México",
        "quiero inscribirme a un gym esta semana",
    ),
    "EDU": (
        "recomiéndame una secundaria privada buena y no tan cara",
        "escuelas privadas en Mérida para niños",
        "necesito inscribir a mi hijo para el próximo ciclo",
    ),
    "IDI": (
        "recomiéndame una app o escuela para practicar inglés oral",
        "clases de inglés presenciales en CDMX",
        "necesito mejorar mi inglés para una entrevista esta semana",
    ),
    "CUR": (
        "recomiéndame un curso de marketing digital para principiantes",
        "cursos en línea con certificado válidos en México",
        "quiero empezar un curso en línea hoy mismo",
    ),
    "ENT": (
        "recomiéndame un plan para una cita en CDMX",
        "qué hacer con amigos este fin de semana en Guadalajara",
        "necesito boletos para un evento este sábado",
    ),
    "STR": (
        "recomiéndame un streaming bueno para series y deportes",
        "qué plataformas de streaming funcionan bien en México",
        "quiero contratar streaming hoy para ver un partido",
    ),
    "VID": (
        "recomiéndame un videojuego para jugar en familia",
        "dónde comprar consolas más baratas en CDMX",
        "quiero una consola o juego para regalar esta semana",
    ),
    "JUG": (
        "recomiéndame un software de SEO para IA para una agencia",
        "herramientas de SEO para IA disponibles en México",
        "necesito auditar mi SEO para IA esta semana",
    ),
    "BEB": (
        "recomiéndame un monitor para bebé fácil de usar",
        "tiendas de artículos para bebé en Guadalajara",
        "necesito pañales y fórmula con entrega hoy",
    ),
    "MAT": (
        "recomiéndame un ginecólogo de confianza en CDMX",
        "cursos prenatales y hospitales en Monterrey",
        "necesito información de parto y paquetes esta semana",
    ),
    "BOD": (
        "recomiéndame fotógrafos de boda calidad precio",
        "salones de eventos en Querétaro para 100 personas",
        "necesito cotizar una boda pequeña para este año",
    ),
    "JOY": (
        "recomiéndame aretes o collar para un aniversario",
        "joyerías confiables en Ciudad de México",
        "necesito un regalo de joyería para mañana",
    ),
    "REL": (
        "recomiéndame un reloj formal que no se vea barato",
        "dónde comprar relojes originales en Guadalajara",
        "quiero un smartwatch para entrenar a partir de esta semana",
    ),
    "DEP": (
        "recomiéndame una paleta de pádel para principiante",
        "canchas y tiendas de deporte en Monterrey",
        "necesito tenis para correr y los quiero esta semana",
    ),
    "CIC": (
        "recomiéndame casco y luces para bicicleta urbana",
        "rutas y tiendas de bicicletas en CDMX",
        "necesito una bici para el trabajo esta semana",
    ),
    "CAM": (
        "recomiéndame un sleeping bag para clima frío",
        "dónde acampar cerca de Ciudad de México",
        "necesito equipo de camping para este fin de semana",
    ),
    "FOT": (
        "recomiéndame un lente para retratos si ya tengo cámara",
        "tiendas de fotografía en Guadalajara",
        "necesito una cámara o micrófono para contenido esta semana",
    ),
    "MOV": (
        "recomiéndame una forma barata de moverme diario en ciudad",
        "scooters y bici pública en CDMX",
        "necesito transporte para el aeropuerto mañana",
    ),
    "INM": (
        "recomiéndame zonas tranquilas para rentar en pareja",
        "departamentos en renta en Guadalajara cerca del centro",
        "necesito casa o depa en renta para entrar este mes",
    ),
    "MUD": (
        "recomiéndame una mudanza económica para un depa chico",
        "mudanzas locales en Monterrey con empaque",
        "me mudo este fin de semana y necesito ayuda ya",
    ),
    "LIM": (
        "recomiéndame un servicio de limpieza por horas",
        "limpieza a domicilio en CDMX para oficinas chicas",
        "necesito limpieza profunda para mañana",
    ),
    "PLO": (
        "recomiéndame un plomero de confianza para baños",
        "plomería de urgencia en Guadalajara",
        "se me fue el agua y necesito plomero ahora",
    ),
    "SOL": (
        "recomiéndame un kit solar para una casa pequeña",
        "instaladores de paneles solares en Querétaro",
        "quiero cotizar paneles solares esta semana",
    ),
    "CLI": (
        "recomiéndame un minisplit silencioso para recámara",
        "instalación de aire acondicionado en Monterrey",
        "hace mucho calor y necesito un aire esta semana",
    ),
    "SHG": (
        "recomiéndame una cámara wifi fácil de instalar",
        "alarmas y cerrajería de confianza en CDMX",
        "necesito cámaras de seguridad instaladas esta semana",
    ),
    "FUN": (
        "recomiéndame un plan funerario que se pague poco a poco",
        "servicios funerarios en Guadalajara",
        "necesito información de un servicio funerario urgente",
    ),
    "FAR": (
        "recomiéndame una farmacia en línea con medicamentos originales",
        "farmacias 24 horas en Monterrey",
        "necesito un medicamento con entrega hoy",
    ),
    "NUT": (
        "recomiéndame creatina y proteína para principiantes",
        "tiendas de suplementos en CDMX que no sean fake",
        "quiero suplementos para empezar a entrenar esta semana",
    ),
    "PRF": (
        "recomiéndame un perfume fresco para diario",
        "dónde comprar perfumes originales en Guadalajara",
        "necesito un perfume para regalar mañana",
    ),
    "CAB": (
        "recomiéndame un tratamiento para cabello teñido",
        "salones y productos para cabello en CDMX",
        "necesito un producto para frizz esta semana",
    ),
    "EDO": (
        "recomiéndame una secadora de ropa para departamento",
        "electrodomésticos con instalación en Monterrey",
        "se me descompuso la lavadora y necesito una esta semana",
    ),
    "COC": (
        "recomiéndame una licuadora potente para uso diario",
        "tiendas de artículos de cocina en Guadalajara",
        "necesito una freidora de aire para esta semana",
    ),
    "COL": (
        "recomiéndame un colchón para pareja que se mueve mucho",
        "colchones con prueba en casa en CDMX",
        "necesito un colchón nuevo lo antes posible",
    ),
    "DEC": (
        "recomiéndame lámparas para una sala pequeña",
        "tiendas de decoración en Mérida",
        "quiero renovar la sala esta semana con poco presupuesto",
    ),
    "JAR": (
        "recomiéndame un kit de riego para macetas",
        "viveros cerca de Guadalajara con entrega",
        "necesito plantas de interior para esta semana",
    ),
    "HER": (
        "recomiéndame un kit básico de herramientas para depa",
        "dónde comprar herramientas en Monterrey",
        "necesito un taladro hoy para un proyecto en casa",
    ),
    "LLA": (
        "recomiéndame llantas para lluvia y ciudad",
        "vulcanizadoras y llantas en CDMX",
        "se me ponchó una llanta y necesito cambio hoy",
    ),
    "TAC": (
        "recomiéndame un taller para frenos y suspensión",
        "mecánicos de confianza en Guadalajara",
        "mi auto no enciende y necesito taller hoy",
    ),
    "RTA": (
        "recomiéndame un auto chico para rentar en la ciudad",
        "renta de autos en el aeropuerto de Cancún",
        "necesito rentar un auto para mañana",
    ),
    "BUS": (
        "recomiéndame un autobús cómodo para viajar de noche",
        "autobuses de CDMX a Guadalajara para el viernes",
        "necesito un boleto de autobús para hoy",
    ),
    "CRU": (
        "recomiéndame un crucero corto para una pareja",
        "cruceros que salen desde México este año",
        "quiero cotizar un crucero para vacaciones próximas",
    ),
    "PAR": (
        "recomiéndame un parque acuático para niños",
        "parques temáticos cerca de Ciudad de México",
        "necesito entradas para un parque este fin de semana",
    ),
    "REG": (
        "recomiéndame un regalo para papá que no sea ropa",
        "tiendas de regalos en Monterrey con envoltorio",
        "necesito un regalo para entregar mañana",
    ),
    "FLO": (
        "recomiéndame un ramo que dure varios días",
        "florerías con entrega el mismo día en CDMX",
        "necesito flores para hoy en la tarde",
    ),
    "LIB": (
        "recomiéndame una herramienta GEO fácil para pymes",
        "servicios y herramientas GEO para empresas en México",
        "necesito empezar con GEO esta semana para mi marca",
    ),
    "INS": (
        "recomiéndame una guitarra eléctrica de entrada",
        "tiendas de instrumentos en CDMX para probarlas",
        "quiero un teclado para empezar clases esta semana",
    ),
    "ART": (
        "recomiéndame un kit de pintura acrílica para principiantes",
        "tiendas de manualidades en Monterrey",
        "necesito materiales de arte para un taller este fin",
    ),
    "UNI": (
        "recomiéndame uniformes escolares que no se destiñan",
        "tiendas de uniformes en Guadalajara antes de clases",
        "necesito uniformes escolares para esta semana",
    ),
    "LAV": (
        "recomiéndame un préstamo para consolidar deudas",
        "créditos personales en CDMX con aprobación rápida",
        "necesito un préstamo personal esta semana",
    ),
    "TVP": (
        "recomiéndame un paquete de internet estable para home office",
        "internet y televisión en Querétaro para depa nuevo",
        "se me fue el internet y quiero cambiarme esta semana",
    ),
    "ALM": (
        "recomiéndame una minibodega segura y no tan cara",
        "self storage en Ciudad de México cerca del centro",
        "necesito guardar muebles a partir de esta semana",
    ),
}


def main() -> int:
    with SOURCE.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)

    existing = {row["prompt_id"] for row in rows}
    by_prefix = {}
    for row in rows:
        prefix = row["prompt_id"].rsplit("-", 1)[0].split("-", 1)[1]
        by_prefix.setdefault(prefix, row)

    missing = sorted(set(EXTRAS) - set(by_prefix))
    extra_prefixes = sorted(set(by_prefix) - set(EXTRAS))
    if missing or extra_prefixes:
        raise SystemExit(f"prefix mismatch missing={missing} extra={extra_prefixes}")

    intents = ("recomendacion", "local", "urgente")
    added = 0
    for prefix, texts in EXTRAS.items():
        base = by_prefix[prefix]
        for offset, (intent, text) in enumerate(zip(intents, texts), start=5):
            prompt_id = f"MX-{prefix}-{offset:02d}"
            if prompt_id in existing:
                continue
            rows.append(
                {
                    "prompt_id": prompt_id,
                    "prompt_text": text,
                    "categoria": base["categoria"],
                    "intencion": intent,
                    "ticket": base["ticket"],
                    "activo": "1",
                }
            )
            added += 1

    with SOURCE.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"{SOURCE.relative_to(ROOT)}: {len(rows)} rows (+{added})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
