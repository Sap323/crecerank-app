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

