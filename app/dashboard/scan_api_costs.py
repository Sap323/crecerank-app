"""
Costos estimados por análisis (scan): Cloro, OpenAI, DataForSEO, Resend, Ahrefs.
Se acumula durante el worker con contextvars y se persiste en scan.summary['api_costs'].
Tarifas por defecto alineadas a costos marginales declarados por el operador; sobreescribibles vía env.
"""
from __future__ import annotations

import contextvars
import copy
import logging
import os
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.dashboard.models import Scan

logger = logging.getLogger(__name__)


def _cloro_credits_from_response_headers(headers: Any) -> Optional[float]:
    """Intenta leer créditos cobrados desde headers HTTP (Cloro / CDN)."""
    if headers is None:
        return None
    try:
        items = headers.multi_items() if hasattr(headers, "multi_items") else list(headers.items())
    except Exception:
        return None
    preferred_sub = (
        "credits-charged",
        "credits_charged",
        "credits-used",
        "credits_used",
        "x-credits",
        "credits",
    )
    for sub in preferred_sub:
        for k, v in items:
            if not k or v is None:
                continue
            lk = str(k).lower().replace("_", "-")
            if sub in lk and "limit" not in lk and "remaining" not in lk:
                try:
                    return float(str(v).split(",")[0].strip())
                except ValueError:
                    continue
    return None


def _dataforseo_tasks_cost_sum(data: Optional[dict]) -> Optional[float]:
    """Suma tasks[].cost. El cost de la raíz es el mismo total, así que no se suma otra vez."""
    if not isinstance(data, dict):
        return None
    total = 0.0
    found = False
    for t in data.get("tasks") or []:
        if not isinstance(t, dict):
            continue
        c = t.get("cost")
        if c is None:
            continue
        try:
            total += float(c)
            found = True
        except (TypeError, ValueError):
            continue
    if found:
        return total
    top = data.get("cost")
    if top is None:
        return None
    try:
        return float(top)
    except (TypeError, ValueError):
        return None

_ACC: contextvars.ContextVar[Optional["ScanCostAccumulator"]] = contextvars.ContextVar(
    "scan_cost_accumulator", default=None
)


def _fenv(name: str, default: float) -> float:
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _ahrefs_plan_and_unit_usd() -> tuple[float, float, float, float]:
    """
    Plan Ahrefs API: (plan_usd, plan_credits, credits_per_http_call, usd_per_http_call).
    Default: 249 USD / 500_000 créditos; cada llamada contada (p. ej. DR) = 50 créditos.
    Si API_COST_AHREFS_USD_PER_REQUEST está definido, se usa como USD por llamada (override).
    """
    plan_usd = _fenv("API_COST_AHREFS_PLAN_USD", 249.0)
    plan_credits = _fenv("API_COST_AHREFS_PLAN_CREDITS", 500_000.0)
    cred_per_req = _fenv("API_COST_AHREFS_CREDITS_PER_REQUEST", 50.0)
    raw = (os.getenv("API_COST_AHREFS_USD_PER_REQUEST") or "").strip()
    if raw:
        try:
            return plan_usd, plan_credits, cred_per_req, float(raw)
        except ValueError:
            pass
    if plan_credits <= 0:
        return plan_usd, plan_credits, cred_per_req, 0.0
    return plan_usd, plan_credits, cred_per_req, (plan_usd / plan_credits) * cred_per_req


def pricing_config() -> Dict[str, float]:
    """Valores usados al serializar (referencia en el JSON del scan)."""
    ah_plan_usd, ah_plan_cr, ah_cr_req, ah_usd_req = _ahrefs_plan_and_unit_usd()
    return {
        "cloro_usd_per_1000_credits": _fenv("API_COST_CLORO_USD_PER_1000_CREDITS", 0.40),
        "cloro_credits_avg_per_request": _fenv("API_COST_CLORO_CREDITS_AVG_PER_REQUEST", 5.0),
        "openai_input_usd_per_million": _fenv("API_COST_OPENAI_INPUT_USD_PER_MILLION", 0.10),
        "openai_output_usd_per_million": _fenv("API_COST_OPENAI_OUTPUT_USD_PER_MILLION", 0.50),
        "dataforseo_serp_usd_per_request": _fenv("API_COST_DATAFORSEO_SERP_USD", 0.01),
        "dataforseo_onpage_usd_per_request": _fenv("API_COST_DATAFORSEO_ONPAGE_USD", 0.000125),
        "dataforseo_other_usd_per_request": _fenv("API_COST_DATAFORSEO_OTHER_USD", 0.01),
        "resend_usd_per_email": _fenv(
            "API_COST_RESEND_USD_PER_EMAIL",
            20.0 / 50_000.0,
        ),
        "ahrefs_plan_usd": ah_plan_usd,
        "ahrefs_plan_credits": ah_plan_cr,
        "ahrefs_credits_per_request": ah_cr_req,
        "ahrefs_usd_per_request": ah_usd_req,
    }


