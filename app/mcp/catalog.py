"""Single source of truth: MCP tool metadata, annotations, and documentation blocks."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

SCHEMA_EMPTY = {"type": "object", "properties": {}, "additionalProperties": False}


def _ann(
    title: str,
    *,
    read: bool,
    destructive: bool,
    idempotent: bool,
    open_world: bool = False,
    why_read: str,
    why_destructive: str,
    why_open: str,
    why_idempotent: str,
) -> Dict[str, Any]:
    return {
        "title": title,
        "readOnlyHint": read,
        "destructiveHint": destructive,
        "idempotentHint": idempotent,
        "openWorldHint": open_world,
        "justifications": {
            "readOnlyHint": why_read,
            "destructiveHint": why_destructive,
            "openWorldHint": why_open,
            "idempotentHint": why_idempotent,
        },
    }


def _read(title: str) -> Dict[str, Any]:
    return _ann(
        title,
        read=True,
        destructive=False,
        idempotent=True,
        why_read="Fetches account data only; does not create, update, enqueue, or delete anything.",
        why_destructive="Not a write tool.",
        why_open="Operates only on the user's CreceRank workspace (closed domain).",
        why_idempotent="Repeating the call returns the same snapshot aside from concurrent user edits.",
    )


def _read_open(title: str, *, why_open: str) -> Dict[str, Any]:
    return _ann(
        title,
        read=True,
        destructive=False,
        idempotent=True,
        open_world=True,
        why_read="Fetches data only; does not create, update, enqueue, or delete anything.",
        why_destructive="Not a write tool.",
        why_open=why_open,
        why_idempotent="Repeating the call returns the same snapshot aside from concurrent user edits.",
    )


def _overwrite(title: str, *, idempotent: bool, why_destructive: str) -> Dict[str, Any]:
    return _ann(
        title,
        read=False,
        destructive=True,
        idempotent=idempotent,
        why_read="Replaces data already stored in the CreceRank workspace.",
        why_destructive=why_destructive,
        why_open="Stays inside the user's CreceRank workspace.",
        why_idempotent=(
            "Same arguments can be retried without extra side effects."
            if idempotent
            else "A repeat generates a new replacement set."
        ),
    )


def _write_open(
    title: str,
    *,
    destructive: bool,
    idempotent: bool,
    why_destructive: str,
    why_open: str,
) -> Dict[str, Any]:
    return _ann(
        title,
        read=False,
        destructive=destructive,
        idempotent=idempotent,
        open_world=True,
        why_read="Changes state and reaches outside the CreceRank workspace.",
        why_destructive=why_destructive,
        why_open=why_open,
        why_idempotent=(
            "Same arguments can be retried without extra side effects."
            if idempotent
            else "Repeating the call may enqueue another job, send another email, or append another record."
        ),
    )


def _write(title: str, *, idempotent: bool = False) -> Dict[str, Any]:
    return _ann(
        title,
        read=False,
        destructive=False,
        idempotent=idempotent,
        why_read="Creates or updates CreceRank data (brand, scan, prompts, notes, or invites).",
        why_destructive="Additive or reversible within the product; it does not delete brands, scans, or members.",
        why_open="Does not post to the public internet as the user. Third-party LLM queries run inside CreceRank.",
        why_idempotent=(
            "Same arguments can be retried without extra side effects."
            if idempotent
            else "Repeating the call may enqueue another job or append another record."
        ),
    )


def _destructive(title: str) -> Dict[str, Any]:
    return _ann(
        title,
        read=False,
        destructive=True,
        idempotent=True,
        why_read="Deletes user data.",
        why_destructive="Removes a brand, scan, or collaborator. Not undoable from MCP.",
        why_open="Closed CreceRank workspace only.",
        why_idempotent="Deleting an already-missing resource is a no-op or a not-found error.",
    )


def _tool(
    name: str,
    title: str,
    description: str,
    *,
    annotations: Dict[str, Any],
    scope: str,
    api: str,
    when: str,
    when_not: str,
    input_schema: Optional[Dict[str, Any]] = None,
    output_schema: Optional[Dict[str, Any]] = None,
    errors: Optional[List[str]] = None,
    example_args: Optional[Dict[str, Any]] = None,
    example_result: Optional[str] = None,
    side_effects: str = "None beyond returning data.",
) -> Dict[str, Any]:
    return {
        "name": name,
        "title": title,
        "description": description,
        "annotations": annotations,
        "scope": scope,
        "api": api,
        "when": when,
        "when_not": when_not,
        "inputSchema": input_schema or SCHEMA_EMPTY,
        "outputSchema": output_schema,
        "errors": errors
        or [
            "UNAUTHENTICATED",
            "FORBIDDEN",
            "PLAN_LIMIT",
            "NOT_FOUND",
            "VALIDATION",
        ],
        "example_args": example_args or {},
        "example_result": example_result or "{}",
        "side_effects": side_effects,
    }


_BRAND_ID = {"type": "string", "description": "Brand UUID from crecerank_list_brands."}
_SCAN_ID = {"type": "string", "description": "Scan UUID. Omit to use the latest completed or running scan as the API does."}
_COMPACT = {
    "type": "boolean",
    "description": "If true (default), return a size-capped payload safe for LLM context.",
}
_PROMPT_SET = {
    "type": "string",
    "enum": ["primary", "secondary"],
    "description": (
        "Analysis set. primary is the customer scan. secondary is a separate admin-plan scan. "
        "Omit on reads to use primary. Non-admin accounts are treated as primary."
    ),
}
_PROMPT_SET_ONLY = {
    "type": "object",
    "properties": {"prompt_set": _PROMPT_SET},
    "additionalProperties": False,
}

TOOLS: List[Dict[str, Any]] = [
    _tool(
        "crecerank_whoami",
        "Who am I",
        "Return the authenticated CreceRank user: email, plan, trial status, brand/prompt limits, and whether a completed scan exists. Includes can_use_secondary_prompts (true only on the admin plan). Use before other tools to know plan gates. Does not include admin impersonation fields.",
        annotations=_read("Who am I"),
        scope="mcp.read",
        api="GET /auth/me (safe subset)",
        when="Start of a session, or to explain plan/trial limits.",
        when_not="Do not use this to mutate account settings.",
        example_result='{"email":"user@example.com","plan":"profesional","has_any_completed_scan":true}',
    ),
    _tool(
        "crecerank_list_countries",
        "List countries",
        "List ISO country codes and names available for brand tracking (LATAM + ES and others supported by setup).",
        annotations=_read("List countries"),
        scope="mcp.read",
        api="GET /setup/countries",
        when="User is creating a brand and needs a country_iso.",
        when_not="Not needed after the brand already has a country.",
    ),
    _tool(
        "crecerank_list_brands",
        "List brands",
        "List brands the user owns or can access (id, url, country, active flag, shared role). Same payload shape as the SPA brand switcher.",
        annotations=_read("List brands"),
        scope="mcp.read",
        api="GET /setup/brands",
        when="Need brand_id before switching, scanning, or reading results.",
        when_not="Do not use for admin user search.",
        example_result='{"brands":[{"id":"…","url":"https://acme.com","is_active":true}]}',
    ),
    _tool(
        "crecerank_get_brand",
        "Get active brand",
        "Return the active brand: URL, country, keywords, name variations, analysis prompts (each with id, text, included_in_scan, and prompt_set), is_admin_plan, and access role.",
        annotations=_read("Get active brand"),
        scope="mcp.read",
        api="GET /setup/brand",
        when="Inspect current setup before running a scan or editing prompts.",
        when_not="If no brand exists, create one first.",
    ),
    _tool(
        "crecerank_set_active_brand",
        "Set active brand",
        "Make another accessible brand the active workspace. Later read/write tools use this brand, matching the SPA.",
        annotations=_write("Set active brand", idempotent=True),
        scope="mcp.write",
        api="PUT /setup/active-brand",
        when="User has multiple brands and asked about a specific one.",
        when_not="Do not pass admin-only brand ids.",
        input_schema={
            "type": "object",
            "properties": {"brand_id": _BRAND_ID},
            "required": ["brand_id"],
            "additionalProperties": False,
        },
        example_args={"brand_id": "11111111-1111-1111-1111-111111111111"},
        side_effects="Updates users.active_brand_id.",
    ),
    _tool(
        "crecerank_create_brand",
        "Create brand",
        "Create a new brand project (URL + country). Trial plans cannot create extra brands (same as POST /setup/brands). Does not switch the active brand unless you call set_active_brand.",
        annotations=_write("Create brand"),
        scope="mcp.write",
        api="POST /setup/brands",
        when="User wants a new site tracked.",
        when_not="Trial users should use setup_brand on their existing project. Do not create duplicates of the same domain.",
        input_schema={
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "https://example.com"},
                "country_iso": {"type": "string", "description": "ISO-3166 alpha-2, e.g. MX, AR, ES. Default AR."},
                "keywords": {"type": "array", "items": {"type": "string"}, "description": "Optional, max 10."},
            },
            "required": ["url"],
            "additionalProperties": False,
        },
        example_args={"url": "https://acme.com", "country_iso": "MX"},
        side_effects="Inserts a brand row. Counts toward plan brand limit.",
    ),
    _tool(
        "crecerank_setup_brand",
        "Setup or update brand",
        "Create or update the active brand (Paso 1): URL, country, optional keywords. Phone is required for new accounts that do not have one yet. Same domain updates in place; a different domain creates a new brand and activates it, respecting plan limits.",
        annotations=_write("Setup or update brand"),
        scope="mcp.write",
        api="POST /setup/brand",
        when="Onboarding or changing the tracked site.",
        when_not="Do not use to delete a brand.",
        input_schema={
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "country_iso": {"type": "string"},
                "keywords": {"type": "array", "items": {"type": "string"}},
                "phone": {"type": "string"},
                "phone_country_iso": {"type": "string"},
            },
            "required": ["url"],
            "additionalProperties": False,
        },
        example_args={"url": "https://acme.com", "country_iso": "AR"},
        side_effects="May create a brand and set it active.",
    ),
    _tool(
        "crecerank_validate_brand_url",
        "Validate brand URL",
        "Check whether a URL is allowed as a CreceRank brand site (format and blocklist). Does not create a brand.",
        annotations=_read("Validate brand URL"),
        scope="mcp.read",
        api="POST /setup/validate-brand-url",
        when="Before create_brand if the URL looks suspicious.",
        when_not="Not a replacement for create_brand.",
        input_schema={
            "type": "object",
            "properties": {"url": {"type": "string"}},
            "required": ["url"],
            "additionalProperties": False,
        },
    ),
    _tool(
        "crecerank_url_brand_hints",
        "URL brand hints",
        "Read the title of a public web page and suggest brand-name variations for that URL. Does not save anything.",
        annotations=_read_open(
            "URL brand hints",
            why_open="Fetches an arbitrary public URL. The destination is not limited to the CreceRank workspace.",
        ),
        scope="mcp.read",
        api="POST /setup/url-brand-hints",
        when="User pasted a URL and wants name variations.",
        when_not="Does not persist. Use update_variations to save.",
        input_schema={
            "type": "object",
            "properties": {"url": {"type": "string"}, "country_iso": {"type": "string"}},
            "required": ["url"],
            "additionalProperties": False,
        },
    ),
    _tool(
        "crecerank_suggest_setup",
        "Suggest and save variations + prompts",
        "Generate name variations and analysis prompts for the active brand from its keywords/URL and SAVE them (same as the setup Suggest button). This is a write.",
        annotations=_write("Suggest and save setup"),
        scope="mcp.write",
        api="POST /setup/suggest",
        when="User wants automatic prompts after Paso 1.",
        when_not="If they already curated prompts, prefer update_prompts. Requires edit role.",
        side_effects="Replaces variations and prompt rows for the active brand.",
    ),
    _tool(
        "crecerank_suggest_prompts",
        "Suggest and save prompts only",
        "Replace the active brand's saved analysis prompts with a newly generated set. Keeps existing included_in_scan flags when possible.",
        annotations=_overwrite(
            "Suggest and save prompts",
            idempotent=False,
            why_destructive="Overwrites the prompt texts already saved on the brand.",
        ),
        scope="mcp.write",
        api="POST /setup/suggest-prompt",
        when="Refresh prompts without touching variations.",
        when_not="Requires keywords on the brand for good results.",
        side_effects="Overwrites prompt texts on the active brand.",
    ),
    _tool(
        "crecerank_update_variations",
        "Update brand variations",
        "Replace the mention-detection name variations for a brand. May schedule mention recalculation on past scans.",
        annotations=_overwrite(
            "Update brand variations",
            idempotent=True,
            why_destructive="Overwrites the variation list and can recalculate mentions on past scans.",
        ),
        scope="mcp.write",
        api="PUT /setup/brand/{id}/variations",
        when="User adds a trade name or typo they want detected.",
        when_not="Viewers cannot edit.",
        input_schema={
            "type": "object",
            "properties": {
                "brand_id": _BRAND_ID,
                "variations": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["brand_id", "variations"],
            "additionalProperties": False,
        },
        side_effects="May recalc mentions asynchronously.",
    ),
    _tool(
        "crecerank_update_prompts",
        "Update analysis prompts",
        "Replace the brand's analysis prompt list (text, included_in_scan, optional id, optional prompt_set). Enforces plan slot limits and 10–300 character texts. Secondary prompts are stored only on the admin plan.",
        annotations=_overwrite(
            "Update analysis prompts",
            idempotent=True,
            why_destructive="Overwrites the prompt list already saved on the brand.",
        ),
        scope="mcp.write",
        api="PUT /setup/brand/{id}/prompts",
        when="User wants a specific prompt list before scanning, including a secondary admin set.",
        when_not="To add prompts to an existing completed scan, use append_prompts instead. Include every prompt id from get_brand when editing one set, or omitted prompts are removed.",
        input_schema={
            "type": "object",
            "properties": {
                "brand_id": _BRAND_ID,
                "prompts": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {
                                "type": "string",
                                "description": "Existing prompt id from get_brand. Include it to update in place.",
                            },
                            "text": {"type": "string"},
                            "included_in_scan": {"type": "boolean"},
                            "prompt_set": {
                                **_PROMPT_SET,
                                "description": "Which analysis this prompt belongs to. Defaults to primary.",
                            },
                        },
                        "required": ["text"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["brand_id", "prompts"],
            "additionalProperties": False,
        },
        side_effects="Replaces prompt rows.",
    ),
    _tool(
        "crecerank_list_deleted_prompts",
        "List deleted prompts",
        "List soft-deleted analysis prompts for a brand (restore is not exposed via MCP).",
        annotations=_read("List deleted prompts"),
        scope="mcp.read",
        api="GET /setup/brand/{id}/prompts/deleted",
        when="User asks what prompts were removed.",
        when_not="Cannot restore from MCP.",
        input_schema={
            "type": "object",
            "properties": {"brand_id": _BRAND_ID},
            "required": ["brand_id"],
            "additionalProperties": False,
        },
    ),
    _tool(
        "crecerank_patch_official_name",
        "Set official brand name",
        "Set the display name used in the dashboard and competitor tables.",
        annotations=_write("Set official brand name", idempotent=True),
        scope="mcp.write",
        api="PATCH /setup/brands/{id}/official-name",
        when="User wants a canonical name instead of the inferred one.",
        when_not="Empty string clears the override (same as the API).",
        input_schema={
            "type": "object",
            "properties": {
                "brand_id": _BRAND_ID,
                "official_name": {"type": "string"},
            },
            "required": ["brand_id"],
            "additionalProperties": False,
        },
    ),
    _tool(
        "crecerank_delete_brand",
        "Delete brand",
        "Permanently delete a brand the user owns, including its scans. Requires mcp.destructive. Trial plans cannot delete via this path (same as the SPA).",
        annotations=_destructive("Delete brand"),
        scope="mcp.destructive",
        api="DELETE /setup/brands/{id}",
        when="User explicitly asks to remove a project forever.",
        when_not="Never infer this. Confirm the URL/id. Shared members cannot delete.",
        input_schema={
            "type": "object",
            "properties": {"brand_id": _BRAND_ID},
            "required": ["brand_id"],
            "additionalProperties": False,
        },
        errors=["UNAUTHENTICATED", "FORBIDDEN", "NOT_FOUND", "SCOPE_DENIED"],
        side_effects="Irreversible delete of brand data.",
    ),
    _tool(
        "crecerank_get_scan_settings",
        "Get scan settings",
        "Return plan prompt-slot limits used when running an analysis.",
        annotations=_read("Get scan settings"),
        scope="mcp.read",
        api="GET /dashboard/scan-settings",
        when="Before start_scan, to explain how many prompts will run.",
        when_not="Does not start a scan.",
    ),
    _tool(
        "crecerank_list_scans",
        "List scans",
        "List analyses for the active brand (id, dates, status, visibility, prompt_set). Defaults to the primary set.",
        annotations=_read("List scans"),
        scope="mcp.read",
        api="GET /dashboard/scans",
        when="Pick a scan_id for panel/sources/history. Pass prompt_set secondary to list the admin set.",
        when_not="Does not include other users' brands.",
        input_schema=_PROMPT_SET_ONLY,
    ),
    _tool(
        "crecerank_get_scan_status",
        "Get scan status",
        "Status of a specific scan_id, or the currently running scan if scan_id is omitted (queued/running/completed/failed plus progress fields). A specific scan includes its prompt_set.",
        annotations=_read("Get scan status"),
        scope="mcp.read",
        api="GET /dashboard/scan/{id} and GET /dashboard/scan-running",
        when="After start_scan. Poll; do not block.",
        when_not="Do not busy-loop faster than ~5s.",
        input_schema={
            "type": "object",
            "properties": {"scan_id": _SCAN_ID},
            "additionalProperties": False,
        },
    ),
    _tool(
        "crecerank_start_scan",
        "Start GEO analysis",
        "Enqueue a visibility scan for a brand using its saved prompts. Sends those prompts to external answer engines. Returns scan_id immediately, plus secondary_scan_id when the admin plan also has a secondary set. Omit prompt_set to run every set that has included prompts. Pass primary or secondary to run only that set. Trial accounts are limited to one completed owned scan. Then poll get_scan_status.",
        annotations=_write_open(
            "Start GEO analysis",
            destructive=False,
            idempotent=False,
            why_destructive="Adds a scan. It does not delete brands, scans, or members.",
            why_open="Sends the brand's prompts to external answer engines.",
        ),
        scope="mcp.write",
        api="POST /dashboard/run",
        when="User asks to measure or refresh AI visibility.",
        when_not="Do not start another scan while one is running for the brand. Do not use for billing.",
        input_schema={
            "type": "object",
            "properties": {
                "brand_id": {**_BRAND_ID, "description": "Defaults to the active brand if omitted."},
                "fast_scan": {"type": "boolean", "description": "If true, run the fast scan path when the API allows it."},
                "prompt_set": {
                    **_PROMPT_SET,
                    "description": "Run only this set. Omit to enqueue every set that has included prompts.",
                },
            },
            "additionalProperties": False,
        },
        errors=["UNAUTHENTICATED", "FORBIDDEN", "PLAN_LIMIT", "TRIAL_ONE_SCAN", "NOT_FOUND", "SCAN_RUNNING"],
        example_args={"brand_id": "11111111-1111-1111-1111-111111111111"},
        side_effects="Enqueues LLM queries (cost to CreceRank). Emails the user when finished.",
    ),
    _tool(
        "crecerank_append_prompts",
        "Append prompts to last scan",
        "Add one or more prompts to the last completed scan of the active brand and analyze only those prompts. Sends only the new prompts to external answer engines. 10–300 characters each, max 50 per call. prompt_set chooses primary (default) or the admin secondary set.",
        annotations=_write_open(
            "Append prompts to last scan",
            destructive=False,
            idempotent=False,
            why_destructive="Adds prompts to an existing scan. It does not delete or replace the scan.",
            why_open="Sends the new prompts to external answer engines.",
        ),
        scope="mcp.write",
        api="POST /dashboard/append-prompt and POST /dashboard/append-prompts",
        when="User wants extra questions without a full rescan.",
        when_not="If they want to replace the whole set, use update_prompts + start_scan.",
        input_schema={
            "type": "object",
            "properties": {
                "prompts": {"type": "array", "items": {"type": "string"}},
                "prompt_set": _PROMPT_SET,
            },
            "required": ["prompts"],
            "additionalProperties": False,
        },
        side_effects="Creates/fills prompt slots and starts a background merge job.",
    ),
    _tool(
        "crecerank_delete_scan",
        "Delete scan",
        "Delete a completed scan. Cannot delete queued/running scans. Requires mcp.destructive.",
        annotations=_destructive("Delete scan"),
        scope="mcp.destructive",
        api="DELETE /dashboard/scan/{id}",
        when="User explicitly wants that analysis removed from history.",
        when_not="Never while status is queued or running.",
        input_schema={
            "type": "object",
            "properties": {"scan_id": {"type": "string"}},
            "required": ["scan_id"],
            "additionalProperties": False,
        },
        errors=["UNAUTHENTICATED", "FORBIDDEN", "NOT_FOUND", "VALIDATION", "SCOPE_DENIED"],
        side_effects="Deletes scan results for that id.",
    ),
    _tool(
        "crecerank_get_panel",
        "Dashboard panel",
        "Core visibility dashboard for a scan: % visibility, change vs previous, prompt breakdown, competitors summary. Default compact=true to keep context small. Pass prompt_set secondary to read the admin analysis.",
        annotations=_read("Dashboard panel"),
        scope="mcp.read",
        api="GET /dashboard/panel",
        when="Explain how visible the brand is in AI answers.",
        when_not="Requires a completed scan.",
        input_schema={
            "type": "object",
            "properties": {"scan_id": _SCAN_ID, "compact": _COMPACT, "prompt_set": _PROMPT_SET},
            "additionalProperties": False,
        },
    ),
    _tool(
        "crecerank_get_simple_summary",
        "Simple visibility summary",
        "Short natural-language summary of the scan (cached). Optional regenerate flag matches the API. prompt_set selects which analysis to summarize when scan_id is omitted.",
        annotations=_read("Simple visibility summary"),
        scope="mcp.read",
        api="GET /dashboard/simple-summary",
        when="User wants a paragraph, not tables.",
        when_not="Not a replacement for get_panel metrics.",
        input_schema={
            "type": "object",
            "properties": {
                "scan_id": _SCAN_ID,
                "regenerate": {"type": "boolean"},
                "lang": {"type": "string", "description": "es or en"},
                "prompt_set": _PROMPT_SET,
            },
            "additionalProperties": False,
        },
    ),
    _tool(
        "crecerank_get_prompts",
        "Prompt results",
        "Per-prompt visibility and position for a scan. Pass prompt_set secondary for the admin analysis.",
        annotations=_read("Prompt results"),
        scope="mcp.read",
        api="GET /dashboard/prompts",
        when="Drill into which questions mention the brand.",
        when_not="Use get_prompt_extras for citations of one prompt.",
        input_schema={
            "type": "object",
            "properties": {"scan_id": _SCAN_ID, "compact": _COMPACT, "prompt_set": _PROMPT_SET},
            "additionalProperties": False,
        },
    ),
    _tool(
        "crecerank_get_prompt_extras",
        "Prompt extras",
        "Extra analysis for one prompt (citations/snippets used on the prompt detail page).",
        annotations=_read("Prompt extras"),
        scope="mcp.read",
        api="GET /dashboard/prompts/{id}/extras",
        when="User asks why a prompt ranked a certain way.",
        when_not="Needs a real prompt UUID from get_prompts or get_brand.",
        input_schema={
            "type": "object",
            "properties": {
                "prompt_id": {"type": "string"},
                "scan_id": _SCAN_ID,
                "prompt_set": _PROMPT_SET,
            },
            "required": ["prompt_id"],
            "additionalProperties": False,
        },
    ),
    _tool(
        "crecerank_get_prompt_visibility_history",
        "Prompt visibility history",
        "Time series of visibility % for one prompt across scans.",
        annotations=_read("Prompt visibility history"),
        scope="mcp.read",
        api="GET /dashboard/prompt-visibility-history",
        when="Trend for a specific question.",
        when_not="Use get_evolution for brand-level history.",
        input_schema={
            "type": "object",
            "properties": {
                "prompt_id": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            },
            "required": ["prompt_id"],
            "additionalProperties": False,
        },
    ),
    _tool(
        "crecerank_get_evolution",
        "Visibility evolution",
        "Brand-level visibility over time across scans of one prompt set.",
        annotations=_read("Visibility evolution"),
        scope="mcp.read",
        api="GET /dashboard/evolution",
        when="User asks if they improved vs last month. Pass prompt_set secondary for the admin set.",
        when_not="Empty if only one scan exists in that set.",
        input_schema=_PROMPT_SET_ONLY,
    ),
    _tool(
        "crecerank_get_sources",
        "Cited sources",
        "Domains and pages cited in AI answers for the scan (Fuentes). compact=true by default. Pass prompt_set secondary for the admin analysis.",
        annotations=_read("Cited sources"),
        scope="mcp.read",
        api="GET /dashboard/sources",
        when="User asks which sites AI trusts in their category.",
        when_not="Requires a completed scan.",
        input_schema={
            "type": "object",
            "properties": {"scan_id": _SCAN_ID, "compact": _COMPACT, "prompt_set": _PROMPT_SET},
            "additionalProperties": False,
        },
    ),
    _tool(
        "crecerank_get_domain_relevance_history",
        "Domain relevance history",
        "How often key domains appear across recent scans of one prompt set.",
        annotations=_read("Domain relevance history"),
        scope="mcp.read",
        api="GET /dashboard/domain-relevance-history",
        when="Track whether Wikipedia/Reddit/etc. keep being cited.",
        when_not="Not a backlink tool.",
        input_schema={
            "type": "object",
            "properties": {
                "max_scans": {"type": "integer", "minimum": 1, "maximum": 20},
                "prompt_set": _PROMPT_SET,
            },
            "additionalProperties": False,
        },
    ),
    _tool(
        "crecerank_save_visibility_note",
        "Save visibility note",
        "Save the user's note on a scan's visibility (dashboard annotation).",
        annotations=_write("Save visibility note", idempotent=True),
        scope="mcp.write",
        api="PUT /dashboard/visibility-note",
        when="User wants to remember why a spike happened.",
        when_not="Not a public comment.",
        input_schema={
            "type": "object",
            "properties": {
                "scan_id": {"type": "string"},
                "text": {"type": "string"},
            },
            "required": ["scan_id", "text"],
            "additionalProperties": False,
        },
    ),
    _tool(
        "crecerank_get_geo_recommendations",
        "GEO recommendations",
        "Actionable GEO recommendations generated for the scan.",
        annotations=_read("GEO recommendations"),
        scope="mcp.read",
        api="GET /dashboard/geo-recommendations",
        when="User asks what to do to show up more in ChatGPT.",
        when_not="Not a legal/compliance audit.",
    ),
    _tool(
        "crecerank_get_geo_playbook",
        "GEO playbook",
        "Structured GEO playbook / checklist for the brand (accionables).",
        annotations=_read("GEO playbook"),
        scope="mcp.read",
        api="GET /dashboard/geo-playbook",
        when="Plan a content/GEO program from the latest scan.",
        when_not="Marking items done uses save_geo_actionable_done.",
        input_schema={
            "type": "object",
            "properties": {"scan_id": _SCAN_ID, "compact": _COMPACT},
            "additionalProperties": False,
        },
    ),
    _tool(
        "crecerank_get_playbook_content_brief",
        "Playbook content brief",
        "Content brief attached to a playbook item.",
        annotations=_read("Playbook content brief"),
        scope="mcp.read",
        api="GET /dashboard/playbook-content-brief",
        when="User wants a draft outline for a recommended article.",
        when_not="Requires a valid playbook item id from get_geo_playbook.",
        input_schema={
            "type": "object",
            "properties": {
                "brand_id": {"type": "string"},
                "task_id": {"type": "string"},
                "channel": {"type": "string"},
                "fortnight_id": {"type": "string"},
                "playbook_slot": {"type": "string"},
                "fortnight_title": {"type": "string"},
                "regenerate": {"type": "boolean"},
                "idea_context": {"type": "string"},
            },
            "additionalProperties": False,
        },
    ),
    _tool(
        "crecerank_get_playbook_reddit_thread",
        "Playbook Reddit thread",
        "Reddit thread context for a playbook item (when the API has one).",
        annotations=_read("Playbook Reddit thread"),
        scope="mcp.read",
        api="GET /dashboard/playbook-reddit-thread",
        when="User is working a Reddit GEO action.",
        when_not="May be empty if no thread was attached.",
        input_schema={
            "type": "object",
            "properties": {
                "brand_id": {"type": "string"},
                "task_id": {"type": "string"},
                "idea_context": {"type": "string"},
            },
            "additionalProperties": False,
        },
    ),
    _tool(
        "crecerank_save_geo_actionable_done",
        "Mark GEO action done",
        "Toggle a GEO actionable checklist item as done or not done.",
        annotations=_write("Mark GEO action done", idempotent=True),
        scope="mcp.write",
        api="PUT /dashboard/geo-actionable-done",
        when="User completed (or undid) a recommended action.",
        when_not="Does not publish anything externally.",
        input_schema={
            "type": "object",
            "properties": {
                "check_id": {"type": "string"},
                "done": {"type": "boolean"},
                "brand_id": {"type": "string"},
            },
            "required": ["check_id", "done"],
            "additionalProperties": False,
        },
    ),
    _tool(
        "crecerank_save_geo_actionable_note",
        "Save GEO action note",
        "Save a private note on a GEO actionable item.",
        annotations=_write("Save GEO action note", idempotent=True),
        scope="mcp.write",
        api="PUT /dashboard/geo-actionable-note",
        when="User wants to remember implementation details.",
        when_not="Not shared with other brands.",
        input_schema={
            "type": "object",
            "properties": {
                "check_id": {"type": "string"},
                "note": {"type": "string"},
            },
            "required": ["check_id", "note"],
            "additionalProperties": False,
        },
    ),
    _tool(
        "crecerank_list_brand_members",
        "List brand members",
        "List collaborators on a brand the user owns.",
        annotations=_read("List brand members"),
        scope="mcp.read",
        api="GET /setup/brands/{id}/members",
        when="User asks who has access.",
        when_not="Invite acceptance stays in the browser.",
        input_schema={
            "type": "object",
            "properties": {"brand_id": _BRAND_ID},
            "required": ["brand_id"],
            "additionalProperties": False,
        },
    ),
    _tool(
        "crecerank_create_share_invite",
        "Create brand share invite",
        "Create an invite link (co_owner or viewer). If notify_email is set, email that person. The email cannot be unsent. Does not accept invites.",
        annotations=_write_open(
            "Create brand share invite",
            destructive=True,
            idempotent=False,
            why_destructive="Sending the invite email cannot be unsent.",
            why_open="Can email an invitee outside the CreceRank workspace.",
        ),
        scope="mcp.write",
        api="POST /setup/brands/{id}/share-invites",
        when="Owner wants to add a teammate.",
        when_not="Do not try to accept tokens via MCP.",
        input_schema={
            "type": "object",
            "properties": {
                "brand_id": _BRAND_ID,
                "role": {"type": "string", "enum": ["co_owner", "viewer"]},
                "notify_email": {"type": "string"},
            },
            "required": ["brand_id", "role"],
            "additionalProperties": False,
        },
        side_effects="Creates a tokenized invite; may send email.",
    ),
    _tool(
        "crecerank_revoke_brand_member",
        "Revoke brand member",
        "Remove a collaborator from a brand. Requires mcp.destructive.",
        annotations=_destructive("Revoke brand member"),
        scope="mcp.destructive",
        api="DELETE /setup/brands/{id}/members/{user}",
        when="Owner explicitly removes access.",
        when_not="Cannot remove the owner.",
        input_schema={
            "type": "object",
            "properties": {
                "brand_id": _BRAND_ID,
                "member_user_id": {"type": "string"},
            },
            "required": ["brand_id", "member_user_id"],
            "additionalProperties": False,
        },
        errors=["UNAUTHENTICATED", "FORBIDDEN", "NOT_FOUND", "SCOPE_DENIED"],
    ),
    _tool(
        "crecerank_get_share_log",
        "Brand share log",
        "Recent brand-share activity for the profile (invites sent/accepted).",
        annotations=_read("Brand share log"),
        scope="mcp.read",
        api="GET /setup/profile-brand-share-log",
        when="Audit who was invited.",
        when_not="Not the admin audit log.",
        input_schema={
            "type": "object",
            "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 100}},
            "additionalProperties": False,
        },
    ),
    _tool(
        "crecerank_get_ga4_summary",
        "GA4 AI traffic summary",
        "Read the Google Analytics 4 summary for the active brand when Analytics is already connected. If it is not connected, returns connected=false. Does not start a Google sign-in.",
        annotations=_read_open(
            "GA4 AI traffic summary",
            why_open="Reads the connected Google Analytics account, outside the CreceRank workspace.",
        ),
        scope="mcp.read",
        api="GET /dashboard/ga4/summary",
        when="User asks how much traffic comes from AI/ChatGPT.",
        when_not="Cannot start Google OAuth from MCP.",
        input_schema={
            "type": "object",
            "properties": {
                "start_date": {"type": "string"},
                "end_date": {"type": "string"},
                "days": {"type": "integer"},
            },
            "additionalProperties": False,
        },
    ),
    _tool(
        "crecerank_list_ga4_properties",
        "List GA4 properties",
        "List Google Analytics accounts and properties already connected to the brand.",
        annotations=_read_open(
            "List GA4 properties",
            why_open="Lists properties from the connected Google Analytics account.",
        ),
        scope="mcp.read",
        api="GET /dashboard/ga4/property-options",
        when="User needs to pick a property_id.",
        when_not="Fails until GA4 is connected in the dashboard.",
    ),
    _tool(
        "crecerank_select_ga4_property",
        "Select GA4 property",
        "Select which GA4 property to use for the active brand.",
        annotations=_write("Select GA4 property", idempotent=True),
        scope="mcp.write",
        api="POST /dashboard/ga4/select-property",
        when="Brand is connected and user chooses a property.",
        when_not="Does not start Google login.",
        input_schema={
            "type": "object",
            "properties": {"property_id": {"type": "string"}},
            "required": ["property_id"],
            "additionalProperties": False,
        },
    ),
    _tool(
        "crecerank_disconnect_ga4",
        "Disconnect GA4",
        "Revoke the Google Analytics connection for the active brand and clear the stored tokens. Does not delete data in Google Analytics.",
        annotations=_write_open(
            "Disconnect GA4",
            destructive=True,
            idempotent=True,
            why_destructive="Revokes Analytics access for the brand. Reconnecting requires the dashboard.",
            why_open="Changes the connection to the user's Google Analytics account.",
        ),
        scope="mcp.write",
        api="POST /dashboard/ga4/disconnect",
        when="User asks to unlink Analytics.",
        when_not="Does not delete GA4 data in Google.",
    ),
    _tool(
        "crecerank_get_subscription",
        "Get subscription",
        "Read-only plan and trial info. Cannot start Polar checkout.",
        annotations=_read("Get subscription"),
        scope="mcp.read",
        api="GET /billing/subscription",
        when="Explain plan limits or trial end date.",
        when_not="Never collect payment details. Send humans to /pagos.",
    ),
    _tool(
        "crecerank_list_invoices",
        "List invoices",
        "List billing invoices for the account (read-only).",
        annotations=_read("List invoices"),
        scope="mcp.read",
        api="GET /billing/invoices",
        when="User asks for billing history.",
        when_not="No refunds or checkout from MCP.",
    ),
]


TOOLS_BY_NAME = {t["name"]: t for t in TOOLS}


def mcp_tool_list_payload() -> List[Dict[str, Any]]:
    out = []
    for t in TOOLS:
        ann = t["annotations"]
        item = {
            "name": t["name"],
            "title": t["title"],
            "description": t["description"],
            "inputSchema": t["inputSchema"],
            "annotations": {
                "title": ann.get("title") or t["title"],
                "readOnlyHint": bool(ann["readOnlyHint"]),
                "destructiveHint": bool(ann["destructiveHint"]),
                "idempotentHint": bool(ann["idempotentHint"]),
                "openWorldHint": bool(ann["openWorldHint"]),
            },
        }
        if t.get("outputSchema"):
            item["outputSchema"] = t["outputSchema"]
        out.append(item)
    return out


def render_tool_markdown(t: Dict[str, Any]) -> str:
    ann = t["annotations"]
    just = ann.get("justifications") or {}
    lines = [
        f"# {t['title']} (`{t['name']}`)",
        "",
        t["description"],
        "",
        "## When to use",
        t["when"],
        "",
        "## When not to use",
        t["when_not"],
        "",
        "## Auth scope",
        f"`{t['scope']}`",
        "",
        "## Equivalent API",
        t["api"],
        "",
        "## Side effects",
        t["side_effects"],
        "",
        "## Annotations",
        f"- readOnlyHint: `{ann['readOnlyHint']}` — {just.get('readOnlyHint', '')}",
        f"- destructiveHint: `{ann['destructiveHint']}` — {just.get('destructiveHint', '')}",
        f"- openWorldHint: `{ann['openWorldHint']}` — {just.get('openWorldHint', '')}",
        f"- idempotentHint: `{ann['idempotentHint']}` — {just.get('idempotentHint', '')}",
        "",
        "## Input schema",
        "```json",
        _json(t["inputSchema"]),
        "```",
        "",
        "## Example arguments",
        "```json",
        _json(t.get("example_args") or {}),
        "```",
        "",
        "## Example result (illustrative)",
        "```json",
        t.get("example_result") or "{}",
        "```",
        "",
        "## Errors",
        ", ".join(f"`{e}`" for e in t.get("errors") or []),
        "",
        "## Plan and ownership",
        "Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.",
        "",
        "## Pagination / payload caps",
        "List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.",
        "",
        "## Positive conversation",
        "User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).",
        "",
        "## Negative conversation",
        "Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.",
        "",
    ]
    return "\n".join(lines)


def _json(obj: Any) -> str:
    import json

    return json.dumps(obj, ensure_ascii=False, indent=2)


def render_all_tools_markdown() -> str:
    parts = [
        "# CreceRank MCP tools",
        "",
        "Remote MCP server for Claude, ChatGPT, Cursor, and other MCP clients.",
        f"Canonical URL: see `/llms.txt`. Tools: {len(TOOLS)}.",
        "",
    ]
    for t in TOOLS:
        parts.append(render_tool_markdown(t))
        parts.append("\n---\n")
    return "\n".join(parts)
