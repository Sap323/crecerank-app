# CreceRank remote MCP — scope (verify before implementation)

Status: **approved and implemented**. Human store submission (OpenAI / Anthropic portals) remains ops.

This document is the implementation contract for a remote MCP server with feature parity to the existing FastAPI product API, plus store-ready auth, docs, management, analytics, logs, marketing landings, and tests.

## Decisions already confirmed

| Topic | Decision |
| --- | --- |
| Sequence | Scope first; wait for approval; then implement the full document |
| Surfaces | Remote MCP is new. Existing in-browser WebMCP stays as a separate in-app agent surface |
| Hosting | Same FastAPI process / Render web service (`/mcp` + OAuth + well-known routes) |
| Auth | First-party OAuth 2.1 closest to the current login stack (session cookie + JWT Bearer + Google + email/password via Authlib + python-jose) |
| Tool catalog | Full user-facing product API parity, with store-safe exclusions below |
| Access | Same as the product API: any user with active access (trial still valid, or paid / equipo / admin) |
| Marketing | Public SPA pages on `app.crecerank.com` **and** locale strings + WordPress-ready copy pack for `crecerank.com` |
| Exclusions | No admin, Polar checkout/subscribe, delete-account, impersonation, or cron tools. Keep delete brand/scan as destructive tools |

WebMCP (`frontend/src/webmcp/*`) is **not** replaced, unified, or used as the remote protocol implementation. It remains Chrome `navigator.modelContext` only.

---

## 1. What exists today (baseline)

CreceRank does **not** currently ship a public developer API, API-key dashboard, or customer-facing API logs. “Parity with the existing API” means the FastAPI routes the SPA already uses:

- Auth: Google OAuth client (Authlib) + email magic-link signup + password login; session cookie first, JWT Bearer fallback (`typ=crecerank_access`)
- Product: `/setup/*`, `/dashboard/*`, `/billing/*` (read), brand-share
- Admin/internal: `/admin/*`, `/internal/cron/*` — **out of MCP**
- Audit: `audit_events` + Admin Registro / Actividad
- Marketing: WordPress `crecerank.com` (copy in `website/locales`), public ChatGPT Ads gallery at `/public/chatgpt-ads`, SPA login/register at `/`

The remote MCP server must call the **same service-layer functions** those routes use (plan limits, brand access, scan enqueue, panel cache). It must not HTTP-loopback to itself and must not auto-convert OpenAPI 1:1. Store review and agent quality both fail when every REST path becomes a tool.

---

## 2. Protocol and store-review constraints (research)

Implementation targets MCP spec **2026-07-28** (Streamable HTTP) plus OpenAI Plugins Directory and Anthropic Connectors Directory rules as of August 2026.

### Transport

- Single **universal** HTTPS URL: `https://app.crecerank.com/mcp` (no per-tenant template URL)
- Streamable HTTP only (SSE optional later; not required for submission)
- No custom MCP Apps UI in v1 (avoids OpenAI CSP/screenshot and Anthropic carousel requirements)

### OAuth (mandatory for authenticated remote servers)

