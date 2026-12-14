"""Carga y selección de prompts semilla localizados para la biblioteca de ads."""
from __future__ import annotations

import csv
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, Iterable, List

from sqlalchemy.exc import IntegrityError

from app.dashboard.models import ChatgptAdSeedPrompt

B2B_CATEGORIES = frozenset(
    {
        "finanzas",
        "crm",
        "productividad",
        "mailing",
        "diseno",
        "ia",
        "agencias",
        "geo",
        "seo",
        "erp",
        "ciberseguridad",
        "nube",
        "rrhh",
        "ecommerce",
        "automatizacion",
        "analytics",
        "helpdesk",
        "pagos",
        "firma_digital",
        "maquinaria",
        "equipos_medicos",
        "desarrollo_software",
        "logistica",
    }
)
HIGH_VALUE_CATEGORIES = frozenset(
    {
        "aire_acondicionado",
        "autos",
        "autobuses",
        "banca",
        "bebes",
        "bodas",
        "camping",
        "ciclismo",
        "cocina",
        "colchones",
        "cruceros",
        "cursos_online",
        "decoracion",
        "dental",
        "deportes",
        "educacion",
        "electrodomesticos",
        "electronica",
        "energia_solar",
        "entretenimiento",
        "fotografia",
        "gimnasios",
        "herramientas",
        "hogar",
        "hoteles",
        "idiomas",
        "inmobiliaria",
        "instrumentos_musicales",
        "internet_tv",
        "joyeria",
        "llantas",
        "mascotas",
        "maternidad",
        "movilidad",
        "mudanzas",
        "optica",
        "parques_tematicos",
        "perfumes",
        "prestamos",
        "relojes",
        "renta_autos",
        "salud",
        "seguridad_hogar",
        "seguros",
        "servicios_funerarios",
        "suplementos",
        "talleres_auto",
        "telecom",
        "viajes",
        "videojuegos",
        "erp",
        "ciberseguridad",
        "nube",
        "rrhh",
        "ecommerce",
        "automatizacion",
        "analytics",
        "helpdesk",
        "pagos",
        "firma_digital",
        "maquinaria",
        "equipos_medicos",
        "desarrollo_software",
        "logistica",
        "posgrados",
    }
)


