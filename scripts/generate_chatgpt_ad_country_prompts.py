#!/usr/bin/env python3
"""Genera catálogos localizados manteniendo pair_id estable entre países."""
from __future__ import annotations

import csv
import sys
from pathlib import Path
from typing import Dict

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
SOURCE = DATA_DIR / "prompts-semilla-ads-mx-piloto.csv"

def _latam(**names: str) -> Dict[str, str]:
    """Misma plantilla que AR/CL/PE/UY. «Nu {país}» va después de «México»."""
    country = names["country"]
    return {
        "Riviera Maya": names["tourist"],
        "Ciudad de México": names["capital"],
        "CDMX": names["capital"],
        "Cancún": names["beach"],
        "Guadalajara": names["city_a"],
        "Monterrey": names["city_b"],
        "Querétaro": names["city_c"],
        "Mérida": names["city_d"],
        "Tulum": names["city_e"],
        "Oaxaca": names["city_f"],
        "México": country,
        "mexicano": names["masculine"],
        "mexicana": names["feminine"],
        "Telcel": names["carrier"],
        f"Nu {country}": names["neobank"],
        "Kavak": names["cars"],
        "Sanborns": names["cafe"],
        "Walmart": names["grocery"],
        "Petco": names["pets"],
        "GNP": names["insurance"],
        "Devlyn": names["optical"],
        "Home Depot": names["hardware"],
        "ADO": names["bus"],
        "Six Flags": names["park"],
        "EnviaFlores": names["flowers"],
        "Lumen": names["bookstore"],
        "izzi": names["internet"],
    }


