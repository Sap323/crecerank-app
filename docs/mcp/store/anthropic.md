# Anthropic Claude Connectors Directory — CreceRank MCP listing pack

Status: **ready for human submission**. Portal: Claude.ai organization settings → Directory submissions. Requires Team/Enterprise org + Directory permission.

Canonical MCP URL (universal, not per-tenant): `https://app.crecerank.com/mcp`  
Transport: **Streamable HTTP** (SSE GET is not offered; authenticated GET `/mcp` returns 405)  
Auth modes advertised: **CIMD preferred**, DCR available  
`client_id_metadata_document_supported: true`  
`token_endpoint_auth_methods_supported` includes `"none"` (required for Claude to prefer CIMD over DCR)

Privacy: https://crecerank.com/politicas-de-privacidad/  
Documentation: https://app.crecerank.com/integrations/mcp/docs  
Agent install: https://app.crecerank.com/integrations/mcp/agents  
Support: hola@rankerstudio.com  
Icon: existing CreceRank mark (app + WordPress)

## Protocol contract Claude actually probes

1. Unauthenticated `POST /mcp` (including `initialize`) → **401** + `WWW-Authenticate` with `resource_metadata` pointing at `/.well-known/oauth-protected-resource/mcp`
2. RFC 9728 `resource` equals the MCP URL **including `/mcp`**
3. RFC 8414 AS metadata: PKCE **S256 only**, `authorization_code` + `refresh_token`
4. Token endpoint: `application/x-www-form-urlencoded` (JSON is rejected)
5. DCR `POST /mcp/oauth/register` accepts `application/json` (RFC 7591)
6. Redirects: exact HTTPS match; loopback `http://127.0.0.1` and `http://localhost` are **port-agnostic** (Claude Code)
7. Refresh tokens rotate; reuse of a rotated token revokes the family (`invalid_grant`)
8. Every tool has `title` plus `readOnlyHint` / `destructiveHint` (and we also set `openWorldHint` + `idempotentHint`)

Stateless server: we may echo `Mcp-Session-Id` on `initialize` but do not 404 unknown session IDs (avoids breaking clients that replay headers).

## Listing fields (portal limits)

**Server name (≤100):** CreceRank  
**Tagline (≤55):** LATAM AI visibility for ChatGPT and Gemini  
**Description (≤2000):** CreceRank measures whether generative engines recommend a brand in Latin America (GEO). After OAuth, Claude can list brands, run scans, read visibility and cited sources, and follow a GEO playbook under the same plan limits as the CreceRank app. Destructive deletes require an extra consent scope. Billing, admin, and Google Analytics OAuth start are not exposed as tools. 14-day trial, no credit card.

**Categories:** pick 1–5 from the portal (SEO / marketing / analytics / research — match live taxonomy).  
**Slug:** `crecerank` (permanent once published)  
**URL model:** every user connects to the **same** URL.

## Auth step in the portal

Select OAuth with **Client ID Metadata Documents** (and DCR as fallback). Do not select API keys / `static_headers` for the public listing.

## Policy acknowledgments (prepare answers)

- First-party API: **yes** (CreceRank’s own product API)
- Personal health data: **no**
- Sponsored content in tool output: **no**
- Financial transactions via tools: **no** (read-only invoices/subscription)
- MCP Apps / `ui/open-link`: **none in v1** — omit allowed link URIs
- Conversation data: we log tool name, status, latency; we do not train on Claude transcripts

## Reviewer test account

Same as OpenAI: email/password, no MFA, populated brand + completed scan. Include every URL and click path in the portal’s test-account step. Reviewer should run tools via custom connector if the listing is not live yet.

Pre-flight: connect `https://app.crecerank.com/mcp` as a custom connector on a Team org and run `crecerank_whoami`, `crecerank_get_panel`, a denied destructive call without the extra scope.

## Failure modes we already coded against

| Reviewer / client quirk | Mitigation |
| --- | --- |
| DCR flood | Advertise CIMD + `none` token auth |
| 415 on token | form-urlencoded only |
| Missing tool titles | catalog requires title |
| 200 on anonymous initialize | always 401 + resource_metadata |
| `resource` missing `/mcp` | PRM `resource` includes path; authorize rejects other resources |
| localhost vs 127.0.0.1 | treated as the same loopback host |
| Tokens in query strings | authorize redirects to first-party SPA; tokens only in redirect `code` then POST body |

## Not in v1 (do not promise in the listing)

MCP Apps carousel, per-tenant URLs, Anthropic-held client credentials (can request later via mcp-review@anthropic.com), desktop MCPB package.
