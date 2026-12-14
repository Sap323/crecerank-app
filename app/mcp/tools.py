"""Call existing FastAPI route functions with an MCP-authenticated user."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session
from starlette.requests import Request

from app.auth.models import User
from app.auth.native_client import max_brands_for_context, max_prompt_slots_for_context
from app.auth.service import user_has_any_completed_scan, user_has_visible_scan
from app.setup.brand_access import user_has_shared_brand_access
from app.mcp.catalog import TOOLS_BY_NAME
from app.mcp.sanitize_out import compact_json
from app.plans import (
    PLAN_ADMIN,
    effective_plan,
    has_active_subscription_access,
    has_payment_method_linked,
    is_platform_admin,
    is_trial_period_expired,
    monthly_price_usd,
    plan_display_name,
    stored_plan,
    trial_end_utc,
    user_requires_subscription_paywall,
)


@dataclass
class McpCallContext:
    db: Session
    user: User
    request: Request
    scopes: List[str]
    client_id: str


class McpToolError(Exception):
    def __init__(self, code: str, message: str, http_status: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


_PROMPT_SETS = ("primary", "secondary")


def prompt_set_arg(raw: Any) -> Optional[str]:
    """primary | secondary, or None when the caller omitted the field."""
    if raw is None or str(raw).strip() == "":
        return None
    value = str(raw).strip().lower()
    if value not in _PROMPT_SETS:
        raise McpToolError("VALIDATION", "prompt_set must be primary or secondary.", 400)
    return value


def request_with_prompt_set(base: Request, prompt_set: Optional[str]) -> Request:
    if not prompt_set:
        return base
    scope = dict(base.scope)
    scope["query_string"] = f"prompt_set={prompt_set}".encode("ascii")
    return Request(scope)


def fake_request(host: str = "app.crecerank.com") -> Request:
    return Request(
        {
            "type": "http",
            "http_version": "1.1",
            "method": "POST",
            "scheme": "https",
            "path": "/mcp",
            "raw_path": b"/mcp",
            "query_string": b"",
            "headers": [(b"host", host.encode("ascii"))],
            "client": ("127.0.0.1", 1234),
            "server": (host, 443),
        }
    )


def ensure_subscribed(user: User) -> None:
    if is_platform_admin(user):
        return
    if has_active_subscription_access(user):
        return
    raise McpToolError(
        "TRIAL_EXPIRED",
        "Tu prueba gratis terminó. Suscribite a un plan en https://app.crecerank.com/pagos para usar MCP.",
        402,
    )


def _require_scope(ctx: McpCallContext, needed: str) -> None:
    if needed == "mcp.read":
        if "mcp.read" not in ctx.scopes and "mcp.write" not in ctx.scopes and "mcp.destructive" not in ctx.scopes:
            raise McpToolError("SCOPE_DENIED", "This tool needs mcp.read.", 403)
        return
    if needed not in ctx.scopes:
        raise McpToolError("SCOPE_DENIED", f"This tool needs scope {needed}. Re-authorize with that scope.", 403)


def _unwrap(exc: HTTPException) -> McpToolError:
    detail = exc.detail
    msg = detail if isinstance(detail, str) else str(detail)
    if isinstance(detail, dict):
        msg = str(detail.get("message") or detail.get("code") or detail)
        code = str(detail.get("code") or "API_ERROR").upper().replace(" ", "_")
    else:
        code = "API_ERROR"
    status = exc.status_code or 400
    if status == 401:
        code = "UNAUTHENTICATED"
    elif status == 402:
        code = "TRIAL_EXPIRED"
    elif status == 403:
        code = "FORBIDDEN"
    elif status == 404:
        code = "NOT_FOUND"
    elif status == 400 and "prueba" in msg.lower() and "análisis" in msg.lower():
        code = "TRIAL_ONE_SCAN"
    elif status == 400 and "plan" in msg.lower():
        code = "PLAN_LIMIT"
    return McpToolError(code, msg[:800], status)


def call_route(fn: Callable, **kwargs):
    try:
        return fn(**kwargs)
    except HTTPException as e:
        raise _unwrap(e) from e


def _args(raw: Any) -> Dict[str, Any]:
    return raw if isinstance(raw, dict) else {}


def _whoami(ctx: McpCallContext, _a: Dict[str, Any]) -> Dict[str, Any]:
    user = ctx.user
    req = ctx.request
    plan = effective_plan(user)
    te = trial_end_utc(user)
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "plan": plan,
        "plan_stored": stored_plan(user),
        "plan_name": plan_display_name(plan),
        "max_brands": max_brands_for_context(req, user),
        "max_prompt_slots": max_prompt_slots_for_context(req, user),
        "monthly_price_usd": monthly_price_usd(plan),
        "is_platform_admin": is_platform_admin(user),
        "has_any_completed_scan": user_has_any_completed_scan(ctx.db, user.id),
        "has_visible_scan": user_has_visible_scan(ctx.db, user.id),
        "has_shared_brand_access": user_has_shared_brand_access(ctx.db, user.id),
        "trial_ends_at": te.isoformat() if te else None,
        "trial_expired": is_trial_period_expired(user),
        "has_payment_method": has_payment_method_linked(user),
        "subscription_blocked": user_requires_subscription_paywall(user, user),
        "can_use_secondary_prompts": plan == PLAN_ADMIN,
        "mcp_client_id": ctx.client_id,
        "mcp_scopes": ctx.scopes,
    }


def dispatch_tool(name: str, arguments: Any, ctx: McpCallContext) -> Any:
    spec = TOOLS_BY_NAME.get(name)
    if not spec:
        raise McpToolError("NOT_FOUND", f"Unknown tool {name}", 404)
    _require_scope(ctx, spec["scope"])
    ensure_subscribed(ctx.user)
    args = _args(arguments)
    handler = HANDLERS.get(name)
    if not handler:
        raise McpToolError("NOT_FOUND", f"Tool {name} is not implemented", 500)
    result = handler(ctx, args)
    if args.get("compact", True) and name in COMPACT_TOOLS:
        return compact_json(result)
    return result


def _h_list_countries(ctx, a):
    from app.setup.routes import list_countries

    return call_route(list_countries)


def _h_list_brands(ctx, a):
    from app.setup.routes import list_brands

    return call_route(list_brands, request=ctx.request, db=ctx.db, user=ctx.user)


def _h_get_brand(ctx, a):
    from app.setup.routes import get_brand

    return call_route(get_brand, request=ctx.request, db=ctx.db, user=ctx.user)


def _h_set_active(ctx, a):
    from app.setup.routes import ActiveBrandBody, _set_active_brand

    body = ActiveBrandBody(brand_id=str(a.get("brand_id") or ""))
    return call_route(_set_active_brand, body=body, db=ctx.db, user=ctx.user)


def _h_create_brand(ctx, a):
    from app.setup.routes import NewBrandBody, create_brand

    body = NewBrandBody(
        url=str(a.get("url") or ""),
        country_iso=str(a.get("country_iso") or "AR"),
        keywords=list(a.get("keywords") or []),
    )
    return call_route(create_brand, body=body, request=ctx.request, db=ctx.db, user=ctx.user)


def _h_setup_brand(ctx, a):
    from app.setup.routes import Step1Body, create_or_update_brand_step1

    kws = a.get("keywords") or []
    body = Step1Body(
        url=str(a.get("url") or ""),
        country_iso=str(a.get("country_iso") or "AR"),
        keywords=list(kws),
        phone=a.get("phone"),
        phone_country_iso=a.get("phone_country_iso"),
    )
    return call_route(create_or_update_brand_step1, body=body, request=ctx.request, db=ctx.db, user=ctx.user)


def _h_validate_url(ctx, a):
    from app.setup.routes import ValidateBrandUrlBody, validate_brand_url_endpoint

    return call_route(validate_brand_url_endpoint, body=ValidateBrandUrlBody(url=str(a.get("url") or "")), user=ctx.user)


def _h_url_hints(ctx, a):
    from app.setup.routes import UrlBrandHintsBody, url_brand_hints

    return call_route(
        url_brand_hints,
        body=UrlBrandHintsBody(url=str(a.get("url") or ""), country_iso=str(a.get("country_iso") or "AR")),
        user=ctx.user,
    )


def _h_suggest_setup(ctx, a):
    from app.setup.routes import suggest_variations_and_prompts

    return call_route(suggest_variations_and_prompts, request=ctx.request, db=ctx.db, user=ctx.user)


def _h_suggest_prompts(ctx, a):
    from app.setup.routes import suggest_prompt_only

    return call_route(suggest_prompt_only, request=ctx.request, db=ctx.db, user=ctx.user)


def _h_update_variations(ctx, a):
    from app.setup.routes import VariationsBody, update_variations

    return call_route(
        update_variations,
        brand_id=str(a.get("brand_id") or ""),
        body=VariationsBody(variations=list(a.get("variations") or [])),
        db=ctx.db,
        user=ctx.user,
    )


def _h_update_prompts(ctx, a):
    from app.setup.routes import PromptLine, PromptsBody, update_prompts

    lines = []
    for p in a.get("prompts") or []:
        if isinstance(p, str):
            lines.append(PromptLine(text=p, included_in_scan=True, prompt_set="primary"))
        else:
            pid = str(p.get("id") or "").strip() or None
            lines.append(
                PromptLine(
                    text=str(p.get("text") or ""),
                    included_in_scan=bool(p.get("included_in_scan", True)),
                    id=pid,
                    prompt_set=prompt_set_arg(p.get("prompt_set")) or "primary",
                )
            )
    return call_route(
        update_prompts,
        brand_id=str(a.get("brand_id") or ""),
        body=PromptsBody(prompts=lines),
        request=ctx.request,
        db=ctx.db,
        user=ctx.user,
    )


def _h_deleted_prompts(ctx, a):
    from app.setup.routes import list_deleted_prompts

    return call_route(list_deleted_prompts, brand_id=str(a.get("brand_id") or ""), db=ctx.db, user=ctx.user)


def _h_official_name(ctx, a):
    from app.setup.routes import OfficialNameBody, patch_brand_official_name

    return call_route(
        patch_brand_official_name,
        brand_id=str(a.get("brand_id") or ""),
        body=OfficialNameBody(official_name=str(a.get("official_name") or "")),
        db=ctx.db,
        user=ctx.user,
    )


def _h_delete_brand(ctx, a):
    from app.setup.routes import delete_brand

    return call_route(delete_brand, brand_id=str(a.get("brand_id") or ""), request=ctx.request, db=ctx.db, user=ctx.user)


def _h_scan_settings(ctx, a):
    from app.dashboard.routes import get_scan_settings

    return call_route(get_scan_settings, request=ctx.request, db=ctx.db, user=ctx.user)


def _h_list_scans(ctx, a):
    from app.dashboard.routes import list_scans

    return call_route(
        list_scans,
        prompt_set=prompt_set_arg(a.get("prompt_set")),
        db=ctx.db,
        user=ctx.user,
    )


def _h_scan_status(ctx, a):
    sid = str(a.get("scan_id") or "").strip()
    if sid:
        from app.dashboard.routes import get_scan_status

        return call_route(get_scan_status, scan_id=sid, db=ctx.db, user=ctx.user)
    from app.dashboard.routes import get_scan_running

    return call_route(get_scan_running, db=ctx.db, user=ctx.user)


def _h_start_scan(ctx, a):
    from app.dashboard.routes import RunScanBody, execute_analysis
    from app.setup.context import get_active_brand

    bid = str(a.get("brand_id") or "").strip()
    if not bid:
        brand = get_active_brand(ctx.db, ctx.user)
        if not brand:
            raise McpToolError("NOT_FOUND", "No brand configured", 404)
        bid = brand.id
    body = RunScanBody(
        brand_id=bid,
        fast_scan=bool(a.get("fast_scan")),
        prompt_set=prompt_set_arg(a.get("prompt_set")),
    )
    return call_route(
        execute_analysis,
        body=body,
        request=ctx.request,
        db=ctx.db,
        user=ctx.user,
        real=ctx.user,
    )


def _h_append_prompts(ctx, a):
    from app.dashboard.routes import AppendPromptBody, AppendPromptsBody, post_append_prompt, post_append_prompts

    prompts = [str(p).strip() for p in (a.get("prompts") or []) if str(p).strip()]
    if not prompts:
        raise McpToolError("VALIDATION", "Provide at least one prompt.", 400)
    wanted = prompt_set_arg(a.get("prompt_set"))
    if len(prompts) == 1:
        return call_route(
            post_append_prompt,
            body=AppendPromptBody(text=prompts[0], prompt_set=wanted),
            request=ctx.request,
            db=ctx.db,
            user=ctx.user,
            real=ctx.user,
        )
    return call_route(
        post_append_prompts,
        body=AppendPromptsBody(texts=prompts, prompt_set=wanted),
        request=ctx.request,
        db=ctx.db,
        user=ctx.user,
        real=ctx.user,
    )


def _h_delete_scan(ctx, a):
    from app.dashboard.routes import delete_completed_scan

    return call_route(
        delete_completed_scan,
        scan_id=str(a.get("scan_id") or ""),
        db=ctx.db,
        user=ctx.user,
        real=ctx.user,
    )


def _h_panel(ctx, a):
    from app.dashboard.routes import get_panel

    sid = str(a.get("scan_id") or "").strip() or None
    return call_route(
        get_panel,
        request=request_with_prompt_set(ctx.request, prompt_set_arg(a.get("prompt_set"))),
        scan_id=sid,
        db=ctx.db,
        user=ctx.user,
    )


def _h_summary(ctx, a):
    from app.dashboard.routes import get_dashboard_simple_summary

    sid = str(a.get("scan_id") or "").strip() or None
    lang = str(a.get("lang") or "").strip() or None
    return call_route(
        get_dashboard_simple_summary,
        scan_id=sid,
        regenerate=bool(a.get("regenerate")),
        lang=lang,
        prompt_set=prompt_set_arg(a.get("prompt_set")),
        db=ctx.db,
        user=ctx.user,
    )


def _h_prompts(ctx, a):
    from app.dashboard.routes import get_prompts_raw

    sid = str(a.get("scan_id") or "").strip() or None
    return call_route(
        get_prompts_raw,
        scan_id=sid,
        view_providers=None,
        prompt_set=prompt_set_arg(a.get("prompt_set")),
        db=ctx.db,
        user=ctx.user,
    )


def _h_prompt_extras(ctx, a):
    from app.dashboard.routes import get_prompt_detail_extras_route

    sid = str(a.get("scan_id") or "").strip() or None
    return call_route(
        get_prompt_detail_extras_route,
        prompt_id=str(a.get("prompt_id") or ""),
        scan_id=sid,
        prompt_set=prompt_set_arg(a.get("prompt_set")),
        db=ctx.db,
        user=ctx.user,
    )


def _h_prompt_hist(ctx, a):
    from app.dashboard.routes import get_prompt_visibility_history

    return call_route(
        get_prompt_visibility_history,
        prompt_id=str(a.get("prompt_id") or ""),
        limit=int(a.get("limit") or 30),
        db=ctx.db,
        user=ctx.user,
    )


def _h_evolution(ctx, a):
    from app.dashboard.routes import get_evolution

    return call_route(
        get_evolution,
        prompt_set=prompt_set_arg(a.get("prompt_set")),
        db=ctx.db,
        user=ctx.user,
    )


def _h_sources(ctx, a):
    from app.dashboard.routes import get_sources

    sid = str(a.get("scan_id") or "").strip() or None
    return call_route(
        get_sources,
        scan_id=sid,
        view_providers=None,
        prompt_set=prompt_set_arg(a.get("prompt_set")),
        db=ctx.db,
        user=ctx.user,
    )


def _h_domain_hist(ctx, a):
    from app.dashboard.routes import get_domain_relevance_history

    return call_route(
        get_domain_relevance_history,
        max_scans=min(10, int(a.get("max_scans") or 10)),
        view_providers=None,
        prompt_set=prompt_set_arg(a.get("prompt_set")),
        db=ctx.db,
        user=ctx.user,
    )


def _h_vis_note(ctx, a):
    from app.dashboard.routes import VisibilityNoteBody, put_visibility_note

    return call_route(
        put_visibility_note,
        body=VisibilityNoteBody(scan_id=str(a.get("scan_id") or ""), text=str(a.get("text") or "")),
        db=ctx.db,
        user=ctx.user,
    )


def _h_geo_rec(ctx, a):
    from app.dashboard.routes import get_geo_recommendations

    sid = str(a.get("scan_id") or "").strip() or None
    return call_route(get_geo_recommendations, scan_id=sid, db=ctx.db, user=ctx.user)


def _h_geo_playbook(ctx, a):
    from app.dashboard.routes import get_geo_playbook

    sid = str(a.get("scan_id") or "").strip() or None
    return call_route(get_geo_playbook, request=ctx.request, brand_id="", scan_id=sid, db=ctx.db, user=ctx.user)


def _h_playbook_brief(ctx, a):
    from app.dashboard.routes import get_playbook_content_brief_route

    return call_route(
        get_playbook_content_brief_route,
        brand_id=str(a.get("brand_id") or ""),
        task_id=str(a.get("task_id") or ""),
        channel=str(a.get("channel") or ""),
        fortnight_id=str(a.get("fortnight_id") or ""),
        playbook_slot=str(a.get("playbook_slot") or ""),
        fortnight_title=str(a.get("fortnight_title") or ""),
        regenerate=bool(a.get("regenerate")),
        idea_context=str(a.get("idea_context") or ""),
        db=ctx.db,
        user=ctx.user,
    )


def _h_reddit(ctx, a):
    from app.dashboard.routes import get_playbook_reddit_thread_route

    return call_route(
        get_playbook_reddit_thread_route,
        brand_id=str(a.get("brand_id") or ""),
        task_id=str(a.get("task_id") or ""),
        idea_context=str(a.get("idea_context") or ""),
        db=ctx.db,
        user=ctx.user,
    )


def _h_geo_done(ctx, a):
    from app.dashboard.routes import GeoActionableDoneBody, put_geo_actionable_done

    return call_route(
        put_geo_actionable_done,
        body=GeoActionableDoneBody(
            check_id=str(a.get("check_id") or ""),
            done=bool(a.get("done")),
            brand_id=str(a.get("brand_id") or ""),
        ),
        db=ctx.db,
        user=ctx.user,
    )


def _h_geo_note(ctx, a):
    from app.dashboard.routes import GeoActionableNoteBody, put_geo_actionable_note

    return call_route(
        put_geo_actionable_note,
        body=GeoActionableNoteBody(check_id=str(a.get("check_id") or ""), note=str(a.get("note") or "")),
        db=ctx.db,
        user=ctx.user,
    )


def _h_members(ctx, a):
    from app.setup.brand_share_routes import list_brand_members

    return call_route(list_brand_members, brand_id=str(a.get("brand_id") or ""), db=ctx.db, user=ctx.user)


def _h_invite(ctx, a):
    from app.setup.brand_share_routes import CreateShareInviteBody, create_share_invite

    return call_route(
        create_share_invite,
        brand_id=str(a.get("brand_id") or ""),
        body=CreateShareInviteBody(role=str(a.get("role") or "viewer"), notify_email=a.get("notify_email")),
        db=ctx.db,
        user=ctx.user,
    )


def _h_revoke_member(ctx, a):
    from app.setup.brand_share_routes import revoke_brand_member

    return call_route(
        revoke_brand_member,
        brand_id=str(a.get("brand_id") or ""),
        member_user_id=str(a.get("member_user_id") or ""),
        db=ctx.db,
        user=ctx.user,
    )


def _h_share_log(ctx, a):
    from app.setup.brand_share_routes import profile_brand_share_log

    return call_route(profile_brand_share_log, db=ctx.db, user=ctx.user, limit=int(a.get("limit") or 50))


def _h_ga4_summary(ctx, a):
    from app.dashboard.ga4_routes import ga4_summary

    return call_route(
        ga4_summary,
        request=ctx.request,
        start_date=a.get("start_date"),
        end_date=a.get("end_date"),
        days=int(a.get("days") or 30),
        db=ctx.db,
        user=ctx.user,
    )


def _h_ga4_props(ctx, a):
    from app.dashboard.ga4_routes import ga4_property_options

    return call_route(ga4_property_options, db=ctx.db, user=ctx.user)


def _h_ga4_select(ctx, a):
    from app.dashboard.ga4_routes import Ga4SelectPropertyBody, ga4_select_property

    return call_route(
        ga4_select_property,
        body=Ga4SelectPropertyBody(property_id=str(a.get("property_id") or "")),
        db=ctx.db,
        user=ctx.user,
    )


def _h_ga4_disc(ctx, a):
    from app.dashboard.ga4_routes import ga4_disconnect

    return call_route(ga4_disconnect, db=ctx.db, user=ctx.user)


def _h_sub(ctx, a):
    from app.billing.routes import get_subscription_summary

    return call_route(get_subscription_summary, db=ctx.db, user=ctx.user)


def _h_invoices(ctx, a):
    from app.billing.routes import list_invoices

    return call_route(list_invoices, db=ctx.db, user=ctx.user)


HANDLERS = {
    "crecerank_whoami": _whoami,
    "crecerank_list_countries": _h_list_countries,
    "crecerank_list_brands": _h_list_brands,
    "crecerank_get_brand": _h_get_brand,
    "crecerank_set_active_brand": _h_set_active,
    "crecerank_create_brand": _h_create_brand,
    "crecerank_setup_brand": _h_setup_brand,
    "crecerank_validate_brand_url": _h_validate_url,
    "crecerank_url_brand_hints": _h_url_hints,
    "crecerank_suggest_setup": _h_suggest_setup,
    "crecerank_suggest_prompts": _h_suggest_prompts,
    "crecerank_update_variations": _h_update_variations,
    "crecerank_update_prompts": _h_update_prompts,
    "crecerank_list_deleted_prompts": _h_deleted_prompts,
    "crecerank_patch_official_name": _h_official_name,
    "crecerank_delete_brand": _h_delete_brand,
    "crecerank_get_scan_settings": _h_scan_settings,
    "crecerank_list_scans": _h_list_scans,
    "crecerank_get_scan_status": _h_scan_status,
    "crecerank_start_scan": _h_start_scan,
    "crecerank_append_prompts": _h_append_prompts,
    "crecerank_delete_scan": _h_delete_scan,
    "crecerank_get_panel": _h_panel,
    "crecerank_get_simple_summary": _h_summary,
    "crecerank_get_prompts": _h_prompts,
    "crecerank_get_prompt_extras": _h_prompt_extras,
    "crecerank_get_prompt_visibility_history": _h_prompt_hist,
    "crecerank_get_evolution": _h_evolution,
    "crecerank_get_sources": _h_sources,
    "crecerank_get_domain_relevance_history": _h_domain_hist,
    "crecerank_save_visibility_note": _h_vis_note,
    "crecerank_get_geo_recommendations": _h_geo_rec,
    "crecerank_get_geo_playbook": _h_geo_playbook,
    "crecerank_get_playbook_content_brief": _h_playbook_brief,
    "crecerank_get_playbook_reddit_thread": _h_reddit,
    "crecerank_save_geo_actionable_done": _h_geo_done,
    "crecerank_save_geo_actionable_note": _h_geo_note,
    "crecerank_list_brand_members": _h_members,
    "crecerank_create_share_invite": _h_invite,
    "crecerank_revoke_brand_member": _h_revoke_member,
    "crecerank_get_share_log": _h_share_log,
    "crecerank_get_ga4_summary": _h_ga4_summary,
    "crecerank_list_ga4_properties": _h_ga4_props,
    "crecerank_select_ga4_property": _h_ga4_select,
    "crecerank_disconnect_ga4": _h_ga4_disc,
    "crecerank_get_subscription": _h_sub,
    "crecerank_list_invoices": _h_invoices,
}

COMPACT_TOOLS = {
    "crecerank_get_panel",
    "crecerank_get_prompts",
    "crecerank_get_sources",
    "crecerank_get_geo_playbook",
    "crecerank_get_domain_relevance_history",
}

assert set(HANDLERS) == set(TOOLS_BY_NAME), (
    set(TOOLS_BY_NAME) - set(HANDLERS),
    set(HANDLERS) - set(TOOLS_BY_NAME),
)
