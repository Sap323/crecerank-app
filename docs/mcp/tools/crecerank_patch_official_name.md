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

