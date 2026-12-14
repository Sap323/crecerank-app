"""Install snippets and discovery JSON for agentic visitors."""
from __future__ import annotations

from typing import Any, Dict

from app.mcp.urls import mcp_issuer, mcp_resource_url, mcp_spa_origin
from app.public_chatgpt_ad_seo import llms_ads_section


def mcp_discovery_document() -> Dict[str, Any]:
    resource = mcp_resource_url()
    iss = mcp_issuer()
    spa = mcp_spa_origin()
    return {
        "name": "CreceRank",
        "description": "AI visibility (GEO) for Latin American brands: measure ChatGPT, Gemini, AI Overviews and Perplexity mentions, then act on sources and GEO playbooks.",
        "mcp_url": resource,
        "transport": "streamable-http",
        "authentication": "oauth2.1",
        "issuer": iss,
        "authorization_server_metadata": f"{iss}/.well-known/oauth-authorization-server",
        "protected_resource_metadata": f"{iss}/.well-known/oauth-protected-resource/mcp",
        "docs": f"{spa}/integrations/mcp/docs",
        "human_landing": f"{spa}/integrations/mcp",
        "agents": f"{spa}/integrations/mcp/agents",
        "privacy": "https://crecerank.com/politicas-de-privacidad/",
        "website": "https://crecerank.com/",
        "scopes": ["mcp.read", "mcp.write", "mcp.destructive", "openid", "email", "offline_access"],
    }


def cursor_mcp_json() -> Dict[str, Any]:
    return {
        "mcpServers": {
            "crecerank": {
                "url": mcp_resource_url(),
            }
        }
    }


def claude_code_cli() -> str:
    return f'claude mcp add --transport http crecerank {mcp_resource_url()}'


def claude_desktop_config() -> Dict[str, Any]:
    return cursor_mcp_json()


def chatgpt_connector_url() -> str:
    return mcp_resource_url()


def llms_txt() -> str:
    d = mcp_discovery_document()
    return "\n".join(
        [
            "# CreceRank",
            "",
            "> CreceRank measures whether AI engines recommend a brand in Latin America (GEO / AI visibility).",
            "",
            "## MCP (agents)",
            f"- Streamable HTTP: {d['mcp_url']}",
            f"- OAuth 2.1 metadata: {d['authorization_server_metadata']}",
            f"- Protected resource: {d['protected_resource_metadata']}",
            f"- Agent setup: {d['agents']}",
            f"- Tool docs: {d['docs']}",
            "",
            "## Humans",
            f"- Product: {d['human_landing']}",
            f"- Marketing site: {d['website']}",
            "- 14-day free trial, no credit card.",
            "",
            "## Auth",
            "Remote clients must complete OAuth (PKCE S256). Users sign in with Google or email as on app.crecerank.com.",
            "Do not put tokens in the MCP URL.",
            "",
            "## Tools",
            "See the tool catalog at the docs URL. Writes require mcp.write. Deletes require mcp.destructive.",
            "",
            llms_ads_section(),
            "",
        ]
    )