| Requirement | How we meet it |
| --- | --- |
| OAuth 2.1 + PKCE **S256** | First-party authorization server; advertise `code_challenge_methods_supported: ["S256"]` |
| RFC 9728 protected resource metadata | `/.well-known/oauth-protected-resource` **and** `/.well-known/oauth-protected-resource/mcp` (`resource` must equal the MCP URL **including path**) |
| RFC 8414 authorization server metadata | `/.well-known/oauth-authorization-server` |
| Unauthenticated MCP calls | **401** with `WWW-Authenticate: Bearer resource_metadata="…"` (not 200, not a tool error) |
| Client identity | Support **both** CIMD and DCR. Advertise `client_id_metadata_document_supported: true` **and** `token_endpoint_auth_methods_supported` including `"none"` so Claude prefers CIMD (DCR floods `/register`) |
| Resource indicators (RFC 8707) | Require `resource` on authorize/token; bind JWT `aud` to the MCP resource URL |
| Refresh | `offline_access` in `scopes_supported`; rotate refresh tokens for public clients; `invalid_grant` when expired |
| Token endpoint | `application/x-www-form-urlencoded` only (Claude sends this; JSON-only parsers → 415) |
| DCR `/register` | `application/json` (RFC 7591) |
| Redirect URIs | Exact match for web clients. **Port-agnostic** loopback for `http://127.0.0.1/callback` and `http://localhost/callback` (Claude Code / Cursor). Register `https://claude.ai/api/mcp/auth_callback` and OpenAI ChatGPT callback hosts via DCR/CIMD, not a hardcoded allowlist of third-party domains |
| Consent UX | Show **redirect hostname** clearly; extra warning when only loopback redirects |
| OpenAI workspace domain restrictions | UserInfo endpoint + `openid`/`email` scopes; `email` and `email_verified: true` |
| Latency | Discovery/register/token < 10s; refresh < 30s (Claude timeouts) |
| No tokens in query strings | Spec + Anthropic rejection reason |
| CORS | MCP and OAuth discovery must work from ChatGPT/Claude origins without breaking existing SPA CORS |

**Do not** use FastMCP `OAuthProxy` to Google. That would drop email/password users, skip our consent design, and fail CIMD/DCR/resource-indicator requirements. Google OAuth stays what it is today: **identity for humans on the login/consent pages**, not the MCP client protocol.

### Tool metadata (both stores)

Every tool **must** include:

- `name` (`crecerank_*`, snake_case, stable)
- `title` (human, ≤ ~60 chars; Anthropic rejects missing titles)
- `description` (what it does, when to use it, when **not** to use it)
- `inputSchema` (JSON Schema, `additionalProperties: false`)
- `outputSchema` where it helps reviewers/models
- Annotations with **explicit booleans** (do not rely on spec defaults):
  - `readOnlyHint`
  - `destructiveHint`
  - `openWorldHint` (OpenAI requires it)
  - `idempotentHint` (set even if OpenAI marks it optional)
- A stored **justification string** per annotation for OpenAI’s submission form

Annotation policy for this catalog:

- Reads: `readOnlyHint=true`, `destructiveHint=false`, `idempotentHint=true`, `openWorldHint=false` (closed CreceRank account domain)
- Additive writes (create brand, start scan, append prompts, notes): `readOnlyHint=false`, `destructiveHint=false`, `openWorldHint=false`
- Deletes (brand, scan, revoke member): `readOnlyHint=false`, `destructiveHint=true`, `idempotentHint=true`
- `start_scan` is **not** open-world: it queries third-party LLMs **inside our backend**, it does not post to the public internet as the user. `openWorldHint=false`

### OpenAI Plugins Directory extras

- Verified business identity + Apps Management write (ops, not code)
- Domain verification token at `/.well-known/openai-apps-challenge` (env-driven; empty 404 until set)
- 5 positive + 3 negative test cases in the submission pack
- Starter prompts
- Privacy, terms, support, website URLs
- Demo account: email/password, **no MFA**, seeded brand + completed scan
- Tool responses must not leak secrets, raw Cloro payloads, impersonation tokens, or undisclosed PII
- Category: marketing / SEO / analytics (final tag chosen to match portal taxonomy)
- LATAM availability; listing copy in **English** for the directory, product UI still ES/EN

### Anthropic Connectors Directory extras

- Team/Enterprise org + Directory permission (ops)
- Streamable HTTP, OAuth DCR **or** CIMD
- Privacy policy + public docs URL
- Test credentials for a populated account
- Categories + 55-char tagline + 100-char name + 2000-char description
- Confirm first-party API (our own), no PHI, no sponsored content in tool output
- Allowed link URIs only if we later add `ui/open-link` (v1: none)

### Deliberate non-goals for v1 review

- MCP Apps / ChatGPT widget UI
- Per-tenant MCP URLs
- API keys in headers as the primary user flow (optional later; Anthropic `static_headers` is beta)
- Auto-generated OpenAPI→MCP tool dump

---

## 3. Authentication design (closest to current stack)

### Identity vs client protocol

