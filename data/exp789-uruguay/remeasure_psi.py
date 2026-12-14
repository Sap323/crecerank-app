"""PageSpeed + CrUX for Uruguay sites we can open. Writes a local CSV."""
from __future__ import annotations

import csv
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(Path(__file__).resolve().parents[2] / ".env")
KEY = (os.getenv("GOOGLE_PSI_API_KEY") or os.getenv("GOOGLE_PLACES_API_KEY") or "").strip()
OUT = ROOT / "psi_remeasure.csv"

COLUMNS = (
    "company_id",
    "celda",
    "nombre",
    "host",
    "cohorte",
    "menciones",
    "psi_score",
    "psi_lcp_ms",
    "psi_tbt_ms",
    "psi_cls",
    "psi_motivo",
    "crux_disponible",
    "crux_lcp_p75",
    "crux_inp_p75",
    "crux_cls_p75",
    "crux_motivo",
)


def fetch_json(url: str, data: bytes | None = None, timeout: int = 70) -> tuple[int | None, dict | None, str]:
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8", errors="replace"))
            return getattr(response, "status", 200), payload, ""
    except urllib.error.HTTPError as exc:
        return exc.code, None, f"HTTP Error {exc.code}: {exc.reason}"
    except Exception as exc:
        return None, None, str(exc)[:300]


def parse_psi(payload: dict | None, motivo: str) -> dict:
    if not isinstance(payload, dict):
        return {"psi_score": None, "psi_lcp_ms": None, "psi_tbt_ms": None, "psi_cls": None, "psi_motivo": motivo or "sin_respuesta"}
    lighthouse = payload.get("lighthouseResult") if isinstance(payload.get("lighthouseResult"), dict) else {}
    categories = lighthouse.get("categories") if isinstance(lighthouse.get("categories"), dict) else {}
    performance = categories.get("performance") if isinstance(categories.get("performance"), dict) else {}
    audits = lighthouse.get("audits") if isinstance(lighthouse.get("audits"), dict) else {}

    def audit_value(name: str):
        audit = audits.get(name)
        if not isinstance(audit, dict) or "numericValue" not in audit:
            return None
        value = audit.get("numericValue")
        return value if isinstance(value, (int, float)) else None

    score = performance.get("score")
    if not isinstance(score, (int, float)):
        score = None
    if score is None and motivo:
        reason = motivo
    elif score is None:
        reason = "sin_auditorias"
    else:
        reason = ""
    return {
        "psi_score": score,
        "psi_lcp_ms": audit_value("largest-contentful-paint"),
        "psi_tbt_ms": audit_value("total-blocking-time"),
        "psi_cls": audit_value("cumulative-layout-shift"),
        "psi_motivo": reason,
    }


def parse_crux(payload: dict | None, status: int | None, motivo: str) -> dict:
    if status == 404:
        return {"crux_disponible": False, "crux_lcp_p75": None, "crux_inp_p75": None, "crux_cls_p75": None, "crux_motivo": "sin_cobertura"}
    if not isinstance(payload, dict):
        return {"crux_disponible": False, "crux_lcp_p75": None, "crux_inp_p75": None, "crux_cls_p75": None, "crux_motivo": motivo or "sin_respuesta"}
    record = payload.get("record") if isinstance(payload.get("record"), dict) else None
    metrics = record.get("metrics") if isinstance(record, dict) and isinstance(record.get("metrics"), dict) else None
    if not metrics:
        return {"crux_disponible": False, "crux_lcp_p75": None, "crux_inp_p75": None, "crux_cls_p75": None, "crux_motivo": "sin_metricas"}

    def p75(name: str):
        metric = metrics.get(name)
        if not isinstance(metric, dict):
            return None
        percentiles = metric.get("percentiles")
        if not isinstance(percentiles, dict) or "p75" not in percentiles:
            return None
        value = percentiles.get("p75")
        return value if isinstance(value, (int, float)) else None

    return {
        "crux_disponible": True,
        "crux_lcp_p75": p75("largest_contentful_paint"),
        "crux_inp_p75": p75("interaction_to_next_paint"),
        "crux_cls_p75": p75("cumulative_layout_shift"),
        "crux_motivo": "",
    }


def measure(origin: str) -> dict:
    query = urllib.parse.urlencode({"url": origin + "/", "strategy": "mobile", "category": "performance", "key": KEY})
    status, payload, err = fetch_json(f"https://www.googleapis.com/pagespeedonline/v5/runPagespeed?{query}")
    psi = parse_psi(payload, err)
    body = json.dumps({"origin": origin, "formFactor": "PHONE"}).encode()
    cstatus, cpayload, cerr = fetch_json(f"https://chromeuxreport.googleapis.com/v1/records:queryRecord?key={KEY}", data=body, timeout=30)
    crux = parse_crux(cpayload, cstatus, cerr)
    return {**psi, **crux}


def main() -> None:
    if not KEY:
        raise SystemExit("Falta GOOGLE_PSI_API_KEY o GOOGLE_PLACES_API_KEY")
    companies = json.loads(Path("/tmp/exp789-companies.json").read_text())
    sitios = list(csv.DictReader((ROOT / "sitios.csv").open(newline="", encoding="utf-8")))
    origen = {}
    for row in sitios:
        if row["measurement_round"] == "1" and row.get("origen"):
            origen[(row["celda_id"], row["company_id"])] = row["origen"].rstrip("/")
    targets = []
    for company in companies:
        if company["cohorte"] != "A" and not (company["menciones"] and company["tiene_web"]):
            continue
        if not company["tiene_web"]:
            continue
        origin = origen.get((company["celda"], company["id"]))
        if not origin:
            continue
        targets.append({**company, "origin": origin})
    print(f"targets {len(targets)}", flush=True)
    done_ids = set()
    if OUT.exists():
        for row in csv.DictReader(OUT.open(newline="", encoding="utf-8")):
            done_ids.add(row["company_id"])
        print(f"resume skip {len(done_ids)}", flush=True)
    pending = [item for item in targets if item["id"] not in done_ids]
    write_header = not OUT.exists()
    started = time.time()
    with OUT.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(COLUMNS))
        if write_header:
            writer.writeheader()
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures = {pool.submit(measure, item["origin"]): item for item in pending}
            done = 0
            for future in as_completed(futures):
                item = futures[future]
                try:
                    result = future.result()
                except Exception as exc:
                    result = {
                        "psi_score": None,
                        "psi_lcp_ms": None,
                        "psi_tbt_ms": None,
                        "psi_cls": None,
                        "psi_motivo": str(exc)[:300],
                        "crux_disponible": False,
                        "crux_lcp_p75": None,
                        "crux_inp_p75": None,
                        "crux_cls_p75": None,
                        "crux_motivo": str(exc)[:300],
                    }
                writer.writerow(
                    {
                        "company_id": item["id"],
                        "celda": item["celda"],
                        "nombre": item["nombre"],
                        "host": item["host"],
                        "cohorte": item["cohorte"],
                        "menciones": item["menciones"],
                        **result,
                    }
                )
                handle.flush()
                done += 1
                if done % 20 == 0:
                    print(f"psi {done}/{len(pending)} elapsed {int(time.time() - started)}s", flush=True)
    print(f"wrote {OUT} total {len(done_ids) + len(pending)}", flush=True)


if __name__ == "__main__":
    main()
