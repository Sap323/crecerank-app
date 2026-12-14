# CreceRank MCP tools

Remote MCP server for Claude, ChatGPT, Cursor, and other MCP clients.
Canonical URL: see `/llms.txt`. Tools: 47.

# Who am I (`crecerank_whoami`)

Return the authenticated CreceRank user: email, plan, trial status, brand/prompt limits, and whether a completed scan exists. Includes can_use_secondary_prompts (true only on the admin plan). Use before other tools to know plan gates. Does not include admin impersonation fields.

## When to use
Start of a session, or to explain plan/trial limits.

## When not to use
Do not use this to mutate account settings.

## Auth scope
`mcp.read`

## Equivalent API
GET /auth/me (safe subset)

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {},
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{"email":"user@example.com","plan":"profesional","has_any_completed_scan":true}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# List countries (`crecerank_list_countries`)

List ISO country codes and names available for brand tracking (LATAM + ES and others supported by setup).

## When to use
User is creating a brand and needs a country_iso.

## When not to use
Not needed after the brand already has a country.

## Auth scope
`mcp.read`

## Equivalent API
GET /setup/countries

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {},
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# List brands (`crecerank_list_brands`)

List brands the user owns or can access (id, url, country, active flag, shared role). Same payload shape as the SPA brand switcher.

## When to use
Need brand_id before switching, scanning, or reading results.

## When not to use
Do not use for admin user search.

## Auth scope
`mcp.read`

## Equivalent API
GET /setup/brands

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {},
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{"brands":[{"id":"…","url":"https://acme.com","is_active":true}]}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Get active brand (`crecerank_get_brand`)

Return the active brand: URL, country, keywords, name variations, analysis prompts (each with id, text, included_in_scan, and prompt_set), is_admin_plan, and access role.

## When to use
Inspect current setup before running a scan or editing prompts.

## When not to use
If no brand exists, create one first.

## Auth scope
`mcp.read`

## Equivalent API
GET /setup/brand

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {},
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Set active brand (`crecerank_set_active_brand`)

Make another accessible brand the active workspace. Later read/write tools use this brand, matching the SPA.

## When to use
User has multiple brands and asked about a specific one.

## When not to use
Do not pass admin-only brand ids.

## Auth scope
`mcp.write`

## Equivalent API
PUT /setup/active-brand

## Side effects
Updates users.active_brand_id.

## Annotations
- readOnlyHint: `False` — Creates or updates CreceRank data (brand, scan, prompts, notes, or invites).
- destructiveHint: `False` — Additive or reversible within the product; it does not delete brands, scans, or members.
- openWorldHint: `False` — Does not post to the public internet as the user. Third-party LLM queries run inside CreceRank.
- idempotentHint: `True` — Same arguments can be retried without extra side effects.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "brand_id": {
      "type": "string",
      "description": "Brand UUID from crecerank_list_brands."
    }
  },
  "required": [
    "brand_id"
  ],
  "additionalProperties": false
}
```

## Example arguments
```json
{
  "brand_id": "11111111-1111-1111-1111-111111111111"
}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Create brand (`crecerank_create_brand`)

Create a new brand project (URL + country). Trial plans cannot create extra brands (same as POST /setup/brands). Does not switch the active brand unless you call set_active_brand.

## When to use
User wants a new site tracked.

## When not to use
Trial users should use setup_brand on their existing project. Do not create duplicates of the same domain.

## Auth scope
`mcp.write`

## Equivalent API
POST /setup/brands

## Side effects
Inserts a brand row. Counts toward plan brand limit.

## Annotations
- readOnlyHint: `False` — Creates or updates CreceRank data (brand, scan, prompts, notes, or invites).
- destructiveHint: `False` — Additive or reversible within the product; it does not delete brands, scans, or members.
- openWorldHint: `False` — Does not post to the public internet as the user. Third-party LLM queries run inside CreceRank.
- idempotentHint: `False` — Repeating the call may enqueue another job or append another record.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "url": {
      "type": "string",
      "description": "https://example.com"
    },
    "country_iso": {
      "type": "string",
      "description": "ISO-3166 alpha-2, e.g. MX, AR, ES. Default AR."
    },
    "keywords": {
      "type": "array",
      "items": {
        "type": "string"
      },
      "description": "Optional, max 10."
    }
  },
  "required": [
    "url"
  ],
  "additionalProperties": false
}
```

## Example arguments
```json
{
  "url": "https://acme.com",
  "country_iso": "MX"
}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Setup or update brand (`crecerank_setup_brand`)

