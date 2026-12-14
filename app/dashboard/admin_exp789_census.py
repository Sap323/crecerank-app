"""
Censo y prompts de los experimentos 7, 8 y 9.

Módulo nuevo: no llama a Cloro ni a DataForSEO, y no toca los jobs de los
experimentos 4, 5 y 6. El censo se enumera con Google Places (barrido de
cuadrícula) y una segunda fuente por sector. Al cerrar, el conjunto que entra
en el análisis se congela con sha256. Las altas posteriores van a otra tabla
y no entran en ese hash.

Hash: JSON canónico UTF-8 (claves ordenadas, separadores compactos) y sha256
hex. Entran la celda (polígono, términos, paso de grilla, segunda fuente) y las
empresas del análisis. Quedan fuera el id de fila, places_raw, las marcas de
tiempo y exp789_censo_altas.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import math
import os
import re
import threading
import time
import unicodedata
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import httpx
from sqlalchemy.orm.attributes import flag_modified

logger = logging.getLogger(__name__)

CANONICAL_VERSION = 1
GOOGLE_PLACES_SOURCE = "google_places"
PLACES_SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
PLACES_FIELD_MASK = (
    "places.id,places.displayName,places.formattedAddress,places.nationalPhoneNumber,"
    "places.internationalPhoneNumber,places.websiteUri,places.location,places.businessStatus,"
    "places.types,nextPageToken"
)
GRID_STEP_DEG = 0.009
SATURATION_STREAK = 2
MAX_GRID_RECTS = 20000
PROMPTS_PER_CELL = 30
PROMPT_TIPOS = ("generica", "barrio", "necesidad", "presupuesto", "comparativa")
PILOT_CELDA_ID = "montevideo-clinicas-dentales"
STALE_JOB_SECONDS = 180
GLOBAL_CELDA = ""

_CLOSED = {"CLOSED_PERMANENTLY", "CLOSED_TEMPORARILY"}
_NON_PUBLIC_TYPES = {"route", "political", "locality", "administrative_area_level_1", "country"}
_POLY_PATH = Path(__file__).resolve().parent / "exp789_polygons.json"

_SECTORS: Dict[str, Dict[str, Any]] = {
    "clinicas_dentales": {
        "label": "Clínicas dentales",
        "terms": {
            "UY": ["clínica dental", "odontólogo", "policlínica dental"],
            "ES": ["clínica dental", "dentista", "odontólogo"],
        },
        "segunda": {
            "UY": ("colegio_odontologos_uruguay", "Colegio de Odontólogos del Uruguay"),
            "ES": (
                "colegio_odontologos_valencia",
                "Colegio Oficial de Odontólogos y Estomatólogos de Valencia",
            ),
        },
    },
    "medicina_estetica": {
        "label": "Medicina estética",
        "terms": {
            "UY": ["medicina estética", "clínica estética", "centro de estética"],
            "ES": ["medicina estética", "clínica de medicina estética", "centro de medicina estética"],
        },
        "segunda": {
            "UY": ("directorio_estetica_montevideo", "Directorio local de medicina estética (Montevideo)"),
            "ES": ("directorio_estetica_valencia", "Directorio local de medicina estética (Valencia)"),
        },
    },
    "despachos_abogados": {
        "label": "Despachos de abogados",
        "terms": {
            "UY": ["estudio jurídico", "abogado", "despacho de abogados"],
            "ES": ["despacho de abogados", "abogado", "bufete de abogados"],
        },
        "segunda": {
            "UY": ("colegio_abogados_uruguay", "Colegio de Abogados del Uruguay"),
            "ES": ("colegio_abogados_valencia", "Ilustre Colegio de Abogados de Valencia"),
        },
    },
}

_CITIES = (
    {"slug": "montevideo", "label": "Montevideo", "pais": "UY", "polygon": "montevideo"},
    {"slug": "valencia", "label": "Valencia", "pais": "ES", "polygon": "valencia"},
)


def cell_catalog() -> List[Dict[str, Any]]:
    polygons = _polygons()
    out: List[Dict[str, Any]] = []
    for city in _CITIES:
        for sector, spec in _SECTORS.items():
            celda_id = f"{city['slug']}-{sector.replace('_', '-')}"
            fuente_id, fuente_label = spec["segunda"][city["pais"]]
            out.append(
                {
                    "celda_id": celda_id,
                    "ciudad": city["label"],
                    "pais": city["pais"],
                    "sector": sector,
                    "sector_label": spec["label"],
                    "geojson": polygons[city["polygon"]],
                    "terminos": list(spec["terms"][city["pais"]]),
                    "es_piloto": celda_id == PILOT_CELDA_ID,
                    "segunda_fuente_id": fuente_id,
                    "segunda_fuente_label": fuente_label,
                }
            )
    return out


def known_celda_ids() -> set:
    return {c["celda_id"] for c in cell_catalog()}


def _polygons() -> Dict[str, Any]:
    data = json.loads(_POLY_PATH.read_text(encoding="utf-8"))
    return {"valencia": data["valencia"], "montevideo": data["montevideo"]}


def normalize_text(value: Optional[str]) -> str:
    raw = unicodedata.normalize("NFKD", value or "")
    raw = "".join(ch for ch in raw if not unicodedata.combining(ch))
    raw = raw.lower()
    raw = re.sub(r"[^a-z0-9]+", " ", raw)
    return " ".join(raw.split())


def normalize_phone(value: Optional[str], pais: str) -> str:
    digits = re.sub(r"\D", "", value or "")
    if digits.startswith("00"):
        digits = digits[2:]
    if pais == "UY" and digits.startswith("598") and len(digits) >= 11:
        digits = digits[3:]
    if pais == "ES" and digits.startswith("34") and len(digits) >= 11:
        digits = digits[2:]
    if pais == "UY" and digits.startswith("0") and len(digits) >= 8:
        digits = digits[1:]
    return digits


def dedupe_key(nombre: str, telefono: str, direccion: str) -> str:
    if not nombre or not (telefono or direccion):
        return ""
    return f"{nombre}|{telefono}|{direccion}"


def point_in_geojson(lng: float, lat: float, geojson: Dict[str, Any]) -> bool:
    if geojson.get("type") == "Polygon":
        return _point_in_polygon(lng, lat, geojson.get("coordinates") or [])
    if geojson.get("type") == "MultiPolygon":
        return any(_point_in_polygon(lng, lat, part) for part in geojson.get("coordinates") or [])
    return False


def _point_in_polygon(lng: float, lat: float, rings: Sequence[Sequence[Sequence[float]]]) -> bool:
    if not rings or not _point_in_ring(lng, lat, rings[0]):
        return False
    return not any(_point_in_ring(lng, lat, hole) for hole in rings[1:])


def _point_in_ring(lng: float, lat: float, ring: Sequence[Sequence[float]]) -> bool:
    inside = False
    if len(ring) < 4:
        return False
    for i in range(len(ring) - 1):
        x1, y1 = ring[i]
        x2, y2 = ring[i + 1]
        if (y1 > lat) != (y2 > lat):
            x_cross = (x2 - x1) * (lat - y1) / (y2 - y1) + x1
            if lng < x_cross:
                inside = not inside
    return inside


def _bbox(geojson: Dict[str, Any]) -> Tuple[float, float, float, float]:
    xs: List[float] = []
    ys: List[float] = []
    for lng, lat in _vertices(geojson):
        xs.append(lng)
        ys.append(lat)
    if not xs:
        raise ValueError("El polígono no tiene coordenadas")
    return min(xs), min(ys), max(xs), max(ys)


def _vertices(geojson: Dict[str, Any]) -> Iterable[Tuple[float, float]]:
    if geojson.get("type") == "Polygon":
        parts = [geojson.get("coordinates") or []]
    else:
        parts = geojson.get("coordinates") or []
    for part in parts:
        for ring in part:
            for pt in ring:
                yield float(pt[0]), float(pt[1])


def _edges(geojson: Dict[str, Any]) -> Iterable[Tuple[Tuple[float, float], Tuple[float, float]]]:
    if geojson.get("type") == "Polygon":
        parts = [geojson.get("coordinates") or []]
    else:
        parts = geojson.get("coordinates") or []
    for part in parts:
        for ring in part:
            for i in range(len(ring) - 1):
                yield (float(ring[i][0]), float(ring[i][1])), (float(ring[i + 1][0]), float(ring[i + 1][1]))


def grid_rectangles(geojson: Dict[str, Any], step_deg: float = GRID_STEP_DEG) -> List[Dict[str, float]]:
    if step_deg <= 0:
        raise ValueError("El paso de la grilla tiene que ser positivo")
    min_lng, min_lat, max_lng, max_lat = _bbox(geojson)
    rects: List[Dict[str, float]] = []
    lat = min_lat
    while lat < max_lat - 1e-12:
        lat_step = step_deg
        next_lat = min(lat + lat_step, max_lat)
        if next_lat - lat < 1e-8:
            break
        mid_lat = (lat + next_lat) / 2
        lng_step = step_deg / max(math.cos(math.radians(mid_lat)), 0.2)
        lng = min_lng
        while lng < max_lng - 1e-12:
            next_lng = min(lng + lng_step, max_lng)
            if next_lng - lng < 1e-8:
                break
            rect = (lng, lat, next_lng, next_lat)
            if _rectangle_intersects(rect, geojson):
                rects.append({"west": lng, "south": lat, "east": next_lng, "north": next_lat})
                if len(rects) > MAX_GRID_RECTS:
                    raise RuntimeError("La grilla supera el tope de seguridad. No se recortó el censo.")
            lng = next_lng
        lat = next_lat
    return rects


def _rectangle_intersects(
    rect: Tuple[float, float, float, float], geojson: Dict[str, Any]
) -> bool:
    west, south, east, north = rect
    samples = (
        (west, south),
        (east, south),
        (west, north),
        (east, north),
        ((west + east) / 2, (south + north) / 2),
    )
    if any(point_in_geojson(lng, lat, geojson) for lng, lat in samples):
        return True
    for lng, lat in _vertices(geojson):
        if west <= lng <= east and south <= lat <= north:
            return True
    corners = [(west, south), (east, south), (east, north), (west, north), (west, south)]
    rect_edges = list(zip(corners, corners[1:]))
    for a, b in _edges(geojson):
        for c, d in rect_edges:
            if _segments_intersect(a, b, c, d):
                return True
    return False


def _segments_intersect(p1, p2, p3, p4) -> bool:
    def orient(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    o1, o2 = orient(p1, p2, p3), orient(p1, p2, p4)
    o3, o4 = orient(p3, p4, p1), orient(p3, p4, p2)
    if o1 == 0 and o2 == 0 and o3 == 0 and o4 == 0:
        return _bbox_overlap(p1, p2, p3, p4)
    return (o1 > 0) != (o2 > 0) and (o3 > 0) != (o4 > 0)


def _bbox_overlap(p1, p2, p3, p4) -> bool:
    def span(a, b):
        return min(a[0], b[0]), max(a[0], b[0]), min(a[1], b[1]), max(a[1], b[1])

    a1, a2, a3, a4 = span(p1, p2)
    b1, b2, b3, b4 = span(p3, p4)
    return a1 <= b2 and b1 <= a2 and a3 <= b4 and b3 <= a4


def sweep_rectangle(client: Any, rectangle: Dict[str, float], terms: Sequence[str], region_code: str) -> Dict[str, Any]:
    """Cierra la cuadrícula cuando dos consultas seguidas no traen place_id nuevos."""
    seen: set = set()
    found: List[Dict[str, Any]] = []
    streak = 0
    terms_run: List[str] = []
    for term in terms:
        batch = client.search_all_pages(term, rectangle, region_code)
        terms_run.append(term)
        new = []
        for place in batch or []:
            pid = str(place.get("id") or "").strip()
            if not pid or pid in seen:
                continue
            seen.add(pid)
            new.append(place)
        found.extend(new)
        if new:
            streak = 0
        else:
            streak += 1
            if streak >= SATURATION_STREAK:
                break
        pause = getattr(client, "pause_sec", 0) or 0
        if pause and streak < SATURATION_STREAK:
            time.sleep(pause)
    return {
        "places": found,
        "queries": len(terms_run),
        "terms_run": terms_run,
        "saturated": streak >= SATURATION_STREAK,
    }


class PlacesTextSearchClient:
    """Text Search de Places con restricción rectangular. No usa DataForSEO."""

    def __init__(self, api_key: str, pause_sec: float = 0.2):
        self.api_key = api_key
        self.pause_sec = pause_sec

    def search_all_pages(self, text_query: str, rectangle: Dict[str, float], region_code: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        token = None
        for _ in range(3):
            body: Dict[str, Any] = {
                "textQuery": text_query,
                "pageSize": 20,
                "languageCode": "es",
                "regionCode": region_code,
                "locationRestriction": {
                    "rectangle": {
                        "low": {"latitude": rectangle["south"], "longitude": rectangle["west"]},
                        "high": {"latitude": rectangle["north"], "longitude": rectangle["east"]},
                    }
                },
            }
            if token:
                body["pageToken"] = token
            data = self._post(body)
            out.extend(data.get("places") or [])
            token = data.get("nextPageToken")
            if not token:
                break
            if self.pause_sec:
                time.sleep(self.pause_sec)
        return out

    def _post(self, body: Dict[str, Any]) -> Dict[str, Any]:
        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": self.api_key,
            "X-Goog-FieldMask": PLACES_FIELD_MASK,
        }
        with httpx.Client(timeout=30.0) as http:
            response = http.post(PLACES_SEARCH_URL, headers=headers, json=body)
        if response.status_code >= 400:
            detail = (response.text or "")[:300]
            raise RuntimeError(f"Places respondió {response.status_code}: {detail}")
        payload = response.json()
        return payload if isinstance(payload, dict) else {}


def places_client_from_env() -> PlacesTextSearchClient:
    key = (os.getenv("GOOGLE_PLACES_API_KEY") or "").strip()
    if not key:
        raise RuntimeError("GOOGLE_PLACES_API_KEY no configurada. El censo no se construye sin Places.")
    return PlacesTextSearchClient(key)


def empresa_from_place(place: Dict[str, Any], celda: Dict[str, Any]) -> Dict[str, Any]:
    loc = place.get("location") or {}
    nombre = str((place.get("displayName") or {}).get("text") or "").strip()
    telefono = str(place.get("internationalPhoneNumber") or place.get("nationalPhoneNumber") or "").strip()
    direccion = str(place.get("formattedAddress") or "").strip()
    website = str(place.get("websiteUri") or "").strip()
    status = str(place.get("businessStatus") or "").strip()
    lat = loc.get("latitude")
    lng = loc.get("longitude")
    lat_f = float(lat) if lat is not None else None
    lng_f = float(lng) if lng is not None else None
    if lat_f is not None and lng_f is not None:
        inside: Optional[bool] = point_in_geojson(lng_f, lat_f, celda["geojson"])
    else:
        inside = None
    if status == "OPERATIONAL":
        activo: Optional[bool] = True
        cerrado: Optional[bool] = False
    elif status in _CLOSED:
        activo = False
        cerrado = True
    else:
        activo = None
        cerrado = None
    atencion, atencion_motivo = _atencion_al_publico(place)
    nombre_n = normalize_text(nombre)
    tel_n = normalize_phone(telefono, celda["pais"])
    dir_n = normalize_text(direccion)
    pid = str(place.get("id") or "").strip() or None
    motivo = (
        f"business_status={status or 'desconocido'}; activo={_yn(activo)}; cerrado={_yn(cerrado)}; "
        f"dentro_poligono={_yn(inside)}; atencion_al_publico={_yn(atencion)} ({atencion_motivo}); "
        f"tiene_web={str(bool(website)).lower()}"
    )
    return _empresa(
        celda_pais=celda["pais"],
        place_id=pid,
        place_ids=[pid] if pid else [],
        nombre=nombre,
        telefono=telefono,
        direccion=direccion,
        lat=lat_f,
        lng=lng_f,
        website=website,
        business_status=status,
        activo=activo,
        cerrado=cerrado,
        direccion_dentro_poligono=inside,
        atencion_al_publico=atencion,
        fuentes=[{"fuente_id": GOOGLE_PLACES_SOURCE, "cruce_motivo": "barrido de cuadrícula"}],
        inclusion_motivo=motivo,
        places_raw=place,
        nombre_n=nombre_n,
        tel_n=tel_n,
        dir_n=dir_n,
    )


def empresa_from_second_source(row: Dict[str, str], celda: Dict[str, Any]) -> Dict[str, Any]:
    nombre = (row.get("nombre") or "").strip()
    telefono = (row.get("telefono") or "").strip()
    direccion = (row.get("direccion") or "").strip()
    website = (row.get("web") or "").strip()
    lat_f = _optional_float(row.get("lat"))
    lng_f = _optional_float(row.get("lng"))
    if lat_f is not None and lng_f is not None:
        inside: Optional[bool] = point_in_geojson(lng_f, lat_f, celda["geojson"])
    else:
        inside = None
    cerrado = _optional_bool(row.get("cerrado"))
    activo = (not cerrado) if cerrado is not None else None
    fuente_id = (row.get("fuente_id") or celda["segunda_fuente_id"]).strip()
    if fuente_id != celda["segunda_fuente_id"]:
        raise ValueError(
            f"fuente_id {fuente_id} no corresponde a la segunda fuente de la celda ({celda['segunda_fuente_id']})"
        )
    nombre_n = normalize_text(nombre)
    tel_n = normalize_phone(telefono, celda["pais"])
    dir_n = normalize_text(direccion)
    atencion: Optional[bool] = True if direccion else None
    atencion_motivo = "dirección en el registro" if direccion else "el registro no trae dirección"
    motivo = (
        f"segunda_fuente={fuente_id}; activo={_yn(activo)}; cerrado={_yn(cerrado)}; "
        f"dentro_poligono={_yn(inside)}; atencion_al_publico={_yn(atencion)} ({atencion_motivo}); "
        f"tiene_web={str(bool(website)).lower()}"
    )
    return _empresa(
        celda_pais=celda["pais"],
        place_id=None,
        place_ids=[],
        nombre=nombre,
        telefono=telefono,
        direccion=direccion,
        lat=lat_f,
        lng=lng_f,
        website=website,
        business_status="",
        activo=activo,
        cerrado=cerrado,
        direccion_dentro_poligono=inside,
        atencion_al_publico=atencion,
        fuentes=[{"fuente_id": fuente_id, "cruce_motivo": "registro importado"}],
        inclusion_motivo=motivo,
        places_raw=None,
        nombre_n=nombre_n,
        tel_n=tel_n,
        dir_n=dir_n,
    )


def _empresa(**kwargs: Any) -> Dict[str, Any]:
    return {
        "place_id": kwargs["place_id"],
        "place_ids": list(kwargs["place_ids"]),
        "nombre": kwargs["nombre"],
        "nombre_normalizado": kwargs["nombre_n"],
        "telefono": kwargs["telefono"],
        "telefono_normalizado": kwargs["tel_n"],
        "direccion": kwargs["direccion"],
        "direccion_normalizada": kwargs["dir_n"],
        "lat": kwargs["lat"],
        "lng": kwargs["lng"],
        "website": kwargs["website"],
        "tiene_web": bool(kwargs["website"]),
        "business_status": kwargs["business_status"],
        "activo": kwargs["activo"],
        "cerrado": kwargs["cerrado"],
        "direccion_dentro_poligono": kwargs["direccion_dentro_poligono"],
        "atencion_al_publico": kwargs["atencion_al_publico"],
        "fuentes": _sort_fuentes(kwargs["fuentes"]),
        "dedupe_key": dedupe_key(kwargs["nombre_n"], kwargs["tel_n"], kwargs["dir_n"]),
        "inclusion_motivo": kwargs["inclusion_motivo"],
        "places_raw": kwargs["places_raw"],
    }


def _atencion_al_publico(place: Dict[str, Any]) -> Tuple[Optional[bool], str]:
    types = {str(t) for t in (place.get("types") or [])}
    address = str(place.get("formattedAddress") or "").strip()
    if types and types <= _NON_PUBLIC_TYPES:
        return False, "tipos sin atención al público: " + ",".join(sorted(types))
    if address:
        return True, "dirección pública en la ficha"
    if types:
        return True, "tipo de ficha sin dirección"
    return None, "sin dirección ni tipo"


def _yn(value: Optional[bool]) -> str:
    if value is True:
        return "true"
    if value is False:
        return "false"
    return "null"


def _optional_float(value: Optional[str]) -> Optional[float]:
    text = (value or "").strip()
    if not text:
        return None
    return float(text.replace(",", "."))


def _optional_bool(value: Optional[str]) -> Optional[bool]:
    text = (value or "").strip().lower()
    if text in {"1", "true", "si", "sí", "yes"}:
        return True
    if text in {"0", "false", "no"}:
        return False
    return None


def _sort_fuentes(fuentes: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    cleaned = []
    for fuente in fuentes:
        cleaned.append(
            {
                "fuente_id": str(fuente.get("fuente_id") or ""),
                "cruce_motivo": str(fuente.get("cruce_motivo") or ""),
            }
        )
    return sorted(cleaned, key=lambda item: item["fuente_id"])


def find_match(rows: Sequence[Dict[str, Any]], incoming: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], str]:
    pid = incoming.get("place_id") or ""
    if pid:
        for row in rows:
            ids = set(row.get("place_ids") or [])
            if row.get("place_id"):
                ids.add(row["place_id"])
            if pid in ids:
                return row, "place_id"
    key = incoming.get("dedupe_key") or ""
    if key:
        for row in rows:
            if row.get("dedupe_key") == key:
                return row, "nombre+telefono+direccion"
    if incoming.get("nombre_normalizado") and incoming.get("direccion_normalizada"):
        phone_in = incoming.get("telefono_normalizado") or ""
        for row in rows:
            if row.get("nombre_normalizado") != incoming["nombre_normalizado"]:
                continue
            if row.get("direccion_normalizada") != incoming["direccion_normalizada"]:
                continue
            phone_row = row.get("telefono_normalizado") or ""
            if phone_in and phone_row and phone_in != phone_row:
                continue
            if not phone_in or not phone_row:
                return row, "nombre+direccion (telefono ausente en una fuente)"
    return None, ""


def apply_merge(base: Dict[str, Any], incoming: Dict[str, Any], match_motivo: str) -> Dict[str, Any]:
    merged = dict(base)
    fuentes = list(base.get("fuentes") or [])
    known = {f.get("fuente_id") for f in fuentes}
    for fuente in incoming.get("fuentes") or []:
        fid = fuente.get("fuente_id")
        if not fid or fid in known:
            continue
        fuentes.append({"fuente_id": fid, "cruce_motivo": match_motivo or fuente.get("cruce_motivo") or ""})
        known.add(fid)
    merged["fuentes"] = _sort_fuentes(fuentes)
    ids = list(base.get("place_ids") or [])
    if base.get("place_id") and base["place_id"] not in ids:
        ids.append(base["place_id"])
    for pid in incoming.get("place_ids") or []:
        if pid and pid not in ids:
            ids.append(pid)
    if incoming.get("place_id") and incoming["place_id"] not in ids:
        ids.append(incoming["place_id"])
    merged["place_ids"] = sorted(ids)
    if not merged.get("place_id") and incoming.get("place_id"):
        merged["place_id"] = incoming["place_id"]
    for field in ("nombre", "telefono", "direccion", "website"):
        if not (merged.get(field) or "") and (incoming.get(field) or ""):
            merged[field] = incoming[field]
    if not merged.get("telefono_normalizado") and incoming.get("telefono_normalizado"):
        merged["telefono_normalizado"] = incoming["telefono_normalizado"]
    if not merged.get("direccion_normalizada") and incoming.get("direccion_normalizada"):
        merged["direccion_normalizada"] = incoming["direccion_normalizada"]
    if not merged.get("nombre_normalizado") and incoming.get("nombre_normalizado"):
        merged["nombre_normalizado"] = incoming["nombre_normalizado"]
    if merged.get("lat") is None and incoming.get("lat") is not None:
        merged["lat"] = incoming["lat"]
        merged["lng"] = incoming["lng"]
        merged["direccion_dentro_poligono"] = incoming.get("direccion_dentro_poligono")
    merged["tiene_web"] = bool(merged.get("website"))
    merged["dedupe_key"] = dedupe_key(
        merged.get("nombre_normalizado") or "",
        merged.get("telefono_normalizado") or "",
        merged.get("direccion_normalizada") or "",
    )
    if merged.get("cerrado") is None and incoming.get("cerrado") is not None:
        merged["cerrado"] = incoming["cerrado"]
        merged["activo"] = incoming.get("activo")
        merged["business_status"] = incoming.get("business_status") or merged.get("business_status") or ""
    elif (
        merged.get("cerrado") is not None
        and incoming.get("cerrado") is not None
        and merged.get("cerrado") != incoming.get("cerrado")
    ):
        note = " estado en conflicto entre fuentes"
        if note not in (merged.get("inclusion_motivo") or ""):
            merged["inclusion_motivo"] = (merged.get("inclusion_motivo") or "") + ";" + note
    if not merged.get("places_raw") and incoming.get("places_raw"):
        merged["places_raw"] = incoming["places_raw"]
    return merged


def assemble_empresas(
    celda: Dict[str, Any],
    places: Sequence[Dict[str, Any]],
    segunda: Optional[Sequence[Dict[str, str]]] = None,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for place in places:
        _merge_memory(rows, empresa_from_place(place, celda))
    for raw in segunda or []:
        _merge_memory(rows, empresa_from_second_source(raw, celda))
    return rows


def _merge_memory(rows: List[Dict[str, Any]], incoming: Dict[str, Any]) -> None:
    hit, motivo = find_match(rows, incoming)
    if hit is None:
        rows.append(incoming)
        return
    merged = apply_merge(hit, incoming, motivo)
    hit.clear()
    hit.update(merged)


def overlap_counts(empresas: Sequence[Dict[str, Any]], segunda_fuente_id: str) -> Dict[str, int]:
    solo_places = solo_segunda = ambas = otras = 0
    for empresa in empresas:
        ids = {f.get("fuente_id") for f in empresa.get("fuentes") or []}
        has_places = GOOGLE_PLACES_SOURCE in ids
        has_second = segunda_fuente_id in ids
        if has_places and has_second:
            ambas += 1
        elif has_places:
            solo_places += 1
        elif has_second:
            solo_segunda += 1
        else:
            otras += 1
    return {
        "solo_places": solo_places,
        "solo_segunda": solo_segunda,
        "ambas": ambas,
        "otras": otras,
    }


def _fmt_coord(value: Optional[float], places: int) -> Optional[str]:
    if value is None:
        return None
    return f"{round(float(value), places):.{places}f}"


def _canon_geo(geojson: Dict[str, Any]) -> Dict[str, Any]:
    def conv(obj: Any) -> Any:
        if isinstance(obj, float):
            return _fmt_coord(obj, 5)
        if isinstance(obj, list):
            return [conv(item) for item in obj]
        if isinstance(obj, dict):
            return {key: conv(obj[key]) for key in obj}
        return obj

    return conv(geojson)


def canonical_empresa(empresa: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "activo": empresa.get("activo"),
        "atencion_al_publico": empresa.get("atencion_al_publico"),
        "business_status": empresa.get("business_status") or "",
        "cerrado": empresa.get("cerrado"),
        "dedupe_key": empresa.get("dedupe_key") or "",
        "direccion": empresa.get("direccion") or "",
        "direccion_dentro_poligono": empresa.get("direccion_dentro_poligono"),
        "direccion_normalizada": empresa.get("direccion_normalizada") or "",
        "fuentes": _sort_fuentes(empresa.get("fuentes") or []),
        "inclusion_motivo": empresa.get("inclusion_motivo") or "",
        "lat": _fmt_coord(empresa.get("lat"), 7),
        "lng": _fmt_coord(empresa.get("lng"), 7),
        "nombre": empresa.get("nombre") or "",
        "nombre_normalizado": empresa.get("nombre_normalizado") or "",
        "place_id": empresa.get("place_id") or "",
        "place_ids": sorted(empresa.get("place_ids") or []),
        "telefono": empresa.get("telefono") or "",
        "telefono_normalizado": empresa.get("telefono_normalizado") or "",
        "tiene_web": bool(empresa.get("tiene_web")),
        "website": empresa.get("website") or "",
    }


def _empresa_sort_key(empresa: Dict[str, Any]) -> Tuple[str, str, str, str]:
    return (
        empresa.get("place_id") or "",
        empresa.get("dedupe_key") or "",
        empresa.get("nombre_normalizado") or "",
        empresa.get("direccion_normalizada") or "",
    )


def census_cell_payload(celda: Dict[str, Any], empresas: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    ordered = [canonical_empresa(row) for row in sorted(empresas, key=_empresa_sort_key)]
    return {
        "version": CANONICAL_VERSION,
        "kind": "censo_celda",
        "celda_id": celda["celda_id"],
        "pais": celda["pais"],
        "ciudad": celda["ciudad"],
        "sector": celda["sector"],
        "geojson": _canon_geo(celda["geojson"]),
        "terminos": list(celda["terminos"]),
        "grid_step_deg": f"{GRID_STEP_DEG:.4f}",
        "segunda_fuente_id": celda["segunda_fuente_id"],
        "empresas": ordered,
    }


def census_global_payload(cell_payloads: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    ordered = sorted(cell_payloads, key=lambda item: item["celda_id"])
    return {"version": CANONICAL_VERSION, "kind": "censo", "celdas": ordered}


def sha256_payload(payload: Dict[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def parse_prompts_csv(csv_text: str) -> List[Dict[str, str]]:
    rows = _csv_rows(csv_text)
    required = {"prompt_id", "celda_id", "tipo", "persona", "prompt_es"}
    if not rows:
        raise ValueError("El CSV de prompts está vacío")
    missing = required - set(rows[0].keys())
    if missing:
        raise ValueError("Faltan columnas de prompts: " + ", ".join(sorted(missing)))
    known = known_celda_ids()
    parsed: List[Dict[str, str]] = []
    seen = set()
    per_cell: Dict[str, int] = {}
    for row in rows:
        prompt_id = (row.get("prompt_id") or "").strip()
        celda_id = (row.get("celda_id") or "").strip()
        tipo = (row.get("tipo") or "").strip().lower()
        persona = (row.get("persona") or "").strip()
        prompt_es = (row.get("prompt_es") or "").strip()
        if not prompt_id or not celda_id or not persona or not prompt_es:
            raise ValueError("Cada prompt necesita prompt_id, celda_id, persona y prompt_es")
        if celda_id not in known:
            raise ValueError(f"celda_id desconocida: {celda_id}")
        if tipo not in PROMPT_TIPOS:
            raise ValueError(f"tipo inválido en {prompt_id}: {tipo}")
        key = (celda_id, prompt_id)
        if key in seen:
            raise ValueError(f"prompt_id repetido en la celda {celda_id}: {prompt_id}")
        seen.add(key)
        per_cell[celda_id] = per_cell.get(celda_id, 0) + 1
        parsed.append(
            {
                "prompt_id": prompt_id,
                "celda_id": celda_id,
                "tipo": tipo,
                "persona": persona,
                "prompt_es": prompt_es,
            }
        )
    bad = [cid for cid, count in sorted(per_cell.items()) if count != PROMPTS_PER_CELL]
    if bad:
        detail = ", ".join(f"{cid} ({per_cell[cid]})" for cid in bad)
        raise ValueError(f"Cada celda tiene que traer {PROMPTS_PER_CELL} prompts. Revisar: {detail}")
    return parsed


def prompts_cell_payload(celda_id: str, prompts: Sequence[Dict[str, str]]) -> Dict[str, Any]:
    ordered = sorted(prompts, key=lambda row: row["prompt_id"])
    return {
        "version": CANONICAL_VERSION,
        "kind": "prompts_celda",
        "celda_id": celda_id,
        "prompts": [
            {
                "prompt_id": row["prompt_id"],
                "celda_id": row["celda_id"],
                "tipo": row["tipo"],
                "persona": row["persona"],
                "prompt_es": row["prompt_es"],
            }
            for row in ordered
        ],
    }


def prompts_global_payload(cell_payloads: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    ordered = sorted(cell_payloads, key=lambda item: item["celda_id"])
    return {"version": CANONICAL_VERSION, "kind": "prompts", "celdas": ordered}


def parse_second_source_csv(csv_text: str) -> List[Dict[str, str]]:
    rows = _csv_rows(csv_text)
    if not rows or "nombre" not in rows[0]:
        raise ValueError("El CSV de la segunda fuente necesita la columna nombre")
    parsed = []
    for row in rows:
        nombre = (row.get("nombre") or "").strip()
        if not nombre:
            continue
        parsed.append(
            {
                "nombre": nombre,
                "telefono": (row.get("telefono") or "").strip(),
                "direccion": (row.get("direccion") or "").strip(),
                "web": (row.get("web") or row.get("sitio_web") or row.get("website") or "").strip(),
                "lat": (row.get("lat") or "").strip(),
                "lng": (row.get("lng") or "").strip(),
                "cerrado": (row.get("cerrado") or "").strip(),
                "fuente_id": (row.get("fuente_id") or "").strip(),
            }
        )
    if not parsed:
        raise ValueError("La segunda fuente no trae empresas")
    return parsed


def _csv_rows(csv_text: str) -> List[Dict[str, str]]:
    text = (csv_text or "").lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise ValueError("El CSV está vacío")
    header = text.split("\n", 1)[0]
    delimiter = ";" if header.count(";") > header.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames:
        raise ValueError("El CSV no tiene cabecera")
    rows = []
    for raw in reader:
        item = {}
        empty = True
        for key, value in raw.items():
            if key is None:
                continue
            name = key.strip().lower()
            item[name] = (value or "").strip()
            if item[name]:
                empty = False
        if not empty:
            rows.append(item)
    return rows


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def _session():
    import app.auth.models  # noqa: F401
    import app.billing.models  # noqa: F401
    from app.database import SessionLocal

    return SessionLocal()


def _models():
    from app.dashboard.models import (
        Exp789Celda,
        Exp789CensoAlta,
        Exp789CensoEmpresa,
        Exp789CensoJob,
        Exp789Congelado,
        Exp789Prompt,
    )

    return {
        "celda": Exp789Celda,
        "empresa": Exp789CensoEmpresa,
        "alta": Exp789CensoAlta,
        "job": Exp789CensoJob,
        "congelado": Exp789Congelado,
        "prompt": Exp789Prompt,
    }


def ensure_cells(db) -> None:
    models = _models()
    Celda = models["celda"]
    frozen_ids = {
        row.celda_id
        for row in db.query(models["congelado"]).filter(models["congelado"].kind == "censo").all()
        if row.celda_id
    }
    for spec in cell_catalog():
        row = db.get(Celda, spec["celda_id"])
        if row is None:
            db.add(Celda(**spec))
            continue
        if spec["celda_id"] in frozen_ids:
            continue
        row.ciudad = spec["ciudad"]
        row.pais = spec["pais"]
        row.sector = spec["sector"]
        row.sector_label = spec["sector_label"]
        row.geojson = spec["geojson"]
        row.terminos = spec["terminos"]
        row.es_piloto = spec["es_piloto"]
        row.segunda_fuente_id = spec["segunda_fuente_id"]
        row.segunda_fuente_label = spec["segunda_fuente_label"]
        flag_modified(row, "geojson")
        flag_modified(row, "terminos")
    db.flush()


def _celda_dict(row) -> Dict[str, Any]:
    return {
        "celda_id": row.celda_id,
        "ciudad": row.ciudad,
        "pais": row.pais,
        "sector": row.sector,
        "sector_label": row.sector_label,
        "geojson": row.geojson,
        "terminos": list(row.terminos or []),
        "es_piloto": bool(row.es_piloto),
        "segunda_fuente_id": row.segunda_fuente_id,
        "segunda_fuente_label": row.segunda_fuente_label,
    }


def _record_from_row(row) -> Dict[str, Any]:
    return {
        "place_id": row.place_id,
        "place_ids": list(row.place_ids or []),
        "nombre": row.nombre or "",
        "nombre_normalizado": row.nombre_normalizado or "",
        "telefono": row.telefono or "",
        "telefono_normalizado": row.telefono_normalizado or "",
        "direccion": row.direccion or "",
        "direccion_normalizada": row.direccion_normalizada or "",
        "lat": row.lat,
        "lng": row.lng,
        "website": row.website or "",
        "tiene_web": bool(row.tiene_web),
        "business_status": row.business_status or "",
        "activo": row.activo,
        "cerrado": row.cerrado,
        "direccion_dentro_poligono": row.direccion_dentro_poligono,
        "atencion_al_publico": row.atencion_al_publico,
        "fuentes": list(row.fuentes or []),
        "dedupe_key": row.dedupe_key or "",
        "inclusion_motivo": row.inclusion_motivo or "",
        "places_raw": row.places_raw,
    }


def _write_row(row, data: Dict[str, Any], motivo_alta: Optional[str] = None) -> None:
    row.place_id = data.get("place_id")
    row.place_ids = list(data.get("place_ids") or [])
    row.nombre = data.get("nombre") or ""
    row.nombre_normalizado = data.get("nombre_normalizado") or ""
    row.telefono = data.get("telefono") or ""
    row.telefono_normalizado = data.get("telefono_normalizado") or ""
    row.direccion = data.get("direccion") or ""
    row.direccion_normalizada = data.get("direccion_normalizada") or ""
    row.lat = data.get("lat")
    row.lng = data.get("lng")
    row.website = data.get("website") or ""
    row.tiene_web = bool(data.get("tiene_web"))
    row.business_status = data.get("business_status") or ""
    row.activo = data.get("activo")
    row.cerrado = data.get("cerrado")
    row.direccion_dentro_poligono = data.get("direccion_dentro_poligono")
    row.atencion_al_publico = data.get("atencion_al_publico")
    row.fuentes = _sort_fuentes(data.get("fuentes") or [])
    row.dedupe_key = data.get("dedupe_key") or ""
    row.inclusion_motivo = data.get("inclusion_motivo") or ""
    row.places_raw = data.get("places_raw")
    flag_modified(row, "place_ids")
    flag_modified(row, "fuentes")
    flag_modified(row, "places_raw")
    if motivo_alta is not None and hasattr(row, "motivo_alta"):
        row.motivo_alta = motivo_alta


def _find_db(db, model, celda_id: str, incoming: Dict[str, Any]):
    pid = incoming.get("place_id") or ""
    if pid:
        hit = db.query(model).filter(model.celda_id == celda_id, model.place_id == pid).first()
        if hit:
            return hit, "place_id"
        hit = db.query(model).filter(model.celda_id == celda_id, model.place_ids.contains([pid])).first()
        if hit:
            return hit, "place_id"
    key = incoming.get("dedupe_key") or ""
    if key:
        hit = db.query(model).filter(model.celda_id == celda_id, model.dedupe_key == key).first()
        if hit:
            return hit, "nombre+telefono+direccion"
    if incoming.get("nombre_normalizado") and incoming.get("direccion_normalizada"):
        phone_in = incoming.get("telefono_normalizado") or ""
        candidates = (
            db.query(model)
            .filter(
                model.celda_id == celda_id,
                model.nombre_normalizado == incoming["nombre_normalizado"],
                model.direccion_normalizada == incoming["direccion_normalizada"],
            )
            .all()
        )
        for hit in candidates:
            phone_row = hit.telefono_normalizado or ""
            if phone_in and phone_row and phone_in != phone_row:
                continue
            if not phone_in or not phone_row:
                return hit, "nombre+direccion (telefono ausente en una fuente)"
    return None, ""


def upsert_empresa(db, celda_id: str, incoming: Dict[str, Any], *, frozen: bool) -> str:
    models = _models()
    if frozen:
        hit, _motivo = _find_db(db, models["empresa"], celda_id, incoming)
        if hit:
            return "ya_en_censo"
        hit, motivo = _find_db(db, models["alta"], celda_id, incoming)
        if hit:
            _write_row(hit, apply_merge(_record_from_row(hit), incoming, motivo))
            return "alta_actualizada"
        row = models["alta"](id=str(uuid.uuid4()), celda_id=celda_id)
        _write_row(row, incoming, motivo_alta="descubierta despues del congelado")
        db.add(row)
        db.flush()
        return "alta_nueva"
    hit, motivo = _find_db(db, models["empresa"], celda_id, incoming)
    if hit:
        _write_row(hit, apply_merge(_record_from_row(hit), incoming, motivo))
        return "fusionada"
    row = models["empresa"](id=str(uuid.uuid4()), celda_id=celda_id)
    _write_row(row, incoming)
    db.add(row)
    db.flush()
    return "nueva"


def _frozen_map(db, kind: str) -> Dict[str, Any]:
    models = _models()
    rows = db.query(models["congelado"]).filter(models["congelado"].kind == kind).all()
    return {row.celda_id: row for row in rows}


def _is_cell_frozen(db, kind: str, celda_id: str) -> bool:
    return celda_id in _frozen_map(db, kind)


def import_second_source(celda_id: str, csv_text: str) -> Dict[str, Any]:
    db = _session()
    try:
        ensure_cells(db)
        models = _models()
        cell = db.get(models["celda"], celda_id)
        if cell is None:
            raise ValueError("Celda desconocida")
        parsed = parse_second_source_csv(csv_text)
        frozen = _is_cell_frozen(db, "censo", celda_id)
        counts = {"nueva": 0, "fusionada": 0, "ya_en_censo": 0, "alta_nueva": 0, "alta_actualizada": 0}
        for raw in parsed:
            incoming = empresa_from_second_source(raw, _celda_dict(cell))
            outcome = upsert_empresa(db, celda_id, incoming, frozen=frozen)
            counts[outcome] = counts.get(outcome, 0) + 1
        db.commit()
        return {"celda_id": celda_id, "frozen": frozen, "filas": len(parsed), **counts}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def prompt_template(celda_id: str) -> Dict[str, Any]:
    """CSV de los 30 prompts preparados para esa celda. No importa ni congela."""
    filename = _PROMPT_FILES.get(celda_id or "")
    if not filename:
        raise ValueError("Esta celda no tiene prompts preparados.")
    path = Path(__file__).resolve().parents[2] / "data" / filename
    if not path.is_file():
        raise ValueError("No está el archivo de prompts de esta celda.")
    text = path.read_text(encoding="utf-8")
    rows = parse_prompts_csv(text)
    own = [row for row in rows if row["celda_id"] == celda_id]
    if len(own) != PROMPTS_PER_CELL:
        raise ValueError(f"El archivo de {celda_id} no tiene {PROMPTS_PER_CELL} prompts.")
    return {"celda_id": celda_id, "prompts": len(own), "csv": text}


def import_prompts(csv_text: str) -> Dict[str, Any]:
    parsed = parse_prompts_csv(csv_text)
    db = _session()
    try:
        ensure_cells(db)
        models = _models()
        frozen = _frozen_map(db, "prompts")
        cells = {row["celda_id"] for row in parsed}
        locked = sorted(cid for cid in cells if cid in frozen)
        if locked:
            raise ValueError("Esos prompts ya están congelados: " + ", ".join(locked))
        for celda_id in cells:
            db.query(models["prompt"]).filter(models["prompt"].celda_id == celda_id).delete(synchronize_session=False)
        for row in parsed:
            db.add(
                models["prompt"](
                    id=str(uuid.uuid4()),
                    celda_id=row["celda_id"],
                    prompt_id=row["prompt_id"],
                    tipo=row["tipo"],
                    persona=row["persona"],
                    prompt_es=row["prompt_es"],
                )
            )
        db.commit()
        return {"celdas": sorted(cells), "prompts": len(parsed)}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _load_empresas(db, celda_id: str) -> List[Dict[str, Any]]:
    models = _models()
    rows = (
        db.query(models["empresa"])
        .filter(models["empresa"].celda_id == celda_id)
        .all()
    )
    return [_record_from_row(row) for row in rows]


def _load_prompts(db, celda_id: str) -> List[Dict[str, str]]:
    models = _models()
    rows = db.query(models["prompt"]).filter(models["prompt"].celda_id == celda_id).all()
    return [
        {
            "prompt_id": row.prompt_id,
            "celda_id": row.celda_id,
            "tipo": row.tipo,
            "persona": row.persona,
            "prompt_es": row.prompt_es,
        }
        for row in rows
    ]


def _store_freeze(db, kind: str, celda_id: str, digest: str, row_count: int):
    models = _models()
    row = (
        db.query(models["congelado"])
        .filter(models["congelado"].kind == kind, models["congelado"].celda_id == celda_id)
        .first()
    )
    if row is None:
        row = models["congelado"](
            id=str(uuid.uuid4()),
            kind=kind,
            celda_id=celda_id,
            sha256=digest,
            row_count=row_count,
            frozen_at=_now(),
        )
        db.add(row)
    return row


def _refresh_global_census_hash(db) -> Dict[str, Any]:
    models = _models()
    frozen = _frozen_map(db, "censo")
    payloads = []
    for celda_id, row in sorted(frozen.items()):
        if not celda_id:
            continue
        cell = db.get(models["celda"], celda_id)
        payload = census_cell_payload(_celda_dict(cell), _load_empresas(db, celda_id))
        payloads.append(payload)
    if not payloads:
        existing = frozen.get(GLOBAL_CELDA)
        if existing:
            db.delete(existing)
        return {"sha256": None, "row_count": 0, "frozen_at": None}
    global_payload = census_global_payload(payloads)
    digest = sha256_payload(global_payload)
    total = sum(len(item["empresas"]) for item in payloads)
    stored = frozen.get(GLOBAL_CELDA)
    if stored is None:
        stored = _store_freeze(db, "censo", GLOBAL_CELDA, digest, total)
    else:
        stored.sha256 = digest
        stored.row_count = total
        stored.frozen_at = _now()
    return {"sha256": digest, "row_count": total, "frozen_at": _iso(stored.frozen_at)}


def freeze_census(celda_id: Optional[str] = None) -> Dict[str, Any]:
    db = _session()
    try:
        ensure_cells(db)
        models = _models()
        frozen = _frozen_map(db, "censo")
        if celda_id:
            cell = db.get(models["celda"], celda_id)
            if cell is None:
                raise ValueError("Celda desconocida")
            targets = [cell]
        else:
            targets = []
            for cell in db.query(models["celda"]).order_by(models["celda"].celda_id).all():
                if cell.celda_id in frozen:
                    continue
                count = db.query(models["empresa"]).filter(models["empresa"].celda_id == cell.celda_id).count()
                if count:
                    targets.append(cell)
            if not targets:
                raise ValueError("No hay celdas con empresas pendientes de congelar")
        frozen_now = []
        for cell in targets:
            if cell.celda_id in frozen:
                row = frozen[cell.celda_id]
                frozen_now.append(
                    {"celda_id": cell.celda_id, "sha256": row.sha256, "row_count": row.row_count, "ya_congelada": True}
                )
                continue
            empresas = _load_empresas(db, cell.celda_id)
            if not empresas:
                raise ValueError(f"{cell.celda_id} no tiene empresas para congelar")
            payload = census_cell_payload(_celda_dict(cell), empresas)
            digest = sha256_payload(payload)
            stored = _store_freeze(db, "censo", cell.celda_id, digest, len(empresas))
            frozen_now.append(
                {
                    "celda_id": cell.celda_id,
                    "sha256": digest,
                    "row_count": len(empresas),
                    "ya_congelada": False,
                    "frozen_at": _iso(stored.frozen_at),
                }
            )
        db.flush()
        global_hash = _refresh_global_census_hash(db)
        db.commit()
        return {"celdas": frozen_now, "censo": global_hash}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _refresh_global_prompts_hash(db) -> Dict[str, Any]:
    frozen = _frozen_map(db, "prompts")
    payloads = []
    for celda_id in sorted(cid for cid in frozen if cid):
        prompts = _load_prompts(db, celda_id)
        payloads.append(prompts_cell_payload(celda_id, prompts))
    if not payloads:
        existing = frozen.get(GLOBAL_CELDA)
        if existing:
            db.delete(existing)
        return {"sha256": None, "row_count": 0, "frozen_at": None}
    digest = sha256_payload(prompts_global_payload(payloads))
    total = sum(len(item["prompts"]) for item in payloads)
    stored = frozen.get(GLOBAL_CELDA)
    if stored is None:
        stored = _store_freeze(db, "prompts", GLOBAL_CELDA, digest, total)
    else:
        stored.sha256 = digest
        stored.row_count = total
        stored.frozen_at = _now()
    return {"sha256": digest, "row_count": total, "frozen_at": _iso(stored.frozen_at)}


def freeze_prompts(celda_id: Optional[str] = None) -> Dict[str, Any]:
    db = _session()
    try:
        ensure_cells(db)
        models = _models()
        frozen = _frozen_map(db, "prompts")
        if celda_id:
            if db.get(models["celda"], celda_id) is None:
                raise ValueError("Celda desconocida")
            targets = [celda_id]
        else:
            present = {
                row[0]
                for row in db.query(models["prompt"].celda_id).distinct().all()
            }
            targets = sorted(cid for cid in present if cid not in frozen)
            if not targets:
                raise ValueError("No hay prompts pendientes de congelar")
        frozen_now = []
        for cid in targets:
            if cid in frozen:
                row = frozen[cid]
                frozen_now.append({"celda_id": cid, "sha256": row.sha256, "row_count": row.row_count, "ya_congelada": True})
                continue
            prompts = _load_prompts(db, cid)
            if len(prompts) != PROMPTS_PER_CELL:
                raise ValueError(f"{cid} tiene {len(prompts)} prompts; hacen falta {PROMPTS_PER_CELL}")
            payload = prompts_cell_payload(cid, prompts)
            digest = sha256_payload(payload)
            stored = _store_freeze(db, "prompts", cid, digest, len(prompts))
            frozen_now.append(
                {
                    "celda_id": cid,
                    "sha256": digest,
                    "row_count": len(prompts),
                    "ya_congelada": False,
                    "frozen_at": _iso(stored.frozen_at),
                }
            )
        db.flush()
        global_hash = _refresh_global_prompts_hash(db)
        db.commit()
        return {"celdas": frozen_now, "prompts": global_hash}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _vertex_count(geojson: Dict[str, Any]) -> int:
    return sum(1 for _ in _vertices(geojson))


_CHECKLIST_ZONAS = {"UY": "America/Montevideo", "ES": "Europe/Madrid"}
_CHECKLIST_STALE_SECONDS = 900
_PROMPT_FILES = {
    "montevideo-clinicas-dentales": "exp789-prompts-montevideo-clinicas-dentales.csv",
    "montevideo-despachos-abogados": "exp789-prompts-montevideo-despachos-abogados.csv",
    "montevideo-medicina-estetica": "exp789-prompts-montevideo-medicina-estetica.csv",
    "valencia-clinicas-dentales": "exp789-prompts-valencia-clinicas-dentales.csv",
    "valencia-despachos-abogados": "exp789-prompts-valencia-despachos-abogados.csv",
    "valencia-medicina-estetica": "exp789-prompts-valencia-medicina-estetica.csv",
}


def _checklist_zone(pais: str) -> ZoneInfo:
    return ZoneInfo(_CHECKLIST_ZONAS.get((pais or "").upper(), "America/Montevideo"))


def _checklist_day(moment: Optional[datetime], pais: str) -> Optional[str]:
    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(_checklist_zone(pais)).date().isoformat()


def _checklist_stale(status: str, heartbeat: Optional[datetime], created: Optional[datetime], now: datetime) -> bool:
    if status not in ("queued", "running"):
        return False
    beat = heartbeat or created
    if beat is None:
        return True
    if beat.tzinfo is None:
        beat = beat.replace(tzinfo=timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return (now - beat).total_seconds() > _CHECKLIST_STALE_SECONDS


def _checklist_item(item_id: str, label: str, estado: str, cuando: Optional[datetime] = None, detalle: str = "") -> Dict[str, Any]:
    return {
        "id": item_id,
        "label": label,
        "estado": estado,
        "cuando": _iso(cuando),
        "detalle": detalle,
    }


def build_checklist(
    *,
    pais: str,
    empresas: int,
    censo_sha256: Optional[str],
    censo_frozen_at: Optional[datetime],
    prompts_n: int,
    prompts_sha256: Optional[str],
    prompts_frozen_at: Optional[datetime],
    measure_jobs: Sequence[Dict[str, Any]],
    speed_jobs: Sequence[Dict[str, Any]],
    runs: Sequence[Dict[str, Any]],
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Hecho, en curso y falta de una celda. No escribe nada."""
    now = now or _now()
    items: List[Dict[str, Any]] = []
    if censo_sha256:
        items.append(_checklist_item("censo", "Censo congelado", "hecho", censo_frozen_at, f"{empresas} empresas"))
    elif empresas:
        items.append(_checklist_item("censo", "Censo congelado", "falta", None, f"{empresas} empresas sin congelar"))
    else:
        items.append(_checklist_item("censo", "Censo congelado", "falta", None, "Sin empresas"))

    if prompts_sha256 and prompts_n == 30:
        items.append(_checklist_item("prompts", "30 prompts congelados", "hecho", prompts_frozen_at))
    elif prompts_n and not prompts_sha256:
        items.append(_checklist_item("prompts", "30 prompts congelados", "falta", None, f"{prompts_n} cargados, sin congelar"))
    elif prompts_n:
        items.append(_checklist_item("prompts", "30 prompts congelados", "falta", None, f"{prompts_n} de 30"))
    else:
        items.append(_checklist_item("prompts", "30 prompts congelados", "falta"))

    round_finished: Dict[int, Optional[datetime]] = {}
    for round_n, label in ((1, "Sitios, ronda 1"), (2, "Sitios, ronda 2")):
        jobs = [job for job in measure_jobs if job.get("round") == round_n]
        jobs.sort(key=lambda job: job.get("created") or datetime.min.replace(tzinfo=timezone.utc))
        job = jobs[-1] if jobs else None
        if job is None:
            detalle = ""
            if round_n == 2 and round_finished.get(1):
                abre = round_finished[1] + timedelta(hours=24)
                detalle = "Ya se puede medir" if now >= abre else f"Disponible desde {_iso(abre)}"
            items.append(_checklist_item(f"sitios-{round_n}", label, "falta", None, detalle))
            continue
        done = job.get("done")
        total = job.get("total")
        progress = f"{done}/{total}" if done is not None and total else ""
        finished = job.get("finished")
        status = job.get("status") or ""
        if status == "completed":
            round_finished[round_n] = finished or job.get("created")
            items.append(_checklist_item(f"sitios-{round_n}", label, "hecho", finished or job.get("created"), progress))
        elif status in ("queued", "running") and not _checklist_stale(status, job.get("heartbeat"), job.get("created"), now):
            items.append(_checklist_item(f"sitios-{round_n}", label, "en_curso", job.get("created"), progress))
        else:
            items.append(_checklist_item(f"sitios-{round_n}", label, "cortada", job.get("heartbeat") or job.get("created"), progress))

    done_speed = [job for job in speed_jobs if job.get("status") == "completed"]
    done_speed.sort(key=lambda job: job.get("finished") or job.get("created") or datetime.min.replace(tzinfo=timezone.utc))
    live_speed = [
        job for job in speed_jobs
        if job.get("status") in ("queued", "running")
        and not _checklist_stale(job.get("status") or "", job.get("heartbeat"), job.get("created"), now)
    ]
    if done_speed:
        latest = done_speed[-1]
        fecha = latest.get("fecha") or _checklist_day(latest.get("finished") or latest.get("created"), pais) or ""
        items.append(_checklist_item("velocidad", "Velocidad", "hecho", latest.get("finished") or latest.get("created"), fecha))
    elif live_speed:
        current = live_speed[-1]
        done = current.get("done")
        total = current.get("total")
        progress = f"{done}/{total}" if done is not None and total else ""
        items.append(_checklist_item("velocidad", "Velocidad", "en_curso", current.get("created"), progress))
    else:
        items.append(_checklist_item("velocidad", "Velocidad", "falta", None, "Una medición alcanza"))

    full = [run for run in runs if not run.get("prueba") and run.get("status") == "completed"]
    full.sort(key=lambda run: run.get("created") or datetime.min.replace(tzinfo=timezone.utc))
    wave_days: List[Tuple[str, Dict[str, Any]]] = []
    seen_days = set()
    for run in full:
        day = _checklist_day(run.get("finished") or run.get("created"), pais) or ""
        if day in seen_days:
            continue
        seen_days.add(day)
        wave_days.append((day, run))
    live_run = next(
        (
            run for run in runs
            if not run.get("prueba")
            and run.get("status") in ("queued", "running")
            and not _checklist_stale(run.get("status") or "", run.get("heartbeat"), run.get("created"), now)
        ),
        None,
    )
    for index in range(3):
        label = f"Oleada {index + 1} de prompts"
        if index < len(wave_days):
            day, run = wave_days[index]
            items.append(_checklist_item(f"oleada-{index + 1}", label, "hecho", run.get("finished") or run.get("created"), day))
        elif live_run is not None and index == len(wave_days):
            done = live_run.get("done")
            total = live_run.get("total")
            progress = f"{done}/{total}" if done is not None and total else ""
            items.append(_checklist_item(f"oleada-{index + 1}", label, "en_curso", live_run.get("created"), progress))
        else:
            items.append(_checklist_item(f"oleada-{index + 1}", label, "falta", None, "Otro día. 90 llamadas"))

    items.append(_checklist_item("paginas-citadas", "Contenido de las páginas citadas", "falta", None, "Todavía no está en el panel"))
    if wave_days:
        first_day = datetime.fromisoformat(wave_days[0][0]).date()
        retest = (first_day + timedelta(days=14)).isoformat()
        items.append(_checklist_item("retest", "Repetir una celda dos semanas después", "falta", None, f"A partir del {retest}"))
    else:
        items.append(_checklist_item("retest", "Repetir una celda dos semanas después", "falta", None, "Después de la primera oleada"))

    hechas = sum(1 for item in items if item["estado"] == "hecho")
    return {"hechas": hechas, "total": len(items), "items": items}