@dataclass
class ScanCostAccumulator:
    scan_id: str
    cloro_successful_requests: int = 0
    cloro_credits_from_api: float = 0.0
    cloro_credits_api_hits: int = 0
    openai_calls: int = 0
    openai_input_tokens: int = 0
    openai_output_tokens: int = 0
    dfs_serp: int = 0
    dfs_onpage: int = 0
    dfs_other: int = 0
    resend_emails: int = 0
    ahrefs_requests: int = 0
    dfs_api_cost_sum: float = 0.0

    def record_cloro_monitor_json(self, data: Dict[str, Any], headers: Any = None) -> None:
        if not isinstance(data, dict):
            return
        if data.get("success") is False:
            return
        if "result" not in data:
            return
        self.cloro_successful_requests += 1
        charged = None
        cred = data.get("credits")
        if isinstance(cred, (int, float)) and not isinstance(cred, bool):
            try:
                charged = float(cred)
            except (TypeError, ValueError):
                charged = None
        if charged is None and isinstance(cred, dict):
            for key in ("creditsCharged", "credits_charged", "charged", "amount", "used", "total"):
                v = cred.get(key)
                if v is not None:
                    try:
                        charged = float(v)
                        break
                    except (TypeError, ValueError):
                        pass
        if charged is None:
            charged = _cloro_credits_from_response_headers(headers)
        if charged is not None and charged >= 0:
            self.cloro_credits_from_api += charged
            self.cloro_credits_api_hits += 1

    def record_openai_chat_response(self, response: Any) -> None:
        usage = getattr(response, "usage", None)
        if usage is None:
            return
        try:
            inp = int(getattr(usage, "prompt_tokens", None) or getattr(usage, "input_tokens", None) or 0)
            out = int(
                getattr(usage, "completion_tokens", None) or getattr(usage, "output_tokens", None) or 0
            )
        except (TypeError, ValueError):
            return
        if inp == 0 and out == 0:
            return
        self.openai_calls += 1
        self.openai_input_tokens += max(0, inp)
        self.openai_output_tokens += max(0, out)

    def record_dataforseo_path(self, path: str, response_json: Optional[dict] = None) -> None:
        p = (path or "").strip().lower().replace("\\", "/")
        if "serp/" in p or p.startswith("serp/"):
            self.dfs_serp += 1
        elif "on_page/" in p or p.startswith("on_page/"):
            self.dfs_onpage += 1
        else:
            self.dfs_other += 1
        api_cost = _dataforseo_tasks_cost_sum(response_json)
        if api_cost is not None and api_cost >= 0:
            self.dfs_api_cost_sum += float(api_cost)

    def record_resend_sent(self, n: int = 1) -> None:
        if n > 0:
            self.resend_emails += n

    def record_ahrefs_request(self) -> None:
        self.ahrefs_requests += 1

    def to_blob(self) -> Dict[str, Any]:
        pc = pricing_config()
        c_per_1k = pc["cloro_usd_per_1000_credits"]
        c_avg = pc["cloro_credits_avg_per_request"]
        n = self.cloro_successful_requests
        credits_estimated = float(n) * c_avg
        credits_for_usd = credits_estimated
        if self.cloro_credits_api_hits > 0 and self.cloro_successful_requests > 0:
            avg_api = self.cloro_credits_from_api / max(1, self.cloro_credits_api_hits)
            credits_for_usd = (
                self.cloro_credits_from_api
                + avg_api * (self.cloro_successful_requests - self.cloro_credits_api_hits)
            )
        cloro_usd = (credits_for_usd / 1000.0) * c_per_1k if n else 0.0

        o_in_m = self.openai_input_tokens / 1_000_000.0
        o_out_m = self.openai_output_tokens / 1_000_000.0
        openai_usd = o_in_m * pc["openai_input_usd_per_million"] + o_out_m * pc["openai_output_usd_per_million"]

        dfs_usd_tariff = (
            self.dfs_serp * pc["dataforseo_serp_usd_per_request"]
            + self.dfs_onpage * pc["dataforseo_onpage_usd_per_request"]
            + self.dfs_other * pc["dataforseo_other_usd_per_request"]
        )
        if self.dfs_api_cost_sum > 0:
            dfs_usd = float(self.dfs_api_cost_sum)
            dfs_usd_source = "dataforseo_api_tasks_cost"
        else:
            dfs_usd = dfs_usd_tariff
            dfs_usd_source = "env_tariffs"
        resend_usd = self.resend_emails * pc["resend_usd_per_email"]
        ahrefs_credits = float(self.ahrefs_requests) * float(pc.get("ahrefs_credits_per_request") or 0)
        ahrefs_usd = self.ahrefs_requests * float(pc.get("ahrefs_usd_per_request") or 0)

        total = cloro_usd + openai_usd + dfs_usd + resend_usd + ahrefs_usd

        return {
            "currency": "USD",
            "note": "Estimación operativa. Cloro: créditos del JSON/headers si existen, si no promedio env. DataForSEO: suma tasks[].cost del API si viene, si no tarifas env.",
            "pricing": {k: round(float(v), 8) if isinstance(v, float) else v for k, v in pc.items()},
            "cloro": {
                "successful_requests": n,
                "credits_reported_sum": round(self.cloro_credits_from_api, 4) if self.cloro_credits_api_hits else None,
                "credits_reported_calls": self.cloro_credits_api_hits,
                "credits_for_usd_estimate": round(credits_for_usd, 4) if n else 0.0,
                "usd": round(cloro_usd, 6),
            },
            "openai": {
                "gpt4o_mini_chat_calls": self.openai_calls,
                "input_tokens": self.openai_input_tokens,
                "output_tokens": self.openai_output_tokens,
                "usd": round(openai_usd, 6),
                "verify_hint": "Compará estos tokens con el uso de gpt-6-luna en https://platform.openai.com/usage (misma ventana de tiempo que el scan).",
            },
            "dataforseo": {
                "serp_requests": self.dfs_serp,
                "onpage_requests": self.dfs_onpage,
                "other_requests": self.dfs_other,
                "api_cost_sum": round(self.dfs_api_cost_sum, 6) if self.dfs_api_cost_sum > 0 else None,
                "usd_tariff_fallback": round(dfs_usd_tariff, 6),
                "usd_source": dfs_usd_source,
                "usd": round(dfs_usd, 6),
            },
            "resend": {
                "emails_sent": self.resend_emails,
                "usd": round(resend_usd, 6),
            },
            "ahrefs": {
                "http_requests": self.ahrefs_requests,
                "credits_consumed_estimate": int(round(ahrefs_credits)) if self.ahrefs_requests else 0,
                "usd": round(ahrefs_usd, 6),
            },
            "total_usd_estimate": round(total, 6),
        }


