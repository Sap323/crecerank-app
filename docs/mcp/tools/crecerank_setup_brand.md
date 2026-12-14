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

