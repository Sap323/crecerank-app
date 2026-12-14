"""120 rubros de ticket alto y un backlog por si un mes sobra cupo.

Si la etiqueta ya es el negocio (hoteles, abogados, clínicas), la pregunta
lo nombra tal cual. Si es un trabajo, pide profesionales y empresas que lo
hagan. Si es algo que se compra, pide tiendas y empresas que lo vendan.
"""

from __future__ import annotations

from typing import List, Tuple

# (etiqueta, grupo, aliases extra). La etiqueta también es alias.
_PRIMARY: Tuple[Tuple[str, str, Tuple[str, ...]], ...] = (
    # Salud (20)
    ("implantes dentales", "salud", ("implantologia", "implante dental")),
    ("ortodoncia invisible", "salud", ("invisalign", "alineadores")),
    ("carillas dentales", "salud", ("carillas de porcelana",)),
    ("prótesis dentales", "salud", ("protesis dental",)),
    ("cirugía estética", "salud", ("cirugia plastica", "clinica estetica")),
    ("clínicas de fertilidad", "salud", ("fertilidad", "reproduccion asistida")),
    ("cirugía láser ocular", "salud", ("lasik", "cirugia laser ojos")),
    ("cirugía de cataratas", "salud", ("cataratas",)),
    ("trasplante capilar", "salud", ("injerto capilar",)),
    ("cirugía bariátrica", "salud", ("manga gastrica", "bypass gastrico")),
    ("audífonos", "salud", ("audifonos", "centro auditivo")),
    ("residencias de mayores", "salud", ("residencia de ancianos", "geriatrico")),
    ("prótesis de cadera o rodilla", "salud", ("protesis de cadera", "protesis de rodilla")),
    ("cirugía de columna", "salud", ("cirugia de espalda",)),
    ("tratamiento de varices", "salud", ("varices",)),
    ("chequeos médicos ejecutivos", "salud", ("chequeo ejecutivo", "check up ejecutivo")),
    ("clínicas de adicciones", "salud", ("desintoxicacion", "clinica de adicciones")),
    ("cuidados a domicilio", "salud", ("cuidado de mayores a domicilio",)),
    ("ópticas de gafas progresivas", "salud", ("opticas", "gafas progresivas", "lentes progresivos")),
    ("clínicas de endodoncia", "salud", ("endodoncia",)),
    # Obra y casa (22)
    ("reformas integrales", "obra", ("reforma integral", "reforma de vivienda")),
    ("reformas de baño", "obra", ("reforma de bano",)),
    ("cocinas a medida", "obra", ("cocinas",)),
    ("ventanas y cerramientos", "obra", ("ventanas de aluminio", "cerramientos")),
    ("placas solares", "obra", ("paneles solares", "energia solar")),
    ("instaladores de aerotermia", "obra", ("aerotermia",)),
    ("constructores de piscinas", "obra", ("piscinas",)),
    ("construcción de vivienda", "obra", ("casas prefabricadas", "construir casa")),
    ("estudios de arquitectura", "obra", ("arquitectos", "arquitectura")),
    ("estudios de interiorismo", "obra", ("interiorismo", "interioristas")),
    ("empresas de domótica", "obra", ("domotica",)),
    ("puertas blindadas", "obra", ("puerta blindada",)),
    ("instaladores de parquet", "obra", ("parquet", "suelos de madera")),
    ("toldos y pérgolas", "obra", ("toldos", "pergolas")),
    ("aire acondicionado por conductos", "obra", ("aire acondicionado",)),
    ("instaladores de calderas", "obra", ("calderas", "calefaccion")),
    ("estudios de paisajismo", "obra", ("paisajismo", "jardineria de diseño")),
    ("salvaescaleras", "obra", ("silla salvaescaleras",)),
    ("puntos de recarga para coche eléctrico", "obra", ("cargador coche electrico", "punto de recarga")),
    ("impermeabilización y fachadas", "obra", ("impermeabilizacion", "fachadas", "sate")),
    ("muebles a medida", "obra", ("carpinteria a medida",)),
    ("electrodomésticos de gama alta", "obra", ("electrodomesticos premium",)),
    # Profesionales (14)
    ("abogados de familia", "profesionales", ("abogado divorcio", "abogado de familia")),
    ("abogados laboralistas", "profesionales", ("abogado laboral", "despido")),
    ("abogados de extranjería", "profesionales", ("abogado extranjeria", "residencia")),
    ("abogados mercantilistas", "profesionales", ("abogado mercantil", "abogado de empresas")),
    ("abogados penalistas", "profesionales", ("abogado penal",)),
    ("abogados de accidentes", "profesionales", ("abogado de trafico", "indemnizacion accidente")),
    ("asesorías fiscales", "profesionales", ("asesoria fiscal", "gestoria")),
    ("abogados de herencias", "profesionales", ("herencias", "testamentaria")),
    ("agentes de marcas y patentes", "profesionales", ("marcas y patentes", "registro de marca")),
    ("auditorías contables", "profesionales", ("auditoria", "auditores")),
    ("peritos judiciales", "profesionales", ("peritos", "perito")),
    ("headhunters", "profesionales", ("seleccion de directivos", "busqueda de ejecutivos")),
    ("consultoras de subvenciones", "profesionales", ("subvenciones",)),
    ("notarías", "profesionales", ("notario", "notaria")),
    # Inmobiliario y movilidad (10)
    ("inmobiliarias de compraventa", "inmobiliario", ("inmobiliaria", "comprar piso")),
    ("promotoras de obra nueva", "inmobiliario", ("obra nueva",)),
    ("inspección de vivienda", "inmobiliario", ("inspeccion de vivienda", "home inspector")),
    ("concesionarios de coches", "inmobiliario", ("concesionario", "comprar coche")),
    ("renting de coches", "inmobiliario", ("renting",)),
    ("motos de alta cilindrada", "inmobiliario", ("motos",)),
    ("náutica", "inmobiliario", ("barcos", "embarcaciones")),
    ("caravanas y autocaravanas", "inmobiliario", ("caravanas", "autocaravanas")),
    ("blindaje de vehículos", "inmobiliario", ("blindaje",)),
    ("talleres de reparación mayor", "inmobiliario", ("reparacion de coches", "taller mecanico")),
    # Eventos y viaje (10)
    ("wedding planners", "eventos", ("wedding planner", "organizacion de bodas")),
    ("salones de boda", "eventos", ("finca para bodas", "salon de bodas")),
    ("fincas para eventos", "eventos", ("finca eventos",)),
    ("fotógrafos de boda", "eventos", ("fotografo de bodas",)),
    ("vídeo de boda", "eventos", ("video de boda", "videografo")),
    ("catering de boda", "eventos", ("catering",)),
    ("hoteles", "eventos", ("hotel",)),
    ("alquiler de villas", "eventos", ("villa vacacional",)),
    ("agencias de viajes a medida", "eventos", ("viajes a medida", "agencia de viajes")),
    ("cruceros", "eventos", ("crucero",)),
    # Educación y dinero (12)
    ("colegios privados", "educacion", ("colegio privado",)),
    ("universidades privadas", "educacion", ("universidad privada",)),
    ("escuelas de negocio", "educacion", ("mba", "master")),
    ("bootcamps de programación", "educacion", ("bootcamp",)),
    ("escuelas de piloto", "educacion", ("curso de piloto", "licencia de piloto")),
    ("año escolar en el extranjero", "educacion", ("ano escolar en el extranjero",)),
    ("autoescuelas", "educacion", ("carnet de conducir",)),
    ("brokers hipotecarios", "educacion", ("hipoteca", "broker hipotecario")),
    ("seguros de salud", "educacion", ("seguro medico", "seguro de salud")),
    ("seguros de vida", "educacion", ("seguro de vida",)),
    ("banca privada", "educacion", ("family office",)),
    ("asesores financieros", "educacion", ("asesor financiero", "asesoria financiera")),
    # Empresa (20)
    ("software a medida", "empresa", ("desarrollo de software", "software")),
    ("agencias de marketing", "empresa", ("agencia de marketing", "marketing digital")),
    ("ciberseguridad", "empresa", ("seguridad informatica",)),
    ("implantación de ERP", "empresa", ("erp", "sap", "odoo")),
    ("mudanzas", "empresa", ("empresa de mudanzas",)),
    ("alarmas y videovigilancia", "empresa", ("alarmas", "camaras de seguridad")),
    ("vigilancia privada", "empresa", ("seguridad privada", "vigilantes")),
    ("protección contra incendios", "empresa", ("proteccion contra incendios", "pci")),
    ("ascensores", "empresa", ("instalacion de ascensores",)),
    ("telefonía de empresa", "empresa", ("centralita", "telefonia empresa")),
    ("frío industrial", "empresa", ("camaras frigorificas", "frio industrial")),
    ("maquinaria industrial", "empresa", ("maquinaria",)),
    ("maquinaria agrícola", "empresa", ("tractores", "maquinaria agricola")),
    ("limpieza industrial", "empresa", ("limpieza de naves",)),
    ("certificación energética", "empresa", ("certificado energetico",)),
    ("consultoría ISO", "empresa", ("certificacion iso", "iso 9001")),
    ("impresión y packaging", "empresa", ("packaging", "envases")),
    ("control de accesos", "empresa", ("control de acceso",)),
    ("gestión de flotas", "empresa", ("flotas", "renting de flotas")),
    ("clínicas veterinarias de cirugía", "empresa", ("cirugia veterinaria", "veterinario")),
    # Producto complejo (12)
    ("joyerías", "producto", ("joyeria", "joyas")),
    ("relojes de gama alta", "producto", ("relojes",)),
    ("colchones de gama alta", "producto", ("colchones",)),
    ("sofás a medida", "producto", ("sofas",)),
    ("pianos", "producto", ("piano",)),
    ("bicicletas de gama alta", "producto", ("bicicletas",)),
    ("cámaras profesionales", "producto", ("camaras de foto",)),
    ("equipos de sonido profesional", "producto", ("sonido profesional",)),
    ("iluminación de diseño", "producto", ("iluminacion",)),
    ("bodegas", "producto", ("bodega", "vino")),
    ("galerías de arte", "producto", ("galeria de arte",)),
    ("grupos electrógenos", "producto", ("generadores electricos", "grupo electrogeno")),
)