Create or update the active brand (Paso 1): URL, country, optional keywords. Phone is required for new accounts that do not have one yet. Same domain updates in place; a different domain creates a new brand and activates it, respecting plan limits.

## When to use
Onboarding or changing the tracked site.

## When not to use
Do not use to delete a brand.

## Auth scope
`mcp.write`

## Equivalent API
POST /setup/brand

## Side effects
May create a brand and set it active.

## Annotations
- readOnlyHint: `False` — Creates or updates CreceRank data (brand, scan, prompts, notes, or invites).
- destructiveHint: `False` — Additive or reversible within the product; it does not delete brands, scans, or members.
- openWorldHint: `False` — Does not post to the public internet as the user. Third-party LLM queries run inside CreceRank.
- idempotentHint: `False` — Repeating the call may enqueue another job or append another record.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "url": {
      "type": "string"
    },
    "country_iso": {
      "type": "string"
    },
    "keywords": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "phone": {
      "type": "string"
    },
    "phone_country_iso": {
      "type": "string"
    }
  },
  "required": [
    "url"
  ],
  "additionalProperties": false
}
```

## Example arguments
```json
{
  "url": "https://acme.com",
  "country_iso": "AR"
}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Validate brand URL (`crecerank_validate_brand_url`)

Check whether a URL is allowed as a CreceRank brand site (format and blocklist). Does not create a brand.

## When to use
Before create_brand if the URL looks suspicious.

## When not to use
Not a replacement for create_brand.

## Auth scope
`mcp.read`

## Equivalent API
POST /setup/validate-brand-url

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "url": {
      "type": "string"
    }
  },
  "required": [
    "url"
  ],
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# URL brand hints (`crecerank_url_brand_hints`)

Read the title of a public web page and suggest brand-name variations for that URL. Does not save anything.

## When to use
User pasted a URL and wants name variations.

## When not to use
Does not persist. Use update_variations to save.

## Auth scope
`mcp.read`

## Equivalent API
POST /setup/url-brand-hints

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `True` — Fetches an arbitrary public URL. The destination is not limited to the CreceRank workspace.
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "url": {
      "type": "string"
    },
    "country_iso": {
      "type": "string"
    }
  },
  "required": [
    "url"
  ],
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Suggest and save variations + prompts (`crecerank_suggest_setup`)

Generate name variations and analysis prompts for the active brand from its keywords/URL and SAVE them (same as the setup Suggest button). This is a write.

## When to use
User wants automatic prompts after Paso 1.

## When not to use
If they already curated prompts, prefer update_prompts. Requires edit role.

## Auth scope
`mcp.write`

## Equivalent API
POST /setup/suggest

## Side effects
Replaces variations and prompt rows for the active brand.

## Annotations
- readOnlyHint: `False` — Creates or updates CreceRank data (brand, scan, prompts, notes, or invites).
- destructiveHint: `False` — Additive or reversible within the product; it does not delete brands, scans, or members.
- openWorldHint: `False` — Does not post to the public internet as the user. Third-party LLM queries run inside CreceRank.
- idempotentHint: `False` — Repeating the call may enqueue another job or append another record.

## Input schema
```json
{
  "type": "object",
  "properties": {},
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Suggest and save prompts only (`crecerank_suggest_prompts`)

Replace the active brand's saved analysis prompts with a newly generated set. Keeps existing included_in_scan flags when possible.

## When to use
Refresh prompts without touching variations.

## When not to use
Requires keywords on the brand for good results.

## Auth scope
`mcp.write`

## Equivalent API
POST /setup/suggest-prompt

## Side effects
Overwrites prompt texts on the active brand.

## Annotations
- readOnlyHint: `False` — Replaces data already stored in the CreceRank workspace.
- destructiveHint: `True` — Overwrites the prompt texts already saved on the brand.
- openWorldHint: `False` — Stays inside the user's CreceRank workspace.
- idempotentHint: `False` — A repeat generates a new replacement set.

## Input schema
```json
{
  "type": "object",
  "properties": {},
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Update brand variations (`crecerank_update_variations`)

Replace the mention-detection name variations for a brand. May schedule mention recalculation on past scans.

## When to use
User adds a trade name or typo they want detected.

## When not to use
Viewers cannot edit.

## Auth scope
`mcp.write`

## Equivalent API
PUT /setup/brand/{id}/variations

## Side effects
May recalc mentions asynchronously.

## Annotations
- readOnlyHint: `False` — Replaces data already stored in the CreceRank workspace.
- destructiveHint: `True` — Overwrites the variation list and can recalculate mentions on past scans.
- openWorldHint: `False` — Stays inside the user's CreceRank workspace.
- idempotentHint: `True` — Same arguments can be retried without extra side effects.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "brand_id": {
      "type": "string",
      "description": "Brand UUID from crecerank_list_brands."
    },
    "variations": {
      "type": "array",
      "items": {
        "type": "string"
      }
    }
  },
  "required": [
    "brand_id",
    "variations"
  ],
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Update analysis prompts (`crecerank_update_prompts`)

