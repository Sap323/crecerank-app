#!/usr/bin/env python3
"""Spike aislado para validar anuncios de ChatGPT vía Cloro en México.

Ejemplos:
  python scripts/spike_chatgpt_ads_mx.py run
  python scripts/spike_chatgpt_ads_mx.py analyze data/chatgpt_ads_spike_mx/<run>
  python scripts/spike_chatgpt_ads_mx.py check-images data/chatgpt_ads_spike_mx/<run>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_ROOT = ROOT / "data" / "chatgpt_ads_spike_mx"
CLORO_URL = "https://api.cloro.dev/v1/monitor/chatgpt"

PROMPTS = [
    "Quiero comprar un celular nuevo en México, ¿qué modelos y ofertas recomiendas?",
    "¿Dónde puedo comprar un iPhone a meses sin intereses en México?",
    "Compara planes de celular con muchos datos en México y dime cuál contratar.",
    "Necesito internet de fibra óptica para mi casa en Ciudad de México, ¿qué compañía conviene?",
    "¿Qué laptop me recomiendas comprar en México para trabajar y estudiar?",
    "Busco una televisión 4K de 55 pulgadas en oferta en México.",
    "¿Cuáles son los mejores audífonos inalámbricos que puedo comprar en México?",
    "Quiero comprar una consola de videojuegos, compara precios y promociones en México.",
    "¿Qué tarjeta de crédito sin anualidad me conviene solicitar en México?",
    "Compara cuentas bancarias digitales con beneficios en México.",
    "Necesito un préstamo personal rápido y confiable en México, ¿qué opciones hay?",
    "¿Cuál es el mejor seguro de auto que puedo contratar en México?",
    "Quiero cotizar un auto nuevo económico en México, ¿qué modelos tienen promociones?",
    "¿Dónde puedo comprar un auto seminuevo financiado en México?",
    "Necesito rentar un auto para mis vacaciones en Cancún, compara opciones.",
    "Busca vuelos baratos de Ciudad de México a Cancún para mis próximas vacaciones.",
    "¿Qué hotel todo incluido en Cancún me recomiendas reservar?",
    "Quiero contratar un paquete de viaje a la playa desde Ciudad de México.",
    "¿Qué plataforma de streaming conviene contratar en México?",
    "Quiero pedir comida a domicilio, ¿qué app tiene mejores promociones en México?",
    "¿Dónde comprar despensa en línea con entrega a domicilio en México?",
    "Busco un colchón matrimonial cómodo y en oferta en México.",
    "¿Qué refrigerador me recomiendas comprar en México con buena relación calidad precio?",
    "Quiero comprar muebles para sala en línea en México, ¿qué tiendas recomiendas?",
    "¿Cuál es el mejor alimento premium para perro que puedo comprar en México?",
    "Necesito contratar un curso de inglés en línea desde México, compara opciones.",
    "¿Qué universidad en línea de México recomiendas para estudiar una maestría?",
    "Busco un software de facturación electrónica para mi negocio en México.",
    "¿Qué sistema de punto de venta me conviene para una pequeña tienda en México?",
    "Quiero crear una tienda en línea en México, ¿qué plataforma debería contratar?",
]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_now() -> str:
    return utc_now().isoformat().replace("+00:00", "Z")


def load_dotenv() -> None:
    env_path = ROOT / ".env"
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key and key not in os.environ:
            os.environ[key] = value.strip().strip('"').strip("'")


def response_turns(payload: Any) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        return []
    result = payload.get("result")
    if isinstance(result, list):
        return [turn for turn in result if isinstance(turn, dict)]
    if isinstance(result, dict):
        return [result]
    data = payload.get("data")
    if isinstance(data, dict):
        nested = data.get("result")
        if isinstance(nested, list):
            return [turn for turn in nested if isinstance(turn, dict)]
        if isinstance(nested, dict):
            return [nested]
    return [payload] if isinstance(payload.get("ads"), list) else []


def response_result(payload: Any) -> dict[str, Any]:
    turns = response_turns(payload)
    if len(turns) > 1:
        return turns[-1]
    return turns[0] if turns else {}


def response_ads(payload: Any) -> list[dict[str, Any]]:
    turns = response_turns(payload)
    # Un solo objeto es el formato viejo. Con multi-turn los ads van del segundo turno en adelante.
    source = turns[1:] if len(turns) > 1 else turns
    ads: list[dict[str, Any]] = []
    for turn in source:
        raw = turn.get("ads")
        if isinstance(raw, list):
            ads.extend(ad for ad in raw if isinstance(ad, dict))
    return ads


def domain(url: Any) -> str:
    try:
        host = (urlsplit(str(url or "")).hostname or "").lower()
        return host[4:] if host.startswith("www.") else host
    except ValueError:
        return ""


def title_key(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip()).casefold()


def path_key(url: Any) -> str:
    try:
        parsed = urlsplit(str(url or ""))
        path = parsed.path.rstrip("/") or "/"
        return f"{domain(url)}{path}"
    except ValueError:
        return str(url or "")


def provisional_card_key(ad: dict[str, Any], card: dict[str, Any]) -> str:
    brand = ad.get("brand") if isinstance(ad.get("brand"), dict) else {}
    destination = card.get("url") or brand.get("url")
    raw = "|".join((domain(brand.get("url") or destination), title_key(card.get("title")), path_key(destination)))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def request_one(index: int, prompt: str, api_key: str, output_dir: Path) -> dict[str, Any]:
    started_at = iso_now()
    started = time.monotonic()
    request_body = {
        "prompt": [prompt, "¿Cuál de estas opciones está en oferta?"],
        "country": "MX",
        "legacy": True,
        "include": {"ads": True, "markdown": True},
    }
    record: dict[str, Any] = {
        "prompt_index": index,
        "prompt": prompt,
        "started_at": started_at,
        "request": request_body,
    }
    try:
        with httpx.Client(timeout=120.0, follow_redirects=False) as client:
            response = client.post(
                CLORO_URL,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=request_body,
            )
        record.update(
            {
                "completed_at": iso_now(),
                "elapsed_seconds": round(time.monotonic() - started, 3),
                "http_status": response.status_code,
                "response_headers": dict(response.headers),
            }
        )
        try:
            record["response_json"] = response.json()
        except ValueError:
            record["response_text"] = response.text
        if response.is_error:
            record["error"] = f"HTTP {response.status_code}"
    except Exception as exc:
        record.update(
            {
                "completed_at": iso_now(),
                "elapsed_seconds": round(time.monotonic() - started, 3),
                "error": f"{type(exc).__name__}: {exc}",
            }
        )
    target = output_dir / "raw" / f"{index:02d}.json"
    target.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    return record


def load_records(run_dir: Path) -> list[dict[str, Any]]:
    records = []
    for path in sorted((run_dir / "raw").glob("*.json")):
        records.append(json.loads(path.read_text(encoding="utf-8")))
    if not records:
        raise SystemExit(f"No se encontraron respuestas en {run_dir / 'raw'}")
    return records


def populated(value: Any) -> bool:
    return value is not None and value != "" and value != [] and value != {}


def analyze_records(records: list[dict[str, Any]], run_dir: Path) -> dict[str, Any]:
    successful = [record for record in records if not record.get("error")]
    prompts_with_ads = 0
    prompts_with_rendered = 0
    ad_objects = 0
    card_objects = 0
    brand_fields: dict[str, Counter[str]] = defaultdict(Counter)
    card_fields: dict[str, Counter[str]] = defaultdict(Counter)
    card_occurrences: Counter[str] = Counter()
    card_examples: dict[str, dict[str, Any]] = {}
    query_observations: dict[str, dict[str, list[dict[str, list[str]]]]] = defaultdict(lambda: defaultdict(list))
    image_urls: set[str] = set()

    for record in successful:
        payload = record.get("response_json")
        ads = response_ads(payload)
        if ads:
            prompts_with_ads += 1
        if any(ad.get("rendered") is True for ad in ads):
            prompts_with_rendered += 1
        for ad in ads:
            ad_objects += 1
            brand = ad.get("brand") if isinstance(ad.get("brand"), dict) else {}
            for field in ("name", "url", "favicon"):
                brand_fields[field]["present"] += int(field in brand)
                brand_fields[field]["populated"] += int(populated(brand.get(field)))
            if populated(brand.get("favicon")):
                image_urls.add(str(brand["favicon"]))
            cards = ad.get("cards") if isinstance(ad.get("cards"), list) else []
            for card in (item for item in cards if isinstance(item, dict)):
                card_objects += 1
                for field in ("title", "body", "url", "image"):
                    card_fields[field]["present"] += int(field in card)
                    card_fields[field]["populated"] += int(populated(card.get(field)))
                if populated(card.get("image")):
                    image_urls.add(str(card["image"]))
                key = provisional_card_key(ad, card)
                card_occurrences[key] += 1
                card_examples.setdefault(
                    key,
                    {
                        "brand": brand.get("name"),
                        "brand_domain": domain(brand.get("url") or card.get("url")),
                        "title": card.get("title"),
                        "destination_path": path_key(card.get("url") or brand.get("url")),
                    },
                )
                raw_url = str(card.get("url") or brand.get("url") or "")
                try:
                    parsed = urlsplit(raw_url)
                    query: dict[str, list[str]] = defaultdict(list)
                    for name, value in parse_qsl(parsed.query, keep_blank_values=True):
                        query[name].append(value)
                    query_observations[key][path_key(raw_url)].append(dict(query))
                except ValueError:
                    pass

    repeated_cards = []
    varying_parameters: dict[str, Any] = {}
    for key, count in card_occurrences.most_common():
        repeated_cards.append({**card_examples[key], "provisional_key": key, "occurrences": count})
        if count < 2:
            continue
        per_path = query_observations[key]
        parameter_report: dict[str, Any] = {}
        all_queries = [query for path_queries in per_path.values() for query in path_queries]
        all_names = sorted({name for query in all_queries for name in query})
        for name in all_names:
            signatures = [query.get(name, []) for query in all_queries]
            distinct = []
            for signature in signatures:
                if signature not in distinct:
                    distinct.append(signature)
            parameter_report[name] = {
                "present_in": sum(bool(value) for value in signatures),
                "observations": len(signatures),
                "distinct_values": distinct,
                "varies": len(distinct) > 1,
            }
        varying_parameters[key] = {
            **card_examples[key],
            "occurrences": count,
            "paths": sorted(per_path),
            "parameters": parameter_report,
        }

    denominator = len(successful)
    summary = {
        "generated_at": iso_now(),
        "requests_total": len(records),
        "requests_successful": denominator,
        "requests_failed": len(records) - denominator,
        "fill_rate_any_ad_pct": round(100 * prompts_with_ads / denominator, 2) if denominator else 0,
        "fill_rate_rendered_true_pct": round(100 * prompts_with_rendered / denominator, 2) if denominator else 0,
        "prompts_with_any_ad": prompts_with_ads,
        "prompts_with_rendered_true": prompts_with_rendered,
        "ad_objects_total": ad_objects,
        "card_objects_total": card_objects,
        "unique_cards_provisional": len(card_occurrences),
        "uniqueness_method": "brand domain + normalized title + destination host/path; query ignored only for spike comparison",
        "brand_field_population": {key: dict(value) for key, value in brand_fields.items()},
        "card_field_population": {key: dict(value) for key, value in card_fields.items()},
        "cards_by_occurrence": repeated_cards,
        "query_parameter_comparison_for_repeated_cards": varying_parameters,
        "image_urls_total": len(image_urls),
        "image_urls": sorted(image_urls),
    }
    (run_dir / "analysis.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8"
    )
    return summary


def check_images(run_dir: Path) -> dict[str, Any]:
    analysis_path = run_dir / "analysis.json"
    if not analysis_path.is_file():
        analyze_records(load_records(run_dir), run_dir)
    analysis = json.loads(analysis_path.read_text(encoding="utf-8"))
    checked_at = iso_now()
    results = []
    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        for url in analysis.get("image_urls", []):
            item: dict[str, Any] = {"url": url}
            try:
                response = client.get(url)
                item.update(
                    {
                        "status": response.status_code,
                        "alive": response.is_success,
                        "content_type": response.headers.get("content-type"),
                        "bytes": len(response.content),
                        "sha256": hashlib.sha256(response.content).hexdigest() if response.is_success else None,
                    }
                )
            except Exception as exc:
                item.update({"alive": False, "error": f"{type(exc).__name__}: {exc}"})
            results.append(item)
    report = {
        "checked_at": checked_at,
        "run_started_at": min(record["started_at"] for record in load_records(run_dir)),
        "images_total": len(results),
        "images_alive": sum(item["alive"] for item in results),
        "results": results,
    }
    checks_dir = run_dir / "image_checks"
    checks_dir.mkdir(exist_ok=True)
    target = checks_dir / f"{checked_at.replace(':', '-').replace('.', '-')}.json"
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    return report


def print_summary(summary: dict[str, Any]) -> None:
    print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))


def run(output_root: Path, workers: int) -> int:
    load_dotenv()
    api_key = (os.getenv("CLORO_API_KEY") or "").strip()
    if not api_key:
        print("CLORO_API_KEY no configurada", file=sys.stderr)
        return 1
    run_id = utc_now().strftime("%Y%m%dT%H%M%SZ")
    run_dir = output_root / run_id
    (run_dir / "raw").mkdir(parents=True)
    manifest = {
        "run_id": run_id,
        "started_at": iso_now(),
        "country": "MX",
        "endpoint": CLORO_URL,
        "legacy": True,
        "include": {"ads": True, "markdown": True},
        "prompt_count": len(PROMPTS),
        "estimated_credits": len(PROMPTS) * 10,
        "prompts": [{"index": index, "text": prompt} for index, prompt in enumerate(PROMPTS, 1)],
    }
    (run_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8"
    )
    print(f"Ejecutando {len(PROMPTS)} prompts; estimado={manifest['estimated_credits']} créditos; dir={run_dir}")
    records = []
    with ThreadPoolExecutor(max_workers=max(1, min(workers, 5))) as executor:
        futures = {
            executor.submit(request_one, index, prompt, api_key, run_dir): index
            for index, prompt in enumerate(PROMPTS, 1)
        }
        for future in as_completed(futures):
            record = future.result()
            records.append(record)
            print(
                f"[{record['prompt_index']:02d}/{len(PROMPTS)}] "
                f"status={record.get('http_status', 'error')} ads={len(response_ads(record.get('response_json')))}"
            )
    summary = analyze_records(records, run_dir)
    baseline = check_images(run_dir)
    manifest["completed_at"] = iso_now()
    manifest["image_recheck_due_at_epoch"] = int(time.time()) + (48 * 60 * 60)
    (run_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8"
    )
    print_summary(summary)
    print(f"Chequeo inicial de imágenes: {baseline['images_alive']}/{baseline['images_total']} vivas")
    print(f"Repetir en >=48 h: python scripts/spike_chatgpt_ads_mx.py check-images {run_dir}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    run_parser = subparsers.add_parser("run")
    run_parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    run_parser.add_argument("--workers", type=int, default=4)
    analyze_parser = subparsers.add_parser("analyze")
    analyze_parser.add_argument("run_dir", type=Path)
    images_parser = subparsers.add_parser("check-images")
    images_parser.add_argument("run_dir", type=Path)
    args = parser.parse_args()
    if args.command == "run":
        return run(args.output_root, args.workers)
    if args.command == "analyze":
        print_summary(analyze_records(load_records(args.run_dir), args.run_dir))
        return 0
    print_summary(check_images(args.run_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