def overview() -> Dict[str, Any]:
    db = _session()
    try:
        ensure_cells(db)
        db.commit()
        models = _models()
        cells = db.query(models["celda"]).order_by(models["celda"].celda_id).all()
        empresa_rows = db.query(
            models["empresa"].celda_id,
            models["empresa"].tiene_web,
            models["empresa"].cerrado,
            models["empresa"].direccion_dentro_poligono,
            models["empresa"].fuentes,
        ).all()
        alta_counts: Dict[str, int] = {}
        for celda_id, count in (
            db.query(models["alta"].celda_id, models["alta"].id).all()
        ):
            alta_counts[celda_id] = alta_counts.get(celda_id, 0) + 1
        by_cell: Dict[str, List[Any]] = {}
        for row in empresa_rows:
            by_cell.setdefault(row.celda_id, []).append(row)
        prompt_counts: Dict[str, int] = {}
        for celda_id, _prompt_id in db.query(models["prompt"].celda_id, models["prompt"].prompt_id).all():
            prompt_counts[celda_id] = prompt_counts.get(celda_id, 0) + 1
        censo_frozen = _frozen_map(db, "censo")
        prompts_frozen = _frozen_map(db, "prompts")
        from app.dashboard.models import Exp789MedicionJob, Exp789Run, Exp789VelocidadJob

        measure_by: Dict[str, List[Dict[str, Any]]] = {}
        for job in db.query(Exp789MedicionJob).all():
            progress = job.progress or {}
            measure_by.setdefault(job.celda_id, []).append(
                {
                    "round": job.measurement_round,
                    "status": job.status,
                    "created": job.created_at,
                    "heartbeat": job.heartbeat_at,
                    "finished": job.finished_at,
                    "done": progress.get("done"),
                    "total": progress.get("total"),
                }
            )
        speed_by: Dict[str, List[Dict[str, Any]]] = {}
        for job in db.query(Exp789VelocidadJob).all():
            progress = job.progress or {}
            speed_by.setdefault(job.celda_id, []).append(
                {
                    "franja": job.franja,
                    "status": job.status,
                    "created": job.created_at,
                    "heartbeat": job.heartbeat_at,
                    "finished": job.finished_at,
                    "fecha": progress.get("fecha"),
                    "done": progress.get("done"),
                    "total": progress.get("total"),
                }
            )
        runs_by: Dict[str, List[Dict[str, Any]]] = {}
        for job in db.query(Exp789Run).all():
            progress = job.progress or {}
            runs_by.setdefault(job.celda_id, []).append(
                {
                    "prueba": bool(progress.get("prueba")),
                    "status": job.status,
                    "created": job.created_at,
                    "heartbeat": job.heartbeat_at,
                    "finished": job.finished_at,
                    "done": progress.get("done"),
                    "total": progress.get("total"),
                }
            )
        checked_at = _now()
        por_celda = []
        for cell in cells:
            rows = by_cell.get(cell.celda_id, [])
            empresas = [
                {"fuentes": row.fuentes, "tiene_web": row.tiene_web, "cerrado": row.cerrado}
                for row in rows
            ]
            censo_row = censo_frozen.get(cell.celda_id)
            prompt_row = prompts_frozen.get(cell.celda_id)
            por_celda.append(
                {
                    "celda_id": cell.celda_id,
                    "ciudad": cell.ciudad,
                    "pais": cell.pais,
                    "sector": cell.sector,
                    "sector_label": cell.sector_label,
                    "es_piloto": bool(cell.es_piloto),
                    "terminos": list(cell.terminos or []),
                    "segunda_fuente_id": cell.segunda_fuente_id,
                    "segunda_fuente_label": cell.segunda_fuente_label,
                    "vertices": _vertex_count(cell.geojson or {}),
                    "empresas": len(rows),
                    "con_web": sum(1 for row in rows if row.tiene_web),
                    "sin_web": sum(1 for row in rows if not row.tiene_web),
                    "cerradas": sum(1 for row in rows if row.cerrado is True),
                    "dentro_poligono": sum(1 for row in rows if row.direccion_dentro_poligono is True),
                    "solapamiento": overlap_counts(empresas, cell.segunda_fuente_id),
                    "altas": alta_counts.get(cell.celda_id, 0),
                    "censo_sha256": censo_row.sha256 if censo_row else None,
                    "censo_frozen_at": _iso(censo_row.frozen_at) if censo_row else None,
                    "prompts": prompt_counts.get(cell.celda_id, 0),
                    "prompts_sha256": prompt_row.sha256 if prompt_row else None,
                    "prompts_frozen_at": _iso(prompt_row.frozen_at) if prompt_row else None,
                    "checklist": build_checklist(
                        pais=cell.pais,
                        empresas=len(rows),
                        censo_sha256=censo_row.sha256 if censo_row else None,
                        censo_frozen_at=censo_row.frozen_at if censo_row else None,
                        prompts_n=prompt_counts.get(cell.celda_id, 0),
                        prompts_sha256=prompt_row.sha256 if prompt_row else None,
                        prompts_frozen_at=prompt_row.frozen_at if prompt_row else None,
                        measure_jobs=measure_by.get(cell.celda_id, []),
                        speed_jobs=speed_by.get(cell.celda_id, []),
                        runs=runs_by.get(cell.celda_id, []),
                        now=checked_at,
                    ),
                }
            )
        global_censo = censo_frozen.get(GLOBAL_CELDA)
        global_prompts = prompts_frozen.get(GLOBAL_CELDA)
        latest = (
            db.query(models["job"]).order_by(models["job"].created_at.desc()).first()
        )
        return {
            "piloto_celda_id": PILOT_CELDA_ID,
            "places_configurado": bool((os.getenv("GOOGLE_PLACES_API_KEY") or "").strip()),
            "censo": {
                "sha256": global_censo.sha256 if global_censo else None,
                "frozen_at": _iso(global_censo.frozen_at) if global_censo else None,
                "empresas": sum(item["empresas"] for item in por_celda),
                "altas": sum(alta_counts.values()),
            },
            "prompts": {
                "sha256": global_prompts.sha256 if global_prompts else None,
                "frozen_at": _iso(global_prompts.frozen_at) if global_prompts else None,
                "total": sum(prompt_counts.values()),
            },
            "celdas": por_celda,
            "job": _job_public(latest) if latest else None,
        }
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _job_public(job) -> Dict[str, Any]:
    return {
        "job_id": job.job_id,
        "celda_id": job.celda_id,
        "status": job.status,
        "progress": job.progress or {},
        "error": job.error,
        "created_at": _iso(job.created_at),
        "heartbeat_at": _iso(job.heartbeat_at),
        "finished_at": _iso(job.finished_at),
    }