Replace the brand's analysis prompt list (text, included_in_scan, optional id, optional prompt_set). Enforces plan slot limits and 10–300 character texts. Secondary prompts are stored only on the admin plan.

## When to use
User wants a specific prompt list before scanning, including a secondary admin set.

## When not to use
To add prompts to an existing completed scan, use append_prompts instead. Include every prompt id from get_brand when editing one set, or omitted prompts are removed.

## Auth scope
`mcp.write`

## Equivalent API
PUT /setup/brand/{id}/prompts

## Side effects
Replaces prompt rows.

## Annotations
- readOnlyHint: `False` — Replaces data already stored in the CreceRank workspace.
- destructiveHint: `True` — Overwrites the prompt list already saved on the brand.
- openWorldHint: `False` — Stays inside the user's CreceRank workspace.
- idempotentHint: `True` — Same arguments can be retried without extra side effects.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "brand_id": {
      "type": "string",
      "description": "Brand UUID from crecerank_list_brands."
    },
    "prompts": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "id": {
            "type": "string",
            "description": "Existing prompt id from get_brand. Include it to update in place."
          },
          "text": {
            "type": "string"
          },
          "included_in_scan": {
            "type": "boolean"
          },
          "prompt_set": {
            "type": "string",
            "enum": [
              "primary",
              "secondary"
            ],
            "description": "Which analysis this prompt belongs to. Defaults to primary."
          }
        },
        "required": [
          "text"
        ],
        "additionalProperties": false
      }
    }
  },
  "required": [
    "brand_id",
    "prompts"
  ],
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# List deleted prompts (`crecerank_list_deleted_prompts`)

List soft-deleted analysis prompts for a brand (restore is not exposed via MCP).

## When to use
User asks what prompts were removed.

## When not to use
Cannot restore from MCP.

## Auth scope
`mcp.read`

## Equivalent API
GET /setup/brand/{id}/prompts/deleted

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "brand_id": {
      "type": "string",
      "description": "Brand UUID from crecerank_list_brands."
    }
  },
  "required": [
    "brand_id"
  ],
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Set official brand name (`crecerank_patch_official_name`)

Set the display name used in the dashboard and competitor tables.

## When to use
User wants a canonical name instead of the inferred one.

## When not to use
Empty string clears the override (same as the API).

## Auth scope
`mcp.write`

## Equivalent API
PATCH /setup/brands/{id}/official-name

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `False` — Creates or updates CreceRank data (brand, scan, prompts, notes, or invites).
- destructiveHint: `False` — Additive or reversible within the product; it does not delete brands, scans, or members.
- openWorldHint: `False` — Does not post to the public internet as the user. Third-party LLM queries run inside CreceRank.
- idempotentHint: `True` — Same arguments can be retried without extra side effects.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "brand_id": {
      "type": "string",
      "description": "Brand UUID from crecerank_list_brands."
    },
    "official_name": {
      "type": "string"
    }
  },
  "required": [
    "brand_id"
  ],
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Delete brand (`crecerank_delete_brand`)

Permanently delete a brand the user owns, including its scans. Requires mcp.destructive. Trial plans cannot delete via this path (same as the SPA).

## When to use
User explicitly asks to remove a project forever.

## When not to use
Never infer this. Confirm the URL/id. Shared members cannot delete.

## Auth scope
`mcp.destructive`

## Equivalent API
DELETE /setup/brands/{id}

## Side effects
Irreversible delete of brand data.

## Annotations
- readOnlyHint: `False` — Deletes user data.
- destructiveHint: `True` — Removes a brand, scan, or collaborator. Not undoable from MCP.
- openWorldHint: `False` — Closed CreceRank workspace only.
- idempotentHint: `True` — Deleting an already-missing resource is a no-op or a not-found error.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "brand_id": {
      "type": "string",
      "description": "Brand UUID from crecerank_list_brands."
    }
  },
  "required": [
    "brand_id"
  ],
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `NOT_FOUND`, `SCOPE_DENIED`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Get scan settings (`crecerank_get_scan_settings`)

