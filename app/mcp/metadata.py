"""RFC 8414 / RFC 9728 metadata documents for the CreceRank MCP authorization server."""
from __future__ import annotations

from typing import Any, Dict, List

from app.mcp.urls import mcp_issuer, mcp_resource_url, resource_metadata_url_with_path

SCOPES_SUPPORTED: List[str] = [
    "openid",
    "email",
    "offline_access",
    "mcp.read",
    "mcp.write",
    "mcp.destructive",
]


def authorization_server_metadata() -> Dict[str, Any]:
    iss = mcp_issuer()
    return {
        "issuer": iss,
        "authorization_endpoint": f"{iss}/mcp/oauth/authorize",
        "token_endpoint": f"{iss}/mcp/oauth/token",
        "registration_endpoint": f"{iss}/mcp/oauth/register",
        "revocation_endpoint": f"{iss}/mcp/oauth/revoke",
        "userinfo_endpoint": f"{iss}/mcp/oauth/userinfo",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none", "client_secret_post", "client_secret_basic"],
        "revocation_endpoint_auth_methods_supported": ["none", "client_secret_post"],
        "scopes_supported": SCOPES_SUPPORTED,
        "client_id_metadata_document_supported": True,
        "authorization_response_iss_parameter_supported": True,
        "resource_indicators_supported": True,
        "service_documentation": f"{iss}/integrations/mcp/docs",
    }


def protected_resource_metadata() -> Dict[str, Any]:
    resource = mcp_resource_url()
    iss = mcp_issuer()
    return {
        "resource": resource,
        "authorization_servers": [iss],
        "bearer_methods_supported": ["header"],
        "scopes_supported": SCOPES_SUPPORTED,
        "resource_documentation": f"{iss}/integrations/mcp/docs",
        "resource_name": "CreceRank MCP",
    }


def www_authenticate_value() -> str:
    return (
        f'Bearer realm="CreceRank MCP", '
        f'resource_metadata="{resource_metadata_url_with_path()}", '
        f'scope="mcp.read mcp.write"'
    )


def openai_apps_challenge_token() -> str:
    import os

    return (os.getenv("OPENAI_APPS_CHALLENGE_TOKEN") or "").strip()


def well_known_pairs() -> List[tuple[str, Dict[str, Any]]]:
    """Paths (no host) for tests and routing."""
    return [
        ("/.well-known/oauth-authorization-server", authorization_server_metadata()),
        ("/.well-known/oauth-protected-resource", protected_resource_metadata()),
        ("/.well-known/oauth-protected-resource/mcp", protected_resource_metadata()),
        ("/.well-known/openid-configuration", authorization_server_metadata()),
    ]