LOCALES: Dict[str, Dict[str, object]] = {
    "ES": {
        "language": "es-ES",
        "replacements": {
            "Riviera Maya": "Costa del Sol",
            "Ciudad de México": "Madrid",
            "CDMX": "Madrid",
            "Cancún": "Mallorca",
            "Guadalajara": "Barcelona",
            "Monterrey": "Valencia",
            "Querétaro": "Sevilla",
            "Mérida": "Málaga",
            "Tulum": "Ibiza",
            "Oaxaca": "Granada",
            "México": "España",
            "mexicano": "español",
            "mexicana": "española",
            "Telcel": "Movistar",
            "Nu España": "Revolut",
            "Kavak": "coches.net",
            "Sanborns": "Vips",
            "Walmart": "Carrefour",
            "Petco": "Tiendanimal",
            "Devlyn": "General Optica",
            "Smart Fit": "Basic-Fit",
            "Open English": "EF English Live",
            "Home Depot": "Leroy Merlin",
            "ADO": "ALSA",
            "Six Flags": "Parque Warner",
            "EnviaFlores": "Interflora",
            "Lumen": "Bellas Artes",
            "izzi": "Movistar",
            "celular": "móvil",
            "a meses sin intereses": "con financiación sin intereses",
        },
    },
    "AR": {
        "language": "es-AR",
        "replacements": {
            "Riviera Maya": "Patagonia",
            "Ciudad de México": "Buenos Aires",
            "CDMX": "Buenos Aires",
            "Cancún": "Mar del Plata",
            "Guadalajara": "Córdoba",
            "Monterrey": "Rosario",
            "Querétaro": "Mendoza",
            "Mérida": "Bariloche",
            "Tulum": "Bariloche",
            "Oaxaca": "Salta",
            "México": "Argentina",
            "mexicano": "argentino",
            "mexicana": "argentina",
            "Telcel": "Personal",
            "Nu Argentina": "Ualá",
            "Sanborns": "Havanna",
            "Walmart": "Carrefour",
            "Petco": "Puppis",
            "GNP": "La Caja",
            "Devlyn": "Más Visión",
            "Home Depot": "Easy",
            "ADO": "Flecha Bus",
            "Six Flags": "Parque de la Costa",
            "EnviaFlores": "Flores Online",
            "Lumen": "Artistica Rubens",
            "izzi": "Telecentro",
        },
    },
    "PE": {
        "language": "es-PE",
        "replacements": {
            "Riviera Maya": "Máncora",
            "Ciudad de México": "Lima",
            "CDMX": "Lima",
            "Cancún": "Máncora",
            "Guadalajara": "Arequipa",
            "Monterrey": "Trujillo",
            "Querétaro": "Cusco",
            "Mérida": "Piura",
            "Tulum": "Cusco",
            "Oaxaca": "Arequipa",
            "México": "Perú",
            "mexicano": "peruano",
            "mexicana": "peruana",
            "Telcel": "Claro",
            "Nu Perú": "Interbank",
            "Kavak": "NeoAuto",
            "Sanborns": "La Bistecca",
            "Walmart": "Plaza Vea",
            "Petco": "SuperPet",
            "GNP": "Rímac",
            "Devlyn": "GMO",
            "Home Depot": "Sodimac",
            "ADO": "Cruz del Sur",
            "Six Flags": "Parque de las Leyendas",
            "EnviaFlores": "Rosatel",
            "Lumen": "Tai Loy",
            "izzi": "Win",
        },
    },
    "CL": {
        "language": "es-CL",
        "replacements": {
            "Riviera Maya": "San Pedro de Atacama",
            "Ciudad de México": "Santiago",
            "CDMX": "Santiago",
            "Cancún": "San Pedro de Atacama",
            "Guadalajara": "Valparaíso",
            "Monterrey": "Concepción",
            "Querétaro": "La Serena",
            "Mérida": "Viña del Mar",
            "Tulum": "Pucón",
            "Oaxaca": "Valdivia",
            "México": "Chile",
            "mexicano": "chileno",
            "mexicana": "chilena",
            "Telcel": "Entel",
            "Nu Chile": "MACH",
            "Kavak": "Chileautos",
            "Sanborns": "Castaño",
            "Walmart": "Líder",
            "Petco": "Pet Happy",
            "GNP": "Consorcio",
            "Devlyn": "Rotter & Krauss",
            "Home Depot": "Sodimac",
            "ADO": "Turbus",
            "Six Flags": "Fantasilandia",
            "EnviaFlores": "Flores.cl",
            "Lumen": "Librería Nacional",
            "izzi": "VTR",
        },
    },
    "UY": {
        "language": "es-UY",
        "replacements": {
            "Riviera Maya": "Punta del Este",
            "Ciudad de México": "Montevideo",
            "CDMX": "Montevideo",
            "Cancún": "Punta del Este",
            "Guadalajara": "Punta del Este",
            "Monterrey": "Salto",
            "Querétaro": "Colonia",
            "Mérida": "Maldonado",
            "Tulum": "Colonia del Sacramento",
            "Oaxaca": "Colonia",
            "México": "Uruguay",
            "mexicano": "uruguayo",
            "mexicana": "uruguaya",
            "Telcel": "Antel",
            "Nu Uruguay": "OCA Blue",
            "Kavak": "Mercado Libre Autos",
            "Sanborns": "La Pasiva",
            "Walmart": "Tienda Inglesa",
            "Petco": "Laika",
            "GNP": "Sancor Seguros",
            "Devlyn": "Óptica Florida",
            "Home Depot": "Sodimac",
            "ADO": "COT",
            "Six Flags": "Parque Rodó",
            "EnviaFlores": "La Florería",
            "Lumen": "Mosca",
            "izzi": "TCC",
        },
    },
    "BO": {"language": "es-BO", "replacements": _latam(
        country="Bolivia", masculine="boliviano", feminine="boliviana",
        tourist="Copacabana", capital="La Paz", beach="Copacabana",
        city_a="Santa Cruz", city_b="Cochabamba", city_c="Sucre",
        city_d="Tarija", city_e="Copacabana", city_f="Sucre",
        carrier="Tigo", neobank="BancoSol", cars="AutoClick", cafe="Alexander Coffee",
        grocery="Hipermaxi", pets="SuperPet", insurance="Nacional Seguros",
        optical="Óptica Visión", hardware="Construmart", bus="Bolívar",
        park="Megacenter", flowers="Florería La Paz", bookstore="Gisbert", internet="Entel",
    )},
    "CO": {"language": "es-CO", "replacements": _latam(
        country="Colombia", masculine="colombiano", feminine="colombiana",
        tourist="Cartagena", capital="Bogotá", beach="San Andrés",
        city_a="Medellín", city_b="Cali", city_c="Bucaramanga",
        city_d="Barranquilla", city_e="Santa Marta", city_f="Villa de Leyva",
        carrier="Claro", neobank="Nequi", cars="CarroYa", cafe="Crepes & Waffles",
        grocery="Éxito", pets="Laika", insurance="Sura",
        optical="Óptica Santa Lucía", hardware="Homecenter", bus="Expreso Bolivariano",
        park="Salitre Mágico", flowers="Florería Tequendama", bookstore="Panamericana", internet="Movistar",
    )},
    "CR": {"language": "es-CR", "replacements": _latam(
        country="Costa Rica", masculine="costarricense", feminine="costarricense",
        tourist="Manuel Antonio", capital="San José", beach="Tamarindo",
        city_a="Heredia", city_b="Alajuela", city_c="Cartago",
        city_d="Liberia", city_e="Jacó", city_f="Monteverde",
        carrier="Kölbi", neobank="BAC", cars="CRAutos", cafe="Spoon",
        grocery="Auto Mercado", pets="Super Mascotas", insurance="INS",
        optical="Óptica Visión", hardware="EPA", bus="Tica Bus",
        park="Parque Diversiones", flowers="Floristería Arcoíris", bookstore="Librería Lehmann", internet="Liberty",
    )},
    "EC": {"language": "es-EC", "replacements": _latam(
        country="Ecuador", masculine="ecuatoriano", feminine="ecuatoriana",
        tourist="Galápagos", capital="Quito", beach="Montañita",
        city_a="Guayaquil", city_b="Cuenca", city_c="Ambato",
        city_d="Manta", city_e="Baños", city_f="Loja",
        carrier="Claro", neobank="Banco Pichincha", cars="PatioTuerca", cafe="Café de la Vaca",
        grocery="Supermaxi", pets="Pet City", insurance="Equinoccial",
        optical="Óptica Los Andes", hardware="Kywi", bus="Reina del Camino",
        park="Parque Metropolitano", flowers="Florería Espejo", bookstore="Librería Española", internet="Netlife",
    )},
    "SV": {"language": "es-SV", "replacements": _latam(
        country="El Salvador", masculine="salvadoreño", feminine="salvadoreña",
        tourist="El Tunco", capital="San Salvador", beach="El Tunco",
        city_a="Santa Ana", city_b="San Miguel", city_c="Santa Tecla",
        city_d="Soyapango", city_e="El Zonte", city_f="Suchitoto",
        carrier="Tigo", neobank="Bancoagrícola", cars="Encuentra24", cafe="La Pampa",
        grocery="Super Selectos", pets="Pet & Co", insurance="Seguros Sura",
        optical="Óptica La Curacao", hardware="EPA", bus="Transportes del Sol",
        park="Parque de Diversiones", flowers="Floristería Primavera", bookstore="Librería Cultural", internet="Tigo",
    )},
    "GT": {"language": "es-GT", "replacements": _latam(
        country="Guatemala", masculine="guatemalteco", feminine="guatemalteca",
        tourist="Antigua Guatemala", capital="Ciudad de Guatemala", beach="Monterrico",
        city_a="Quetzaltenango", city_b="Mixco", city_c="Antigua Guatemala",
        city_d="Panajachel", city_e="Atitlán", city_f="Cobán",
        carrier="Tigo", neobank="Banco Industrial", cars="Encuentra24", cafe="Café Barista",
        grocery="La Torre", pets="Super Mascotas", insurance="Seguros G&T",
        optical="Óptica La Curacao", hardware="EPA", bus="Fuente del Norte",
        park="Irtra", flowers="Floristería Margarita", bookstore="Sophos", internet="Tigo",
    )},
    "PA": {"language": "es-PA", "replacements": _latam(
        country="Panamá", masculine="panameño", feminine="panameña",
        tourist="Bocas del Toro", capital="Ciudad de Panamá", beach="Contadora",
        city_a="David", city_b="Colón", city_c="Chitré",
        city_d="Coronado", city_e="Boquete", city_f="Penonomé",
        carrier="Tigo", neobank="Banco General", cars="Encuentra24", cafe="Café Unido",
        grocery="Super 99", pets="Petland", insurance="ASSA",
        optical="Óptica López", hardware="Do it Center", bus="Utrapel",
        park="Parque Omar", flowers="Floristería Don Jacobo", bookstore="Librería Cultural", internet="Cable Onda",
    )},
    "PY": {"language": "es-PY", "replacements": _latam(
        country="Paraguay", masculine="paraguayo", feminine="paraguaya",
        tourist="Encarnación", capital="Asunción", beach="Encarnación",
        city_a="Ciudad del Este", city_b="Luque", city_c="San Lorenzo",
        city_d="Lambaré", city_e="San Bernardino", city_f="Villarrica",
        carrier="Tigo", neobank="Ueno", cars="Encuentra24", cafe="Lido Bar",
        grocery="Superseis", pets="Laika", insurance="Mapfre",
        optical="Óptica del Sol", hardware="Hiperseis", bus="Nuestra Señora de la Asunción",
        park="Parque Ñu Guasu", flowers="Florería Asunción", bookstore="El Lector", internet="Personal",
    )},
    "PR": {"language": "es-PR", "replacements": _latam(
        country="Puerto Rico", masculine="puertorriqueño", feminine="puertorriqueña",
        tourist="Vieques", capital="San Juan", beach="Rincón",
        city_a="Ponce", city_b="Bayamón", city_c="Mayagüez",
        city_d="Carolina", city_e="Culebra", city_f="Aguadilla",
        carrier="Claro", neobank="Banco Popular", cars="ClasificadosPR", cafe="La Casita Blanca",
        grocery="Pueblo", pets="Pet Society", insurance="Triple-S",
        optical="Óptica del Caribe", hardware="Capri", bus="Metrobus",
        park="Parque Luis Muñoz Rivera", flowers="Floristería San Juan", bookstore="Casa Norberto", internet="Liberty",
    )},
    "DO": {"language": "es-DO", "replacements": _latam(
        country="República Dominicana", masculine="dominicano", feminine="dominicana",
        tourist="Punta Cana", capital="Santo Domingo", beach="Punta Cana",
        city_a="Santiago", city_b="La Vega", city_c="Puerto Plata",
        city_d="San Pedro de Macorís", city_e="Las Terrenas", city_f="Jarabacoa",
        carrier="Claro", neobank="Banreservas", cars="Corotos", cafe="Adrian Tropical",
        grocery="Jumbo", pets="Pet Happy", insurance="Seguros Universal",
        optical="Óptica Oviedo", hardware="Ferretería Ochoa", bus="Caribe Tours",
        park="Parque Colón", flowers="Floristería El Tulipán", bookstore="Librería Cuesta", internet="Altice",
    )},
}