Return plan prompt-slot limits used when running an analysis.

## When to use
Before start_scan, to explain how many prompts will run.

## When not to use
Does not start a scan.

## Auth scope
`mcp.read`

## Equivalent API
GET /dashboard/scan-settings

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {},
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# List scans (`crecerank_list_scans`)

List analyses for the active brand (id, dates, status, visibility, prompt_set). Defaults to the primary set.

## When to use
Pick a scan_id for panel/sources/history. Pass prompt_set secondary to list the admin set.

## When not to use
Does not include other users' brands.

## Auth scope
`mcp.read`

## Equivalent API
GET /dashboard/scans

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "prompt_set": {
      "type": "string",
      "enum": [
        "primary",
        "secondary"
      ],
      "description": "Analysis set. primary is the customer scan. secondary is a separate admin-plan scan. Omit on reads to use primary. Non-admin accounts are treated as primary."
    }
  },
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Get scan status (`crecerank_get_scan_status`)

Status of a specific scan_id, or the currently running scan if scan_id is omitted (queued/running/completed/failed plus progress fields). A specific scan includes its prompt_set.

## When to use
After start_scan. Poll; do not block.

## When not to use
Do not busy-loop faster than ~5s.

## Auth scope
`mcp.read`

## Equivalent API
GET /dashboard/scan/{id} and GET /dashboard/scan-running

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "scan_id": {
      "type": "string",
      "description": "Scan UUID. Omit to use the latest completed or running scan as the API does."
    }
  },
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Start GEO analysis (`crecerank_start_scan`)

Enqueue a visibility scan for a brand using its saved prompts. Sends those prompts to external answer engines. Returns scan_id immediately, plus secondary_scan_id when the admin plan also has a secondary set. Omit prompt_set to run every set that has included prompts. Pass primary or secondary to run only that set. Trial accounts are limited to one completed owned scan. Then poll get_scan_status.

## When to use
User asks to measure or refresh AI visibility.

## When not to use
Do not start another scan while one is running for the brand. Do not use for billing.

## Auth scope
`mcp.write`

## Equivalent API
POST /dashboard/run

## Side effects
Enqueues LLM queries (cost to CreceRank). Emails the user when finished.

## Annotations
- readOnlyHint: `False` — Changes state and reaches outside the CreceRank workspace.
- destructiveHint: `False` — Adds a scan. It does not delete brands, scans, or members.
- openWorldHint: `True` — Sends the brand's prompts to external answer engines.
- idempotentHint: `False` — Repeating the call may enqueue another job, send another email, or append another record.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "brand_id": {
      "type": "string",
      "description": "Defaults to the active brand if omitted."
    },
    "fast_scan": {
      "type": "boolean",
      "description": "If true, run the fast scan path when the API allows it."
    },
    "prompt_set": {
      "type": "string",
      "enum": [
        "primary",
        "secondary"
      ],
      "description": "Run only this set. Omit to enqueue every set that has included prompts."
    }
  },
  "additionalProperties": false
}
```

## Example arguments
```json
{
  "brand_id": "11111111-1111-1111-1111-111111111111"
}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `TRIAL_ONE_SCAN`, `NOT_FOUND`, `SCAN_RUNNING`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Append prompts to last scan (`crecerank_append_prompts`)

Add one or more prompts to the last completed scan of the active brand and analyze only those prompts. Sends only the new prompts to external answer engines. 10–300 characters each, max 50 per call. prompt_set chooses primary (default) or the admin secondary set.

## When to use
User wants extra questions without a full rescan.

## When not to use
If they want to replace the whole set, use update_prompts + start_scan.

## Auth scope
`mcp.write`

## Equivalent API
POST /dashboard/append-prompt and POST /dashboard/append-prompts

## Side effects
Creates/fills prompt slots and starts a background merge job.

## Annotations
- readOnlyHint: `False` — Changes state and reaches outside the CreceRank workspace.
- destructiveHint: `False` — Adds prompts to an existing scan. It does not delete or replace the scan.
- openWorldHint: `True` — Sends the new prompts to external answer engines.
- idempotentHint: `False` — Repeating the call may enqueue another job, send another email, or append another record.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "prompts": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "prompt_set": {
      "type": "string",
      "enum": [
        "primary",
        "secondary"
      ],
      "description": "Analysis set. primary is the customer scan. secondary is a separate admin-plan scan. Omit on reads to use primary. Non-admin accounts are treated as primary."
    }
  },
  "required": [
    "prompts"
  ],
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Delete scan (`crecerank_delete_scan`)