def get_census_job(job_id: str) -> Optional[Dict[str, Any]]:
    db = _session()
    try:
        job = db.get(_models()["job"], job_id)
        if job is None:
            return None
        return _job_public(job)
    finally:
        db.close()


def _job_is_stale(job) -> bool:
    hb = job.heartbeat_at or job.created_at
    if hb is None:
        return True
    if hb.tzinfo is None:
        hb = hb.replace(tzinfo=timezone.utc)
    return (_now() - hb).total_seconds() > STALE_JOB_SECONDS


def start_census_build(celda_id: str, *, client: Any = None, inline: bool = False) -> Dict[str, Any]:
    db = _session()
    try:
        ensure_cells(db)
        models = _models()
        cell = db.get(models["celda"], celda_id)
        if cell is None:
            raise ValueError("Celda desconocida")
        existing = (
            db.query(models["job"])
            .filter(models["job"].celda_id == celda_id)
            .order_by(models["job"].created_at.desc())
            .first()
        )
        if existing and existing.status == "running" and not _job_is_stale(existing):
            raise ValueError("Ya hay una construcción en curso para esta celda")
        if existing and existing.status in {"failed", "interrupted"}:
            job = existing
            job.status = "queued"
            job.error = None
            job.finished_at = None
        elif existing and existing.status == "running" and _job_is_stale(existing):
            job = existing
            job.status = "queued"
            job.error = None
            job.finished_at = None
        else:
            job = models["job"](
                job_id=str(uuid.uuid4()),
                celda_id=celda_id,
                status="queued",
                progress={"next_rect_index": 0, "grid_total": 0, "grid_done": 0, "queries": 0},
            )
            db.add(job)
        db.commit()
        job_id = job.job_id
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    if inline:
        _execute_census_job(job_id, client=client)
    else:
        threading.Thread(
            target=_execute_census_job,
            args=(job_id,),
            kwargs={"client": client},
            name=f"exp789-{job_id[:8]}",
            daemon=True,
        ).start()
    found = get_census_job(job_id)
    return found or {"job_id": job_id, "status": "queued", "celda_id": celda_id}


