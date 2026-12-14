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