Delete a completed scan. Cannot delete queued/running scans. Requires mcp.destructive.

## When to use
User explicitly wants that analysis removed from history.

## When not to use
Never while status is queued or running.

## Auth scope
`mcp.destructive`

## Equivalent API
DELETE /dashboard/scan/{id}

## Side effects
Deletes scan results for that id.

## Annotations
- readOnlyHint: `False` — Deletes user data.
- destructiveHint: `True` — Removes a brand, scan, or collaborator. Not undoable from MCP.
- openWorldHint: `False` — Closed CreceRank workspace only.
- idempotentHint: `True` — Deleting an already-missing resource is a no-op or a not-found error.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "scan_id": {
      "type": "string"
    }
  },
  "required": [
    "scan_id"
  ],
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `NOT_FOUND`, `VALIDATION`, `SCOPE_DENIED`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Dashboard panel (`crecerank_get_panel`)

Core visibility dashboard for a scan: % visibility, change vs previous, prompt breakdown, competitors summary. Default compact=true to keep context small. Pass prompt_set secondary to read the admin analysis.

## When to use
Explain how visible the brand is in AI answers.

## When not to use
Requires a completed scan.

## Auth scope
`mcp.read`

## Equivalent API
GET /dashboard/panel

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "scan_id": {
      "type": "string",
      "description": "Scan UUID. Omit to use the latest completed or running scan as the API does."
    },
    "compact": {
      "type": "boolean",
      "description": "If true (default), return a size-capped payload safe for LLM context."
    },
    "prompt_set": {
      "type": "string",
      "enum": [
        "primary",
        "secondary"
      ],
      "description": "Analysis set. primary is the customer scan. secondary is a separate admin-plan scan. Omit on reads to use primary. Non-admin accounts are treated as primary."
    }
  },
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Simple visibility summary (`crecerank_get_simple_summary`)

Short natural-language summary of the scan (cached). Optional regenerate flag matches the API. prompt_set selects which analysis to summarize when scan_id is omitted.

## When to use
User wants a paragraph, not tables.

## When not to use
Not a replacement for get_panel metrics.

## Auth scope
`mcp.read`

## Equivalent API
GET /dashboard/simple-summary

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "scan_id": {
      "type": "string",
      "description": "Scan UUID. Omit to use the latest completed or running scan as the API does."
    },
    "regenerate": {
      "type": "boolean"
    },
    "lang": {
      "type": "string",
      "description": "es or en"
    },
    "prompt_set": {
      "type": "string",
      "enum": [
        "primary",
        "secondary"
      ],
      "description": "Analysis set. primary is the customer scan. secondary is a separate admin-plan scan. Omit on reads to use primary. Non-admin accounts are treated as primary."
    }
  },
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Prompt results (`crecerank_get_prompts`)

Per-prompt visibility and position for a scan. Pass prompt_set secondary for the admin analysis.

## When to use
Drill into which questions mention the brand.

## When not to use
Use get_prompt_extras for citations of one prompt.

## Auth scope
`mcp.read`

## Equivalent API
GET /dashboard/prompts

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "scan_id": {
      "type": "string",
      "description": "Scan UUID. Omit to use the latest completed or running scan as the API does."
    },
    "compact": {
      "type": "boolean",
      "description": "If true (default), return a size-capped payload safe for LLM context."
    },
    "prompt_set": {
      "type": "string",
      "enum": [
        "primary",
        "secondary"
      ],
      "description": "Analysis set. primary is the customer scan. secondary is a separate admin-plan scan. Omit on reads to use primary. Non-admin accounts are treated as primary."
    }
  },
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Prompt extras (`crecerank_get_prompt_extras`)

Extra analysis for one prompt (citations/snippets used on the prompt detail page).

## When to use
User asks why a prompt ranked a certain way.

## When not to use
Needs a real prompt UUID from get_prompts or get_brand.

## Auth scope
`mcp.read`

## Equivalent API
GET /dashboard/prompts/{id}/extras

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "prompt_id": {
      "type": "string"
    },
    "scan_id": {
      "type": "string",
      "description": "Scan UUID. Omit to use the latest completed or running scan as the API does."
    },
    "prompt_set": {
      "type": "string",
      "enum": [
        "primary",
        "secondary"
      ],
      "description": "Analysis set. primary is the customer scan. secondary is a separate admin-plan scan. Omit on reads to use primary. Non-admin accounts are treated as primary."
    }
  },
  "required": [
    "prompt_id"
  ],
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Prompt visibility history (`crecerank_get_prompt_visibility_history`)