def _key(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.sub(r"\s+", " ", text).strip().casefold()


def prompt_block(categoria: str) -> str:
    return "b2b" if _key(categoria) in B2B_CATEGORIES else "consumo"


def default_cadence_days(categoria: str) -> int:
    return 3 if prompt_block(categoria) == "b2b" else 1


def _value(row: Dict[str, Any], *names: str) -> str:
    normalized = {_key(key): value for key, value in row.items()}
    for name in names:
        value = normalized.get(_key(name))
        if value is not None:
            return str(value).strip()
    return ""


def _active(value: str) -> bool:
    normalized = _key(value)
    if normalized in ("", "1", "true", "si", "yes", "activo"):
        return True
    if normalized in ("0", "false", "no", "inactivo"):
        return False
    raise ValueError(f"activo inválido: {value!r}")


def parse_seed_row(
    row: Dict[str, Any],
    *,
    source: str,
    line_number: int,
    default_language: str = "",
) -> Dict[str, Any]:
    prompt_id = _value(row, "prompt_id").upper()
    prompt_text = _value(row, "prompt_text", "prompt")
    categoria = _value(row, "categoria", "categoría")
    intencion = _value(row, "intencion", "intención")
    ticket = _value(row, "ticket") or None
    country = (_value(row, "country", "pais", "país") or prompt_id.partition("-")[0]).upper()
    idioma = (_value(row, "idioma", "language") or default_language).lower()
    if not all((prompt_id, prompt_text, categoria, intencion, country, idioma)):
        raise ValueError(f"{source}:{line_number}: faltan columnas obligatorias")
    if len(country) != 2 or not country.isalpha():
        raise ValueError(f"{source}:{line_number}: country debe ser ISO-2")
    if not prompt_id.startswith(f"{country}-"):
        raise ValueError(
            f"{source}:{line_number}: prompt_id {prompt_id!r} debe empezar con {country}-"
        )
    pair_id = _value(row, "pair_id") or prompt_id.split("-", 1)[1]
    cadence_raw = _value(row, "cadencia_dias", "cadencia_días")
    try:
        cadence = int(cadence_raw) if cadence_raw else default_cadence_days(categoria)
    except ValueError as exc:
        raise ValueError(f"{source}:{line_number}: cadencia_dias inválida") from exc
    if cadence < 1:
        raise ValueError(f"{source}:{line_number}: cadencia_dias debe ser >= 1")
    block = _value(row, "bloque") or prompt_block(categoria)
    if _key(block) not in ("consumo", "b2b"):
        raise ValueError(f"{source}:{line_number}: bloque debe ser consumo o B2B")
    return {
        "prompt_id": prompt_id,
        "pair_id": pair_id.upper(),
        "prompt_text": prompt_text,
        "categoria": categoria,
        "intencion": intencion,
        "ticket": ticket,
        "activo": _active(_value(row, "activo")),
        "cadencia_dias": cadence,
        "country": country,
        "idioma": idioma,
        "bloque": _key(block),
    }


def read_seed_csv(path: Path, *, default_language: str = "") -> List[Dict[str, Any]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"{path}: CSV sin encabezados")
        return [
            parse_seed_row(
                row,
                source=str(path),
                line_number=index,
                default_language=default_language,
            )
            for index, row in enumerate(reader, start=2)
        ]


def load_seed_csvs(
    paths: Iterable[Path],
    db: Any,
    *,
    default_language: str = "",
    commit: bool = True,
    _retry_on_conflict: bool = True,
) -> Dict[str, int]:
    source_paths = list(paths)
    parsed: List[Dict[str, Any]] = []
    for raw_path in source_paths:
        path = Path(raw_path).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(path)
        parsed.extend(read_seed_csv(path, default_language=default_language))
    seen_ids: Dict[str, str] = {}
    seen_pairs: Dict[tuple[str, str], str] = {}
    for item in parsed:
        previous_country = seen_ids.setdefault(item["prompt_id"], item["country"])
        if previous_country != item["country"]:
            raise ValueError(f"{item['prompt_id']} aparece con dos países")
        pair_key = (item["country"], item["pair_id"])
        previous_id = seen_pairs.setdefault(pair_key, item["prompt_id"])
        if previous_id != item["prompt_id"]:
            raise ValueError(
                f"pair_id {item['pair_id']} está repetido en {item['country']}"
            )

    inserted = 0
    updated = 0
    try:
        for item in sorted(parsed, key=lambda value: value["prompt_id"]):
            row = db.get(ChatgptAdSeedPrompt, item["prompt_id"])
            if row is None:
                collision = (
                    db.query(ChatgptAdSeedPrompt)
                    .filter_by(country=item["country"], pair_id=item["pair_id"])
                    .one_or_none()
                )
                if collision is not None:
                    raise ValueError(
                        f"{item['country']}/{item['pair_id']} ya pertenece a {collision.prompt_id}"
                    )
                row = ChatgptAdSeedPrompt(**item)
                db.add(row)
                inserted += 1
            else:
                if row.country != item["country"]:
                    raise ValueError(
                        f"{item['prompt_id']} ya existe con country={row.country}"
                    )
                for field, value in item.items():
                    setattr(row, field, value)
                updated += 1
        if commit:
            db.commit()
        return {"rows": len(parsed), "inserted": inserted, "updated": updated}
    except IntegrityError:
        db.rollback()
        if commit and _retry_on_conflict:
            # Dos workers pueden arrancar juntos y decidir insertar las mismas filas.
            # Tras el rollback, una segunda lectura ve el commit ganador y actualiza.
            return load_seed_csvs(
                source_paths,
                db,
                default_language=default_language,
                commit=commit,
                _retry_on_conflict=False,
            )
        raise
    except Exception:
        db.rollback()
        raise