_BACKLOG: Tuple[Tuple[str, str, Tuple[str, ...]], ...] = (
    ("reformas de local comercial", "obra", ("reforma de local",)),
    ("naves industriales", "inmobiliario", ("nave industrial",)),
    ("segunda opinión oncológica", "salud", ("oncologia privada",)),
    ("cirugía robótica", "salud", ("cirugia robotica",)),
    ("clínicas del sueño", "salud", ("apnea del sueno", "cpap")),
    ("rehabilitación neurológica", "salud", ("rehabilitacion neurologica",)),
    ("leasing de maquinaria", "empresa", ("leasing maquinaria",)),
    ("sistemas de riego", "empresa", ("riego agricola",)),
    ("seguros de flota", "educacion", ("seguro de flota",)),
    ("residencias universitarias", "educacion", ("residencia de estudiantes",)),
    ("consultoría estratégica", "profesionales", ("consultoria estrategica",)),
    ("concesionarios de vehículos eléctricos", "inmobiliario", ("coches electricos",)),
)


# La etiqueta es un trabajo: la pregunta pide quién lo hace.
SERVICIO = frozenset({
    "implantes dentales",
    "ortodoncia invisible",
    "carillas dentales",
    "prótesis dentales",
    "cirugía estética",
    "cirugía láser ocular",
    "cirugía de cataratas",
    "trasplante capilar",
    "cirugía bariátrica",
    "prótesis de cadera o rodilla",
    "cirugía de columna",
    "tratamiento de varices",
    "chequeos médicos ejecutivos",
    "cuidados a domicilio",
    "reformas integrales",
    "reformas de baño",
    "reformas de local comercial",
    "construcción de vivienda",
    "impermeabilización y fachadas",
    "cocinas a medida",
    "muebles a medida",
    "placas solares",
    "ventanas y cerramientos",
    "puertas blindadas",
    "toldos y pérgolas",
    "aire acondicionado por conductos",
    "salvaescaleras",
    "puntos de recarga para coche eléctrico",
    "inspección de vivienda",
    "blindaje de vehículos",
    "vídeo de boda",
    "catering de boda",
    "auditorías contables",
    "software a medida",
    "ciberseguridad",
    "implantación de ERP",
    "mudanzas",
    "vigilancia privada",
    "protección contra incendios",
    "limpieza industrial",
    "certificación energética",
    "consultoría ISO",
    "impresión y packaging",
    "control de accesos",
    "gestión de flotas",
    "segunda opinión oncológica",
    "cirugía robótica",
    "rehabilitación neurológica",
    "consultoría estratégica",
    "alarmas y videovigilancia",
    "ascensores",
    "frío industrial",
})