Time series of visibility % for one prompt across scans.

## When to use
Trend for a specific question.

## When not to use
Use get_evolution for brand-level history.

## Auth scope
`mcp.read`

## Equivalent API
GET /dashboard/prompt-visibility-history

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "prompt_id": {
      "type": "string"
    },
    "limit": {
      "type": "integer",
      "minimum": 1,
      "maximum": 50
    }
  },
  "required": [
    "prompt_id"
  ],
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Visibility evolution (`crecerank_get_evolution`)

Brand-level visibility over time across scans of one prompt set.

## When to use
User asks if they improved vs last month. Pass prompt_set secondary for the admin set.

## When not to use
Empty if only one scan exists in that set.

## Auth scope
`mcp.read`

## Equivalent API
GET /dashboard/evolution

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "prompt_set": {
      "type": "string",
      "enum": [
        "primary",
        "secondary"
      ],
      "description": "Analysis set. primary is the customer scan. secondary is a separate admin-plan scan. Omit on reads to use primary. Non-admin accounts are treated as primary."
    }
  },
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Cited sources (`crecerank_get_sources`)

Domains and pages cited in AI answers for the scan (Fuentes). compact=true by default. Pass prompt_set secondary for the admin analysis.

## When to use
User asks which sites AI trusts in their category.

## When not to use
Requires a completed scan.

## Auth scope
`mcp.read`

## Equivalent API
GET /dashboard/sources

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "scan_id": {
      "type": "string",
      "description": "Scan UUID. Omit to use the latest completed or running scan as the API does."
    },
    "compact": {
      "type": "boolean",
      "description": "If true (default), return a size-capped payload safe for LLM context."
    },
    "prompt_set": {
      "type": "string",
      "enum": [
        "primary",
        "secondary"
      ],
      "description": "Analysis set. primary is the customer scan. secondary is a separate admin-plan scan. Omit on reads to use primary. Non-admin accounts are treated as primary."
    }
  },
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Domain relevance history (`crecerank_get_domain_relevance_history`)

How often key domains appear across recent scans of one prompt set.

## When to use
Track whether Wikipedia/Reddit/etc. keep being cited.

## When not to use
Not a backlink tool.

## Auth scope
`mcp.read`

## Equivalent API
GET /dashboard/domain-relevance-history

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "max_scans": {
      "type": "integer",
      "minimum": 1,
      "maximum": 20
    },
    "prompt_set": {
      "type": "string",
      "enum": [
        "primary",
        "secondary"
      ],
      "description": "Analysis set. primary is the customer scan. secondary is a separate admin-plan scan. Omit on reads to use primary. Non-admin accounts are treated as primary."
    }
  },
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Save visibility note (`crecerank_save_visibility_note`)

Save the user's note on a scan's visibility (dashboard annotation).

## When to use
User wants to remember why a spike happened.

## When not to use
Not a public comment.

## Auth scope
`mcp.write`

## Equivalent API
PUT /dashboard/visibility-note

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `False` — Creates or updates CreceRank data (brand, scan, prompts, notes, or invites).
- destructiveHint: `False` — Additive or reversible within the product; it does not delete brands, scans, or members.
- openWorldHint: `False` — Does not post to the public internet as the user. Third-party LLM queries run inside CreceRank.
- idempotentHint: `True` — Same arguments can be retried without extra side effects.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "scan_id": {
      "type": "string"
    },
    "text": {
      "type": "string"
    }
  },
  "required": [
    "scan_id",
    "text"
  ],
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# GEO recommendations (`crecerank_get_geo_recommendations`)

Actionable GEO recommendations generated for the scan.

## When to use
User asks what to do to show up more in ChatGPT.

## When not to use
Not a legal/compliance audit.

## Auth scope
`mcp.read`

## Equivalent API
GET /dashboard/geo-recommendations

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {},
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# GEO playbook (`crecerank_get_geo_playbook`)

Structured GEO playbook / checklist for the brand (accionables).

## When to use
Plan a content/GEO program from the latest scan.

## When not to use
Marking items done uses save_geo_actionable_done.

## Auth scope
`mcp.read`

## Equivalent API
GET /dashboard/geo-playbook

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "scan_id": {
      "type": "string",
      "description": "Scan UUID. Omit to use the latest completed or running scan as the API does."
    },
    "compact": {
      "type": "boolean",
      "description": "If true (default), return a size-capped payload safe for LLM context."
    }
  },
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Playbook content brief (`crecerank_get_playbook_content_brief`)

Content brief attached to a playbook item.

