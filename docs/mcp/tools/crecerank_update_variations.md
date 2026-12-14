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