```
MCP client (Claude / ChatGPT / Cursor)
    → OAuth 2.1 (CreceRank AS) + PKCE
    → user logs in with existing CreceRank methods
        (Google OAuth client OR email/password)
    → consent page
    → access token (JWT typ=crecerank_mcp, aud=MCP resource)
    → Bearer on POST /mcp
```

Existing `typ=crecerank_access` SPA JWTs are **rejected** on `/mcp`. MCP tokens are **rejected** on `/setup` and `/dashboard`. Same `SECRET_KEY`, different `typ` + `aud`.

### Scopes

| Scope | Tools |
| --- | --- |
| `openid` `email` | UserInfo / ID token for workspace domain restrictions |
| `offline_access` | Refresh token |
| `mcp.read` | All read tools |
| `mcp.write` | Additive mutations (setup, scan run/append, notes, invites, GA4 select/disconnect) |
| `mcp.destructive` | Delete brand, delete scan, revoke member |

Default consent grants `mcp.read mcp.write openid email offline_access`. `mcp.destructive` is a **separate checkbox** default-off.

### Consent and login pages

Server-rendered or SPA routes under `/mcp/oauth/*`, visual clone of `Login.jsx` / registration:

- Full-page `bg-crece-bg`, two-column on `lg`
- `BrandLogo`, headline, `crece-card`, mint primary / Google secondary, `OrDivider`, `LoginSidePanel`
- Same input and button class names as login
- i18n ES/EN
- Unauthenticated authorize → login (Google + email) with `return_to` the authorize URL
- Authenticated → consent: client display name, **redirect host**, scopes, brand/account email, Allow / Deny
- Inactive trial → same paywall message as the API (`/pagos`), not a cryptic OAuth error
- Native app login path is irrelevant here (MCP is browser OAuth)

### Persistence (Alembic `054` after `053_chatgpt_ad_creative_category`)

- `mcp_oauth_clients` — DCR and CIMD cache (client_id, redirect_uris, token_endpoint_auth_method, client_name, created_at)
- `mcp_authorization_codes` — one-time, PKCE challenge, resource, user_id, scopes, expires
- `mcp_refresh_tokens` — hashed, rotated, family id
- `mcp_access_audit` — tool-call log (see §7)
- Reuse `oauth_state_cache` only for **Google** login during the MCP consent login step, not for MCP client state

Rate-limit DCR (`POST /register`) per IP.

---

## 4. Tool catalog (API parity, curated)

Each tool wraps existing route/service logic. Shared-brand guests get the same read/write gates as the SPA. Admin-only fields (visibility override, analysis-provider editor) stay **admin-only** even if the user is connected via MCP.

### 4.1 Account and brands

| Tool | API equivalent | Annotations |
| --- | --- | --- |
| `crecerank_whoami` | `GET /auth/me` (safe subset) | read |
| `crecerank_list_brands` | `GET /setup/brands` | read |
| `crecerank_get_brand` | `GET /setup/brand` | read |
| `crecerank_set_active_brand` | `PUT /setup/active-brand` | write |
| `crecerank_create_brand` | `POST /setup/brands` | write |
| `crecerank_setup_brand` | `POST /setup/brand` + variations/prompts/suggest | write |
| `crecerank_validate_brand_url` | `POST /setup/validate-brand-url` | read |
| `crecerank_url_brand_hints` | `POST /setup/url-brand-hints` | read |
| `crecerank_suggest_setup` | `POST /setup/suggest`, `POST /setup/suggest-prompt` | read (returns suggestions; does not persist) |
| `crecerank_update_variations` | `PUT /setup/brand/{id}/variations` | write |
| `crecerank_update_prompts` | `PUT /setup/brand/{id}/prompts` | write |
| `crecerank_list_deleted_prompts` | `GET /setup/brand/{id}/prompts/deleted` | read |
| `crecerank_patch_official_name` | `PATCH /setup/brands/{id}/official-name` | write |
| `crecerank_list_countries` | `GET /setup/countries` | read |
| `crecerank_delete_brand` | `DELETE /setup/brands/{id}` | destructive |

### 4.2 Scans