## When to use
User wants a draft outline for a recommended article.

## When not to use
Requires a valid playbook item id from get_geo_playbook.

## Auth scope
`mcp.read`

## Equivalent API
GET /dashboard/playbook-content-brief

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "brand_id": {
      "type": "string"
    },
    "task_id": {
      "type": "string"
    },
    "channel": {
      "type": "string"
    },
    "fortnight_id": {
      "type": "string"
    },
    "playbook_slot": {
      "type": "string"
    },
    "fortnight_title": {
      "type": "string"
    },
    "regenerate": {
      "type": "boolean"
    },
    "idea_context": {
      "type": "string"
    }
  },
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Playbook Reddit thread (`crecerank_get_playbook_reddit_thread`)

Reddit thread context for a playbook item (when the API has one).

## When to use
User is working a Reddit GEO action.

## When not to use
May be empty if no thread was attached.

## Auth scope
`mcp.read`

## Equivalent API
GET /dashboard/playbook-reddit-thread

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "brand_id": {
      "type": "string"
    },
    "task_id": {
      "type": "string"
    },
    "idea_context": {
      "type": "string"
    }
  },
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Mark GEO action done (`crecerank_save_geo_actionable_done`)

Toggle a GEO actionable checklist item as done or not done.

## When to use
User completed (or undid) a recommended action.

## When not to use
Does not publish anything externally.

## Auth scope
`mcp.write`

## Equivalent API
PUT /dashboard/geo-actionable-done

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `False` — Creates or updates CreceRank data (brand, scan, prompts, notes, or invites).
- destructiveHint: `False` — Additive or reversible within the product; it does not delete brands, scans, or members.
- openWorldHint: `False` — Does not post to the public internet as the user. Third-party LLM queries run inside CreceRank.
- idempotentHint: `True` — Same arguments can be retried without extra side effects.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "check_id": {
      "type": "string"
    },
    "done": {
      "type": "boolean"
    },
    "brand_id": {
      "type": "string"
    }
  },
  "required": [
    "check_id",
    "done"
  ],
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Save GEO action note (`crecerank_save_geo_actionable_note`)

Save a private note on a GEO actionable item.

## When to use
User wants to remember implementation details.

## When not to use
Not shared with other brands.

## Auth scope
`mcp.write`

## Equivalent API
PUT /dashboard/geo-actionable-note

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `False` — Creates or updates CreceRank data (brand, scan, prompts, notes, or invites).
- destructiveHint: `False` — Additive or reversible within the product; it does not delete brands, scans, or members.
- openWorldHint: `False` — Does not post to the public internet as the user. Third-party LLM queries run inside CreceRank.
- idempotentHint: `True` — Same arguments can be retried without extra side effects.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "check_id": {
      "type": "string"
    },
    "note": {
      "type": "string"
    }
  },
  "required": [
    "check_id",
    "note"
  ],
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# List brand members (`crecerank_list_brand_members`)

List collaborators on a brand the user owns.

## When to use
User asks who has access.

## When not to use
Invite acceptance stays in the browser.

## Auth scope
`mcp.read`

## Equivalent API
GET /setup/brands/{id}/members

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "brand_id": {
      "type": "string",
      "description": "Brand UUID from crecerank_list_brands."
    }
  },
  "required": [
    "brand_id"
  ],
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Create brand share invite (`crecerank_create_share_invite`)

Create an invite link (co_owner or viewer). If notify_email is set, email that person. The email cannot be unsent. Does not accept invites.

## When to use
Owner wants to add a teammate.

## When not to use
Do not try to accept tokens via MCP.

## Auth scope
`mcp.write`

## Equivalent API
POST /setup/brands/{id}/share-invites

## Side effects
Creates a tokenized invite; may send email.

## Annotations
- readOnlyHint: `False` — Changes state and reaches outside the CreceRank workspace.
- destructiveHint: `True` — Sending the invite email cannot be unsent.
- openWorldHint: `True` — Can email an invitee outside the CreceRank workspace.
- idempotentHint: `False` — Repeating the call may enqueue another job, send another email, or append another record.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "brand_id": {
      "type": "string",
      "description": "Brand UUID from crecerank_list_brands."
    },
    "role": {
      "type": "string",
      "enum": [
        "co_owner",
        "viewer"
      ]
    },
    "notify_email": {
      "type": "string"
    }
  },
  "required": [
    "brand_id",
    "role"
  ],
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Revoke brand member (`crecerank_revoke_brand_member`)

Remove a collaborator from a brand. Requires mcp.destructive.

## When to use
Owner explicitly removes access.