def localize(text: str, replacements: Dict[str, str]) -> str:
    localized = text
    for source, destination in replacements.items():
        localized = localized.replace(source, destination)
    return localized


def main() -> int:
    selected = {code.strip().upper() for code in sys.argv[1:] if code.strip()}
    unknown = selected - set(LOCALES)
    if unknown:
        raise SystemExit(f"País no definido: {', '.join(sorted(unknown))}")
    with SOURCE.open("r", encoding="utf-8-sig", newline="") as handle:
        source_rows = list(csv.DictReader(handle))

    fields = (
        "prompt_id",
        "pair_id",
        "prompt_text",
        "categoria",
        "intencion",
        "ticket",
        "activo",
        "country",
        "idioma",
    )
    for country, config in LOCALES.items():
        if selected and country not in selected:
            continue
        destination = DATA_DIR / f"prompts-semilla-ads-{country.lower()}.csv"
        replacements = config["replacements"]
        with destination.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            for row in source_rows:
                pair_id = row["prompt_id"].split("-", 1)[1]
                writer.writerow(
                    {
                        "prompt_id": f"{country}-{pair_id}",
                        "pair_id": pair_id,
                        "prompt_text": localize(row["prompt_text"], replacements),
                        "categoria": row["categoria"],
                        "intencion": row["intencion"],
                        "ticket": row["ticket"],
                        "activo": row["activo"],
                        "country": country,
                        "idioma": config["language"],
                    }
                )
        print(f"{destination.relative_to(ROOT)}: {len(source_rows)} prompts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