| Tool | API equivalent | Annotations |
| --- | --- | --- |
| `crecerank_get_scan_settings` | `GET /dashboard/scan-settings` | read |
| `crecerank_list_scans` | `GET /dashboard/scans` | read |
| `crecerank_get_scan_status` | `GET /dashboard/scan/{id}`, `GET /dashboard/scan-running` | read |
| `crecerank_start_scan` | `POST /dashboard/run` | write |
| `crecerank_append_prompts` | `POST /dashboard/append-prompt(s)` | write |
| `crecerank_delete_scan` | `DELETE /dashboard/scan/{id}` | destructive |

Admin-plan brands can keep a second analysis (`prompt_set=secondary`) with its own scans. Dashboard read tools and `crecerank_update_prompts`, `crecerank_append_prompts`, and `crecerank_start_scan` accept optional `prompt_set` (`primary` or `secondary`). Omitting it reads the primary set. `crecerank_start_scan` without `prompt_set` still enqueues every set that has included prompts. Non-admin callers are treated as `primary`. `crecerank_whoami.can_use_secondary_prompts` reports the gate.

### 4.3 Results (dashboard)

| Tool | API equivalent | Annotations |
| --- | --- | --- |
| `crecerank_get_panel` | `GET /dashboard/panel` | read |
| `crecerank_get_simple_summary` | `GET /dashboard/simple-summary` | read |
| `crecerank_get_prompts` | `GET /dashboard/prompts` | read |
| `crecerank_get_prompt_extras` | `GET /dashboard/prompts/{id}/extras` | read |
| `crecerank_get_prompt_visibility_history` | `GET /dashboard/prompt-visibility-history` | read |
| `crecerank_get_evolution` | `GET /dashboard/evolution` | read |
| `crecerank_get_sources` | `GET /dashboard/sources` | read |
| `crecerank_get_domain_relevance_history` | `GET /dashboard/domain-relevance-history` | read |
| `crecerank_save_visibility_note` | `PUT /dashboard/visibility-note` | write |

### 4.4 GEO actionables / playbook

| Tool | API equivalent | Annotations |
| --- | --- | --- |
| `crecerank_get_geo_recommendations` | `GET /dashboard/geo-recommendations` | read |
| `crecerank_get_geo_playbook` | `GET /dashboard/geo-playbook` | read |
| `crecerank_get_playbook_content_brief` | `GET /dashboard/playbook-content-brief` | read |
| `crecerank_get_playbook_reddit_thread` | `GET /dashboard/playbook-reddit-thread` | read |
| `crecerank_save_geo_actionable_done` | `PUT /dashboard/geo-actionable-done` | write |
| `crecerank_save_geo_actionable_note` | `PUT /dashboard/geo-actionable-note` | write |

### 4.5 Collaboration

| Tool | API equivalent | Annotations |
| --- | --- | --- |
| `crecerank_list_brand_members` | `GET /setup/brands/{id}/members` | read |
| `crecerank_create_share_invite` | `POST /setup/brands/{id}/share-invites` | write |
| `crecerank_revoke_brand_member` | `DELETE /setup/brands/{id}/members/{user}` | destructive |
| `crecerank_get_share_log` | `GET /setup/profile-brand-share-log` | read |

Accept-invite stays a **browser** flow (`/invitacion-marca`). MCP does not consume invite tokens (phishing / confused-deputy risk).

### 4.6 GA4 (connected property only)

| Tool | API equivalent | Annotations |
| --- | --- | --- |
| `crecerank_get_ga4_summary` | `GET /dashboard/ga4/summary` | read |
| `crecerank_list_ga4_properties` | `GET /dashboard/ga4/property-options` | read |
| `crecerank_select_ga4_property` | `POST /dashboard/ga4/select-property` | write |
| `crecerank_disconnect_ga4` | `POST /dashboard/ga4/disconnect` | write |

**No** `ga4/oauth/start` tool. Connecting Google Analytics remains a browser action; tools describe that in errors.

### 4.7 Billing (read only)

