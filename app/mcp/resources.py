"""MCP resources and server prompts."""
from __future__ import annotations

from typing import Any, Dict, List

from app.mcp.catalog import TOOLS, TOOLS_BY_NAME, render_all_tools_markdown, render_tool_markdown
from app.mcp.install import (
    chatgpt_connector_url,
    claude_code_cli,
    claude_desktop_config,
    cursor_mcp_json,
    llms_txt,
    mcp_discovery_document,
)
from app.mcp.urls import mcp_resource_url


def list_resources() -> List[Dict[str, Any]]:
    items = [
        {"uri": "crecerank://docs/index", "name": "Tool catalog", "mimeType": "text/markdown"},
        {"uri": "crecerank://llms.txt", "name": "llms.txt", "mimeType": "text/plain"},
        {"uri": "crecerank://install/cursor", "name": "Cursor mcp.json", "mimeType": "application/json"},
        {"uri": "crecerank://install/claude-code", "name": "Claude Code command", "mimeType": "text/plain"},
        {"uri": "crecerank://install/claude-desktop", "name": "Claude Desktop config", "mimeType": "application/json"},
        {"uri": "crecerank://install/chatgpt", "name": "ChatGPT connector URL", "mimeType": "text/plain"},
        {"uri": "crecerank://install/generic", "name": "Discovery JSON", "mimeType": "application/json"},
    ]
    for t in TOOLS:
        items.append(
            {
                "uri": f"crecerank://docs/tools/{t['name']}",
                "name": t["title"],
                "mimeType": "text/markdown",
            }
        )
    return items


def read_resource(uri: str) -> Dict[str, Any]:
    if uri == "crecerank://docs/index":
        return {"mimeType": "text/markdown", "text": render_all_tools_markdown()}
    if uri == "crecerank://llms.txt":
        return {"mimeType": "text/plain", "text": llms_txt()}
    if uri == "crecerank://install/cursor":
        import json

        return {"mimeType": "application/json", "text": json.dumps(cursor_mcp_json(), indent=2)}
    if uri == "crecerank://install/claude-code":
        return {"mimeType": "text/plain", "text": claude_code_cli()}
    if uri == "crecerank://install/claude-desktop":
        import json

        return {"mimeType": "application/json", "text": json.dumps(claude_desktop_config(), indent=2)}
    if uri == "crecerank://install/chatgpt":
        return {"mimeType": "text/plain", "text": chatgpt_connector_url()}
    if uri == "crecerank://install/generic":
        import json

        return {"mimeType": "application/json", "text": json.dumps(mcp_discovery_document(), indent=2)}
    prefix = "crecerank://docs/tools/"
    if uri.startswith(prefix):
        name = uri[len(prefix) :]
        t = TOOLS_BY_NAME.get(name)
        if not t:
            raise KeyError(name)
        return {"mimeType": "text/markdown", "text": render_tool_markdown(t)}
    raise KeyError(uri)


PROMPTS = [
    {
        "name": "check_ai_visibility",
        "title": "Check AI visibility",
        "description": "Summarize whether AIs recommend the active brand and which prompts win or lose.",
        "arguments": [],
    },
    {
        "name": "setup_new_brand",
        "title": "Setup a new brand",
        "description": "Walk through URL, country, variations and prompts, then start a scan.",
        "arguments": [
            {"name": "url", "required": True},
            {"name": "country_iso", "required": False},
        ],
    },
    {
        "name": "run_and_wait_scan",
        "title": "Run scan and poll",
        "description": "Start a scan then poll get_scan_status every few seconds until completed or failed. Do not block a single tool call.",
        "arguments": [],
    },
    {
        "name": "explain_sources",
        "title": "Explain cited sources",
        "description": "Read fuentes/sources and explain which domains AI cites vs the brand site.",
        "arguments": [],
    },
    {
        "name": "prioritize_geo_actions",
        "title": "Prioritize GEO actions",
        "description": "Read the GEO playbook and recommend the next three actions.",
        "arguments": [],
    },
    {
        "name": "review_secondary_prompts",
        "title": "Review secondary prompts",
        "description": "Read or run the admin-only secondary prompt analysis, separate from the primary customer scan.",
        "arguments": [],
    },
]


def get_prompt(name: str, arguments: Dict[str, Any] | None = None) -> Dict[str, Any]:
    args = arguments or {}
    url = args.get("url") or "the user's website"
    country = args.get("country_iso") or "their market"
    texts = {
        "check_ai_visibility": (
            "Use crecerank_whoami, crecerank_get_panel (compact), crecerank_get_prompts and "
            "crecerank_get_simple_summary. Explain visibility % and the weakest prompts."
        ),
        "setup_new_brand": (
            f"Help set up {url} in country {country}. Validate the URL, create or setup the brand, "
            "suggest variations/prompts if empty, then start_scan. Poll status; do not wait inside one call."
        ),
        "run_and_wait_scan": (
            "Call crecerank_start_scan then poll crecerank_get_scan_status every 5–10 seconds until "
            "completed or failed. Then fetch the panel."
        ),
        "explain_sources": (
            "Call crecerank_get_sources compact=true and summarize domains that out-cite the brand."
        ),
        "prioritize_geo_actions": (
            "Call crecerank_get_geo_playbook and crecerank_get_geo_recommendations. Pick three high-impact next steps."
        ),
        "review_secondary_prompts": (
            "Call crecerank_whoami. If can_use_secondary_prompts is false, explain that the secondary set "
            "is only on the admin plan and stop. Otherwise call crecerank_get_brand and split prompts by "
            "prompt_set. To read results, pass prompt_set secondary to crecerank_list_scans, "
            "crecerank_get_panel, crecerank_get_prompts, crecerank_get_sources, and crecerank_get_evolution. "
            "To save prompts, call crecerank_update_prompts with every existing prompt id and its prompt_set "
            "so the primary set is kept. To run only the secondary analysis, call crecerank_start_scan with "
            "prompt_set secondary. Poll crecerank_get_scan_status; do not wait inside one call."
        ),
    }
    if name not in texts:
        raise KeyError(name)
    return {
        "description": next(p["description"] for p in PROMPTS if p["name"] == name),
        "messages": [{"role": "user", "content": {"type": "text", "text": texts[name]}}],
    }


def protocol_server_info() -> Dict[str, str]:
    return {"name": "CreceRank", "version": "1.0.0", "websiteUrl": mcp_resource_url()}