def current_accumulator() -> Optional[ScanCostAccumulator]:
    return _ACC.get()


def record_cloro_monitor_response(data: Dict[str, Any], response_headers: Any = None) -> None:
    acc = current_accumulator()
    if acc:
        acc.record_cloro_monitor_json(data, headers=response_headers)


def record_openai_chat_response(response: Any) -> None:
    acc = current_accumulator()
    if acc:
        acc.record_openai_chat_response(response)


def record_dataforseo_request(path: str, response_json: Optional[dict] = None) -> None:
    acc = current_accumulator()
    if acc:
        acc.record_dataforseo_path(path, response_json=response_json)


def record_resend_email_sent(n: int = 1) -> None:
    acc = current_accumulator()
    if acc:
        acc.record_resend_sent(n)


def record_ahrefs_http_request() -> None:
    acc = current_accumulator()
    if acc:
        acc.record_ahrefs_request()


@contextmanager
def scan_cost_tracking(scan_id: str):
    acc = ScanCostAccumulator(scan_id=(scan_id or "").strip())
    token = _ACC.set(acc)
    try:
        yield acc
    finally:
        _ACC.reset(token)


@contextmanager
def accumulator_thread_scope(acc: Optional[ScanCostAccumulator]):
    """
    Enlaza el acumulador en este hilo OS (p. ej. worker de ThreadPoolExecutor).
    Evita Context.run(copy_context()) en workers: el mismo Context no puede reentrarse
    en un hilo (RuntimeError: already entered) si algo anida ejecución en ese contexto.
    """
    if acc is None:
        yield
        return
    token = _ACC.set(acc)
    try:
        yield
    finally:
        _ACC.reset(token)