| Tool | API equivalent | Annotations |
| --- | --- | --- |
| `crecerank_get_subscription` | `GET /billing/subscription` | read |
| `crecerank_list_invoices` | `GET /billing/invoices` | read |

### 4.8 Explicitly not tools

Admin testing, impersonation, Polar checkout/subscribe/cancel/webhook, mock payment method, delete my account, cron, GA4 OAuth start/callback, dashboard visibility override, analysis-provider patch (admin), content-plan admin demo, ChatGPT ad library admin capture.

### 4.9 Response rules (store-safe)

- JSON only; no HTML
- Strip fingerprints, raw Cloro JSON, secrets, internal stack traces
- Cap list sizes (e.g. sources, prompts) with pagination fields (`limit`, `offset`, `next_offset`)
- Errors: stable `code` + user-safe `message` (plan limit, trial one-scan, not owner, not found)
- Long scans: `start_scan` returns `scan_id` + queue state; clients poll `get_scan_status` (do not block 10+ minutes on the MCP stream)

### 4.10 MCP resources and prompts (not just tools)

Resources (read, URI scheme `crecerank://`):

- `crecerank://docs/index` — catalog
- `crecerank://docs/tools/{name}` — full doc block
- `crecerank://install/{cursor,claude-code,claude-desktop,chatgpt,generic}` — copy-paste configs
- `crecerank://llms.txt` — same body as `/llms.txt`

Server prompts (starter workflows for stores + agents):

- `check_ai_visibility`
- `setup_new_brand`
- `run_and_wait_scan` (instructs polling, does not block)
- `explain_sources`
- `prioritize_geo_actions`

---

## 5. Documentation (every tool)

Each tool gets a **self-contained** doc block, same depth as a serious OpenAPI operation:

