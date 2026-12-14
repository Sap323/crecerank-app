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