def _merge_numeric_blobs(prev: Dict[str, Any], new: Dict[str, Any]) -> Dict[str, Any]:
    """Suma contadores y USD por proveedor; pricing del bloque más reciente."""
    out = copy.deepcopy(prev)
    out["note"] = new.get("note") or out.get("note")
    out["currency"] = new.get("currency") or out.get("currency")
    out["pricing"] = new.get("pricing") or out.get("pricing")

    def add_section(key: str, fields: List[str], usd_key: str = "usd"):
        pa = out.get(key) if isinstance(out.get(key), dict) else {}
        na = new.get(key) if isinstance(new.get(key), dict) else {}
        merged = dict(pa)
        for f in fields:
            try:
                merged[f] = int(pa.get(f) or 0) + int(na.get(f) or 0)
            except (TypeError, ValueError):
                merged[f] = int(na.get(f) or 0) or int(pa.get(f) or 0)
        try:
            merged[usd_key] = round(float(pa.get(usd_key) or 0) + float(na.get(usd_key) or 0), 6)
        except (TypeError, ValueError):
            merged[usd_key] = na.get(usd_key)
        # créditos Cloro: sumar requests y créditos reportados
        if key == "cloro":
            cr_prev = pa.get("credits_reported_sum")
            cr_new = na.get("credits_reported_sum")
            if cr_prev is not None or cr_new is not None:
                try:
                    merged["credits_reported_sum"] = round(
                        float(cr_prev or 0) + float(cr_new or 0), 4
                    )
                except (TypeError, ValueError):
                    merged["credits_reported_sum"] = cr_new
            merged["credits_reported_calls"] = int(pa.get("credits_reported_calls") or 0) + int(
                na.get("credits_reported_calls") or 0
            )
            merged.pop("credits_for_usd_estimate", None)
        out[key] = merged

    add_section("cloro", ["successful_requests"])
    add_section("openai", ["gpt4o_mini_chat_calls", "input_tokens", "output_tokens"])
    add_section("dataforseo", ["serp_requests", "onpage_requests", "other_requests"])
    prev_dfs = prev.get("dataforseo") if isinstance(prev.get("dataforseo"), dict) else {}
    new_dfs = new.get("dataforseo") if isinstance(new.get("dataforseo"), dict) else {}
    try:
        api_merged = float(prev_dfs.get("api_cost_sum") or 0) + float(new_dfs.get("api_cost_sum") or 0)
    except (TypeError, ValueError):
        api_merged = 0.0
    if isinstance(out.get("dataforseo"), dict):
        out["dataforseo"]["api_cost_sum"] = round(api_merged, 6) if api_merged > 0 else None
    add_section("resend", ["emails_sent"])
    add_section("ahrefs", ["http_requests"])

    try:
        out["total_usd_estimate"] = round(
            float(out.get("cloro", {}).get("usd") or 0)
            + float(out.get("openai", {}).get("usd") or 0)
            + float(out.get("dataforseo", {}).get("usd") or 0)
            + float(out.get("resend", {}).get("usd") or 0)
            + float(out.get("ahrefs", {}).get("usd") or 0),
            6,
        )
    except (TypeError, ValueError):
        out["total_usd_estimate"] = new.get("total_usd_estimate")

    # Recalcular créditos Cloro usados para USD en merge: rearmar accumulator-lite
    if isinstance(out.get("cloro"), dict):
        c = out["cloro"]
        pc = out.get("pricing") or pricing_config()
        n = int(c.get("successful_requests") or 0)
        c_per_1k = float(pc.get("cloro_usd_per_1000_credits", 0.4))
        c_avg = float(pc.get("cloro_credits_avg_per_request", 5.0))
        cr_sum = c.get("credits_reported_sum")
        cr_calls = int(c.get("credits_reported_calls") or 0)
        if cr_sum is not None and cr_calls > 0 and n > 0:
            try:
                avg_api = float(cr_sum) / cr_calls
                credits_for_usd = float(cr_sum) + avg_api * (n - cr_calls)
            except (TypeError, ValueError, ZeroDivisionError):
                credits_for_usd = float(n) * c_avg
        else:
            credits_for_usd = float(n) * c_avg
        c["credits_for_usd_estimate"] = round(credits_for_usd, 4)
        c["usd"] = round((credits_for_usd / 1000.0) * c_per_1k, 6) if n else 0.0

    if isinstance(out.get("openai"), dict) and out.get("pricing"):
        pc = out["pricing"]
        o = out["openai"]
        o_in_m = int(o.get("input_tokens") or 0) / 1_000_000.0
        o_out_m = int(o.get("output_tokens") or 0) / 1_000_000.0
        o["usd"] = round(
            o_in_m * float(pc.get("openai_input_usd_per_million", 0.10))
            + o_out_m * float(pc.get("openai_output_usd_per_million", 0.50)),
            6,
        )

    if isinstance(out.get("dataforseo"), dict) and out.get("pricing"):
        pc = out["pricing"]
        d = out["dataforseo"]
        t_tariff = (
            int(d.get("serp_requests") or 0) * float(pc.get("dataforseo_serp_usd_per_request", 0.01))
            + int(d.get("onpage_requests") or 0) * float(pc.get("dataforseo_onpage_usd_per_request", 0.000125))
            + int(d.get("other_requests") or 0) * float(pc.get("dataforseo_other_usd_per_request", 0.01))
        )
        d["usd_tariff_fallback"] = round(t_tariff, 6)
        try:
            api_s = float(d.get("api_cost_sum") or 0)
        except (TypeError, ValueError):
            api_s = 0.0
        if api_s > 0:
            d["usd"] = round(api_s, 6)
            d["usd_source"] = "dataforseo_api_tasks_cost"
        else:
            d["usd"] = round(t_tariff, 6)
            d["usd_source"] = "env_tariffs"

    if isinstance(out.get("resend"), dict) and out.get("pricing"):
        pc = out["pricing"]
        r = out["resend"]
        r["usd"] = round(int(r.get("emails_sent") or 0) * float(pc.get("resend_usd_per_email", 0)), 6)

    if isinstance(out.get("ahrefs"), dict) and out.get("pricing"):
        pc = out["pricing"]
        a = out["ahrefs"]
        n_ah = int(a.get("http_requests") or 0)
        cpr = float(pc.get("ahrefs_credits_per_request") or 0)
        a["credits_consumed_estimate"] = int(round(n_ah * cpr))
        a["usd"] = round(n_ah * float(pc.get("ahrefs_usd_per_request") or 0), 6)

    try:
        out["total_usd_estimate"] = round(
            float(out["cloro"]["usd"])
            + float(out["openai"]["usd"])
            + float(out["dataforseo"]["usd"])
            + float(out["resend"]["usd"])
            + float(out["ahrefs"]["usd"]),
            6,
        )
    except (KeyError, TypeError, ValueError):
        pass

    return out


def persist_scan_api_costs(db: Session, scan_id: str, *, additive: bool = False) -> None:
    acc = current_accumulator()
    if not acc:
        return
    sid = (scan_id or "").strip()
    if not sid:
        return
    scan = db.query(Scan).filter(Scan.id == sid).first()
    if not scan:
        return
    new_blob = acc.to_blob()
    sm = dict(scan.summary) if isinstance(scan.summary, dict) else {}
    if additive and isinstance(sm.get("api_costs"), dict):
        merged = _merge_numeric_blobs(sm["api_costs"], new_blob)
        sm["api_costs"] = merged
    else:
        sm["api_costs"] = new_blob
    scan.summary = sm
    flag_modified(scan, "summary")
    db.add(scan)
    db.commit()
    logger.info(
        "scan api_costs persisted scan_id=%s additive=%s total_usd=%s",
        sid[:8],
        additive,
        sm["api_costs"].get("total_usd_estimate"),
    )
