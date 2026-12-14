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