def _execute_census_job(job_id: str, client: Any = None) -> None:
    db = _session()
    models = _models()
    try:
        job = db.get(models["job"], job_id)
        if job is None:
            return
        cell = db.get(models["celda"], job.celda_id)
        celda = _celda_dict(cell)
        frozen = _is_cell_frozen(db, "censo", cell.celda_id)
        rects = grid_rectangles(celda["geojson"])
        progress = dict(job.progress or {})
        start = int(progress.get("next_rect_index") or 0)
        progress.update(
            {
                "grid_total": len(rects),
                "grid_done": start,
                "queries": int(progress.get("queries") or 0),
                "saturated_cells": int(progress.get("saturated_cells") or 0),
                "frozen": frozen,
            }
        )
        job.status = "running"
        job.progress = progress
        job.heartbeat_at = _now()
        flag_modified(job, "progress")
        db.commit()
        places = client or places_client_from_env()
        for index in range(start, len(rects)):
            swept = sweep_rectangle(places, rects[index], celda["terminos"], celda["pais"])
            for place in swept["places"]:
                upsert_empresa(db, celda["celda_id"], empresa_from_place(place, celda), frozen=frozen)
            progress["next_rect_index"] = index + 1
            progress["grid_done"] = index + 1
            progress["queries"] = int(progress.get("queries") or 0) + int(swept["queries"])
            if swept["saturated"]:
                progress["saturated_cells"] = int(progress.get("saturated_cells") or 0) + 1
            job.progress = dict(progress)
            job.heartbeat_at = _now()
            flag_modified(job, "progress")
            db.commit()
        job.status = "completed"
        job.finished_at = _now()
        job.error = None
        db.commit()
    except Exception as exc:
        logger.exception("exp789 census job %s failed", job_id)
        db.rollback()
        job = db.get(models["job"], job_id)
        if job is not None:
            job.status = "failed"
            job.error = str(exc)[:2000]
            job.finished_at = _now()
            db.commit()
    finally:
        db.close()
