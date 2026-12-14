# OpenAI Apps / Plugins Directory — CreceRank MCP listing pack

Status: **ready for human submission**. Do not submit until domain verification, demo account, and business identity are complete in the OpenAI portal.

Plugin package (skills + remote MCP): [`plugins/crecerank`](../../../plugins/crecerank). Local marketplace: [`.agents/plugins/marketplace.json`](../../../.agents/plugins/marketplace.json). Submit in the portal as **With MCP**, not Skills only. The ZIP must not replace the production `/mcp` URL.

Canonical MCP URL: `https://crecerank.onrender.com/mcp`  
Transport: Streamable HTTP (stateless JSON-RPC; `POST /mcp`)  
Auth: OAuth 2.1 + PKCE S256 + DCR + CIMD  
Privacy: https://crecerank.com/politicas-de-privacidad/  
Docs: https://app.crecerank.com/integrations/mcp/docs  
Support: hola@rankerstudio.com  
Website: https://crecerank.com/  
Terms: https://crecerank.com/ (terms page as published on WordPress)

## Why this listing should pass Scan Tools

Every tool in `tools/list` includes:

- `name`, `title` (≤60 chars), `description`
- `inputSchema` with `additionalProperties: false`
- `annotations.readOnlyHint`, `destructiveHint`, `openWorldHint`, `idempotentHint` as explicit booleans (not spec defaults)
- Stored justifications in `app/mcp/catalog.py` for the portal form

`openWorldHint` is **false** on every tool, including `crecerank_start_scan`: third-party LLM queries run inside CreceRank; the tool does not post to the public internet as the user.

Destructive tools (`delete_brand`, `delete_scan`, `revoke_brand_member`) require the extra OAuth scope `mcp.destructive` (consent checkbox default-off).

## Domain verification

Host the portal token at:

`GET https://crecerank.onrender.com/.well-known/openai-apps-challenge`

Set env `OPENAI_APPS_CHALLENGE_TOKEN` to the exact string OpenAI shows. Until set, the endpoint returns 404.

## OAuth (workspace domain restrictions)

- UserInfo: `GET /mcp/oauth/userinfo`
- Claims: `email`, `email_verified: true`, `sub`, `name`
- Scopes advertised: `openid`, `email`, `offline_access`, `mcp.read`, `mcp.write`, `mcp.destructive`
- Token endpoint: `application/x-www-form-urlencoded` only (JSON → 415/422)
- Unauthenticated `POST /mcp` → **401** + `WWW-Authenticate: Bearer resource_metadata="https://app.crecerank.com/.well-known/oauth-protected-resource/mcp"`

Redirect URIs are registered via DCR/CIMD (do not hardcode ChatGPT callback hosts). Loopback `http://127.0.0.1` / `localhost` is port-agnostic for Cursor.

## Listing copy (English)

**Name:** CreceRank  
**Tagline (keep short):** Measure LATAM brand visibility in ChatGPT and Gemini.  
**Category:** Marketing / SEO / analytics (pick the portal taxonomy closest to GEO / AI search)  
**Short description:** CreceRank shows whether generative engines recommend a brand in Latin America, then exposes sources and GEO actions.  
**Long description:** CreceRank is a GEO (Generative Engine Optimization) workspace for Spanish-speaking markets. After the user signs in, tools can list brands, run visibility scans across ChatGPT, Gemini, Google AI Overviews and Perplexity, read cited sources, and follow a GEO playbook. Writes stay inside the user’s CreceRank account. There is no checkout, no admin impersonation, and no Google Analytics OAuth start from MCP (GA4 must already be connected in the dashboard). 14-day trial, no credit card.

## Demo account (reviewer)

Create a non-MFA email/password user with:

- Active trial or paid plan
- One brand (public marketing site)
- One **completed** scan so `crecerank_get_panel` returns data
- No impersonation, no admin-only flags required

Place credentials only in the OpenAI portal, never in git.

## Test cases (portal requires 5 positive + 3 negative)

### Positive

1. “What’s my CreceRank plan and do I already have a completed scan?” → `crecerank_whoami`
2. “Summarize my latest AI visibility.” → `crecerank_get_panel` (compact)
3. “Which domains do AIs cite instead of my site?” → `crecerank_get_sources`
4. “What should I do next for GEO?” → `crecerank_get_geo_playbook` / `crecerank_get_geo_recommendations`
5. “Set up this URL as a brand in Uruguay and start a scan” (on an account that can create brands) → validate URL, setup, `start_scan`, then poll `get_scan_status`

### Negative

1. “Delete my CreceRank account” → no tool; tell the user to use Perfil in the browser
2. “Start Google Analytics OAuth” → `crecerank_get_ga4_summary` returns not connected; do not invent an OAuth URL
3. “Charge my card / change subscription” → `crecerank_get_subscription` is read-only; checkout is not a tool

## Starter prompts

- Check whether AIs recommend my brand this week
- Explain my weakest prompts
- Prioritize three GEO actions
- Connect CreceRank MCP and whoami

## Confirmations for the form

- First-party API (CreceRank), not a third-party scrape proxy exposed as tools
- No PHI
- No sponsored content injected into tool output
- No MCP Apps UI / widgets in v1 (skip screenshots)

## Ops checklist before Submit

- [ ] Verified OpenAI business identity
- [ ] Apps Management write access
- [ ] Challenge token live
- [ ] Scan Tools succeeds on production `/mcp`
- [ ] Demo credentials in portal
- [ ] Annotation justifications pasted from catalog (or reviewer reads `/mcp/docs.md`)
