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