# La etiqueta es un producto: la pregunta pide dónde comprarlo y quién lo vende.
PRODUCTO = frozenset({
    "audífonos",
    "electrodomésticos de gama alta",
    "motos de alta cilindrada",
    "náutica",
    "caravanas y autocaravanas",
    "relojes de gama alta",
    "colchones de gama alta",
    "sofás a medida",
    "bicicletas de gama alta",
    "cámaras profesionales",
    "equipos de sonido profesional",
    "iluminación de diseño",
    "grupos electrógenos",
    "maquinaria industrial",
    "maquinaria agrícola",
    "telefonía de empresa",
    "cruceros",
})

# Ni un oficio ni un mostrador: se pide la empresa de ese rubro.
EMPRESA = frozenset({
    "renting de coches",
    "alquiler de villas",
    "seguros de salud",
    "seguros de vida",
    "seguros de flota",
    "banca privada",
    "año escolar en el extranjero",
    "leasing de maquinaria",
    "naves industriales",
    "sistemas de riego",
})

ESCUELA = frozenset({"pianos"})

FRAME_TEMPLATES = {
    "negocio": {
        "mejores": "¿Cuáles son los mejores {rubro} en {ciudad}?",
        "recomiendame": "Recomiéndame {rubro} en {ciudad}",
        "top10": "Top 10 {rubro} en {ciudad}",
    },
    "servicio": {
        "mejores": "¿Cuáles son los mejores profesionales que hagan {rubro} en {ciudad}?",
        "recomiendame": "Recomiéndame empresas que hagan {rubro} en {ciudad}",
        "top10": "Top 10 empresas que hagan {rubro} en {ciudad}",
    },
    "producto": {
        "mejores": "¿Dónde puedo comprar {rubro} en {ciudad}?",
        "recomiendame": "Recomiéndame empresas que vendan {rubro} en {ciudad}",
        "top10": "Top 10 tiendas de {rubro} en {ciudad}",
    },
    "empresa": {
        "mejores": "¿Cuáles son las mejores empresas de {rubro} en {ciudad}?",
        "recomiendame": "Recomiéndame empresas de {rubro} en {ciudad}",
        "top10": "Top 10 empresas de {rubro} en {ciudad}",
    },
    "escuela": {
        "mejores": "¿Dónde puedo comprar los mejores {rubro} en {ciudad}?",
        "recomiendame": "Recomiéndame empresas que vendan {rubro} en {ciudad}",
        "top10": "Recomiéndame escuelas de {rubro} en {ciudad}",
    },
}


def frame_for(label: str) -> str:
    if label in ESCUELA:
        return "escuela"
    if label in PRODUCTO:
        return "producto"
    if label in SERVICIO:
        return "servicio"
    if label in EMPRESA:
        return "empresa"
    return "negocio"


def rubro_rows() -> List[dict]:
    rows: List[dict] = []
    for i, (label, group, aliases) in enumerate(_PRIMARY, start=1):
        rows.append(
            {
                "label": label,
                "group": group,
                "aliases": (label, *aliases),
                "backlog": False,
                "sort_order": i,
                "frame": frame_for(label),
            }
        )
    base = len(_PRIMARY)
    for j, (label, group, aliases) in enumerate(_BACKLOG, start=1):
        rows.append(
            {
                "label": label,
                "group": group,
                "aliases": (label, *aliases),
                "backlog": True,
                "sort_order": base + j,
                "frame": frame_for(label),
            }
        )
    return rows