1. Title, name, summary
2. When to use / when not to use
3. Auth scopes
4. Plan / ownership / trial limits
5. Input schema with examples
6. Output schema with examples
7. Annotation values **and justifications**
8. Error catalog (`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `TRIAL_ONE_SCAN`, `NOT_FOUND`, `VALIDATION`, `SCAN_RUNNING`)
9. Equivalent HTTP route(s)
10. Side effects and idempotency
11. Pagination / payload caps
12. Positive and negative example conversations

Surfaces:

- Public HTML: `/mcp/docs` and `/mcp/docs/{tool}` (SPA, unauthenticated)
- Machine: MCP resources + `/llms.txt` + `/mcp/openapi-tools.json` (catalog dump for Scan Tools / reviewers)
- In-repo: `docs/mcp/tools/{name}.md` generated from the same Python catalog (single source of truth in `app/mcp/catalog.py`)
- WordPress pack points to `/mcp/docs` rather than duplicating 40 pages

Privacy/terms: listing URLs stay `https://crecerank.com/politicas-de-privacidad/` plus existing terms page if present; MCP data-sharing paragraph added to `docs/politica-de-privacidad.md` and locale keys for WP.

---

## 6. Public landings and agent path

### 6.1 Human marketing (`/mcp`)

Unauthenticated SPA page in the login visual language (mint, card, two-column on large screens, BrandLogo, trial CTA). Copy matches current acquisition:

- LATAM GEO / AI visibility (ChatGPT, Gemini, AI Overviews, Perplexity)
- 14-day trial, no credit card
- CTAs: Free trial → `/` signup; Log in; Contact
- What agents can do: measure visibility, run scans, read sources, follow GEO actions
- “Connect in ChatGPT / Claude / Cursor” deep links to `/mcp/agents`

### 6.2 Agentic visitors (`/mcp/agents`)

Designed to be scraped and executed quickly:

- Canonical MCP URL
- OAuth discovery URLs
- One-block configs: Cursor `mcp.json`, Claude Code CLI, Claude Desktop, ChatGPT Developer Mode / connector URL
- Scope list and destructive-scope warning
- Link to tool docs
- JSON twin at `/.well-known/mcp.json` and `/llms.txt`

`/llms.txt` (and `/llms-full.txt` optional) is served by FastAPI **before** SPA fallback, with `text/plain`, noindex optional off (we **want** agents to index this).

### 6.3 WordPress (`crecerank.com`)

This repo cannot publish WordPress. Ship:

- `website/locales/es.json` + `en.json` keys `mcpLanding.*` in the same numbered-string style as `home.*` / `contact.*`
- `docs/wordpress/mcp-landing.html` + `mcp-agents.html` paste-ready sections (nav CTA “MCP / Agents”, hero, 3 steps, trial, agent snippet)
- Suggested slug: `/mcp/` linking to `https://app.crecerank.com/mcp` and `/mcp/agents`

Acquisition scheme alignment: same nav items (Pricing, Blog, Contact, Log in, Free trial), same proof (testimonials / trust strip), same Meta Pixel + PostHog events (`mcp_landing_viewed`, `mcp_agents_viewed`, `mcp_connect_copied`).

### 6.4 SPA routing / static

Update `app/spa_static.py` so these are **not** swallowed as `index.html`:

- `/mcp` HTTP endpoint (Streamable HTTP POST/GET)
- `/.well-known/*`
- `/llms.txt`
- OAuth token/register (POST)

Public **pages** `/mcp/docs`, `/mcp/agents` can be SPA GET (different path prefix, e.g. `/mcp-docs` vs `/mcp` if collision). **Decision in implementation:** protocol lives at `/mcp`; marketing pages at `/integrations/mcp`, `/integrations/mcp/agents`, `/integrations/mcp/docs` to avoid clashing with the Streamable HTTP endpoint. WordPress and llms.txt advertise both the protocol URL and the human URLs.

---

## 7. Management, analytics, and logs (analogous to current API ops)

There is no customer API-key console today. The analogs are audit log + admin activity + request timing + Perfil. MCP gets the same three layers.

### User (Perfil tab `mcp`)

- Server URL + copy
- Connected clients (name, created, last used, scopes)
- Revoke client / revoke all sessions
- Last N tool calls (tool, status, latency, time) from `mcp_access_audit`
- Link to docs and `/integrations/mcp/agents`

### Admin

- Audit actions: `mcp.oauth.consent`, `mcp.oauth.revoke`, `mcp.tool.*`
- New **Admin → MCP** view next to Actividad: volume by tool, error rate, p95 latency, top clients, link into user
- Admin KPIs: connected MCP users, calls 24h
- Reuse `record_audit_event`; category `mcp`

### Platform

- Extend request timing middleware prefixes with `/mcp`, `/oauth` MCP paths
- PostHog: `mcp_oauth_authorized`, `mcp_tool_called` (tool name, read/write, error code) — no prompt text / PII in event props
- Sanitize audit `detail` via existing `sanitize_detail`
- Retention: tool-call rows 90 days (documented); OAuth codes short-lived

---

## 8. Tests (parity with API-route tests + protocol)

Mirror `tests/test_public_chatgpt_ads.py` (TestClient + monkeypatch) and `tests/test_oauth_redirect_base.py`.

| File | What |
| --- | --- |
| `tests/test_mcp_oauth_metadata.py` | 9728 + 8414 JSON shape, path-aware PRM, PKCE S256 advertised, CIMD flags |
| `tests/test_mcp_oauth_flow.py` | DCR register, authorize+PKCE, token, refresh rotation, `invalid_grant`, resource/aud bind, SPA JWT rejected, MCP JWT rejected on `/setup` |
| `tests/test_mcp_oauth_cimd.py` | Fetch mock CIMD, self-referential client_id, loopback port-agnostic redirects, localhost warning flag |
| `tests/test_mcp_unauthorized.py` | `POST /mcp` without token → 401 + `WWW-Authenticate` |
| `tests/test_mcp_protocol.py` | initialize, `tools/list` (every tool has title + four hints), resources/list |
| `tests/test_mcp_tools_brands.py` etc. | Per-domain: happy path, 401, plan limit, shared-brand gate, trial one-scan |
| `tests/test_mcp_catalog.py` | Catalog size = implemented tools; every tool has doc block + annotation justifications; no excluded routes |
| `tests/test_mcp_spa_static.py` | well-known and `/mcp` not served as SPA HTML |
| Frontend | Consent page layout smoke; Perfil MCP tab; public landing + agents page; i18n keys |

Store pack (not CI, but in `docs/mcp/store/`): 5 positive + 3 negative cases, demo-account seed script, listing copy EN.

---

## 9. Implementation architecture

```
app/mcp/
  catalog.py          # single source: tools, schemas, docs, annotations
  server.py           # Streamable HTTP app, auth dependency
  context.py          # user, brand, scopes from MCP token
  sanitize.py         # outbound JSON
  audit.py            # mcp_access_audit + record_audit_event
  oauth/
    routes.py         # authorize, token, register, revoke, userinfo, well-known
    models.py
    tokens.py         # JWT typ=crecerank_mcp
    pkce.py
    cimd.py
    consent.py        # HTML/SPA helpers
  tools/
    account.py brands.py setup.py scans.py panel.py
    sources.py geo.py share.py ga4.py billing.py
  resources.py
  prompts.py
```

Dependencies:

- Official Python MCP SDK (`mcp`) for Streamable HTTP
- Authlib **authorization server** APIs (already in `requirements.txt` as the Google **client**; extend usage, do not add a second OAuth stack)
- No FastMCP in v1 (CORS/well-known conflicts with current `CORSMiddleware` + SPA mount)

`app/main.py`: include MCP OAuth router at root; mount MCP ASGI at `/mcp`; merge lifespan with existing migrations/queue resume.

`app/spa_static.py` + `app/security_headers.py`: allow well-known JSON; do not frame-deny OAuth authorize HTML needed by browsers (authorize is first-party navigation, not iframe).

Env:

- `MCP_RESOURCE_URL` (default `{APP_URL}/mcp`)
- `MCP_ISSUER` (default APP_URL origin)
- `OPENAI_APPS_CHALLENGE_TOKEN` (optional)
- Demo user seed only in non-prod or explicit `MCP_DEMO_SEED=1`

---

## 10. i18n and copy

- SPA: `frontend/src/i18n/locales/{es,en}.json` keys under `mcpLanding`, `mcpAgents`, `mcpDocs`, `mcpConsent`, `perfil.mcp`
- WP: `website/locales/{es,en}.json` `mcpLanding.*`
- Directory listings: English in `docs/mcp/store/openai.md` and `anthropic.md`
- Consent pages follow login: Spanish default, `I18nContext` for EN

---

## 11. Privacy / legal deltas

Update privacy doc: MCP clients (ChatGPT, Claude, Cursor, others the user connects) receive tool outputs the user authorizes; we do not train on that; revoke in Perfil; scopes listed. No change to Google Limited Use (GA4 remains browser OAuth).

---

## 12. Rollout

1. Schema + OAuth + empty catalog (`whoami`) behind `MCP_ENABLED=1` (on in prod when ready)
2. Read tools
3. Write tools
4. Destructive tools
5. Landings + llms.txt + WP pack
6. Perfil + admin
7. Tests green
8. Seed demo account
9. Store packets (submission itself is manual)

---

## 13. Success criteria

- Claude / Cursor can Connect with OAuth (CIMD or DCR) against staging/prod URL
- Unauthenticated `/mcp` returns 401 + resource_metadata
- `tools/list` includes title + readOnly/destructive/openWorld/idempotent on every tool
- Every user-facing setup/dashboard capability in §4 is callable under the same plan limits as the SPA
- Excluded capabilities in §4.8 are absent
- Public `/integrations/mcp/agents` has copy-paste configs that work
- Perfil can revoke a client and subsequent calls 401
- Admin sees MCP audit traffic
- Test suite covers OAuth, protocol, and tool gates analogously to existing API tests

---

## 14. Out of scope (v1)

- Replacing WebMCP
- MCP Apps UI / ChatGPT widgets
- Billing mutations
- Admin MCP tools
- Per-org MCP URLs
- Publishing the WordPress page (copy pack only)
- Actually submitting to OpenAI/Anthropic (prepare pack + challenge endpoint; human submits)
- Enterprise Managed Auth (JWT bearer from customer IdP) — document as follow-up