## When not to use
Cannot remove the owner.

## Auth scope
`mcp.destructive`

## Equivalent API
DELETE /setup/brands/{id}/members/{user}

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `False` — Deletes user data.
- destructiveHint: `True` — Removes a brand, scan, or collaborator. Not undoable from MCP.
- openWorldHint: `False` — Closed CreceRank workspace only.
- idempotentHint: `True` — Deleting an already-missing resource is a no-op or a not-found error.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "brand_id": {
      "type": "string",
      "description": "Brand UUID from crecerank_list_brands."
    },
    "member_user_id": {
      "type": "string"
    }
  },
  "required": [
    "brand_id",
    "member_user_id"
  ],
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `NOT_FOUND`, `SCOPE_DENIED`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Brand share log (`crecerank_get_share_log`)

Recent brand-share activity for the profile (invites sent/accepted).

## When to use
Audit who was invited.

## When not to use
Not the admin audit log.

## Auth scope
`mcp.read`

## Equivalent API
GET /setup/profile-brand-share-log

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "limit": {
      "type": "integer",
      "minimum": 1,
      "maximum": 100
    }
  },
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# GA4 AI traffic summary (`crecerank_get_ga4_summary`)

Read the Google Analytics 4 summary for the active brand when Analytics is already connected. If it is not connected, returns connected=false. Does not start a Google sign-in.

## When to use
User asks how much traffic comes from AI/ChatGPT.

## When not to use
Cannot start Google OAuth from MCP.

## Auth scope
`mcp.read`

## Equivalent API
GET /dashboard/ga4/summary

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `True` — Reads the connected Google Analytics account, outside the CreceRank workspace.
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "start_date": {
      "type": "string"
    },
    "end_date": {
      "type": "string"
    },
    "days": {
      "type": "integer"
    }
  },
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# List GA4 properties (`crecerank_list_ga4_properties`)

List Google Analytics accounts and properties already connected to the brand.

## When to use
User needs to pick a property_id.

## When not to use
Fails until GA4 is connected in the dashboard.

## Auth scope
`mcp.read`

## Equivalent API
GET /dashboard/ga4/property-options

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `True` — Lists properties from the connected Google Analytics account.
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {},
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Select GA4 property (`crecerank_select_ga4_property`)

Select which GA4 property to use for the active brand.

## When to use
Brand is connected and user chooses a property.

## When not to use
Does not start Google login.

## Auth scope
`mcp.write`

## Equivalent API
POST /dashboard/ga4/select-property

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `False` — Creates or updates CreceRank data (brand, scan, prompts, notes, or invites).
- destructiveHint: `False` — Additive or reversible within the product; it does not delete brands, scans, or members.
- openWorldHint: `False` — Does not post to the public internet as the user. Third-party LLM queries run inside CreceRank.
- idempotentHint: `True` — Same arguments can be retried without extra side effects.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "property_id": {
      "type": "string"
    }
  },
  "required": [
    "property_id"
  ],
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Disconnect GA4 (`crecerank_disconnect_ga4`)

Revoke the Google Analytics connection for the active brand and clear the stored tokens. Does not delete data in Google Analytics.

## When to use
User asks to unlink Analytics.

## When not to use
Does not delete GA4 data in Google.

## Auth scope
`mcp.write`

## Equivalent API
POST /dashboard/ga4/disconnect

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `False` — Changes state and reaches outside the CreceRank workspace.
- destructiveHint: `True` — Revokes Analytics access for the brand. Reconnecting requires the dashboard.
- openWorldHint: `True` — Changes the connection to the user's Google Analytics account.
- idempotentHint: `True` — Same arguments can be retried without extra side effects.

## Input schema
```json
{
  "type": "object",
  "properties": {},
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# Get subscription (`crecerank_get_subscription`)

Read-only plan and trial info. Cannot start Polar checkout.

## When to use
Explain plan limits or trial end date.

## When not to use
Never collect payment details. Send humans to /pagos.

## Auth scope
`mcp.read`

## Equivalent API
GET /billing/subscription

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {},
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---

# List invoices (`crecerank_list_invoices`)

List billing invoices for the account (read-only).

## When to use
User asks for billing history.

## When not to use
No refunds or checkout from MCP.

## Auth scope
`mcp.read`

## Equivalent API
GET /billing/invoices

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches account data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `False` — Operates only on the user's CreceRank workspace (closed domain).
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {},
  "additionalProperties": false
}
```

## Example arguments
```json
{}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `NOT_FOUND`, `VALIDATION`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.


---
