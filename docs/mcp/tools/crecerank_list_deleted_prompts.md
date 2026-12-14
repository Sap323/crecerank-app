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

