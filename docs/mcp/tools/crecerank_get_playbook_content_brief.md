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

