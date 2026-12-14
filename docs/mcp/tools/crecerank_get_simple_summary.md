# Simple visibility summary (`crecerank_get_simple_summary`)

Short natural-language summary of the scan (cached). Optional regenerate flag matches the API. prompt_set selects which analysis to summarize when scan_id is omitted.

## When to use
User wants a paragraph, not tables.

## When not to use
Not a replacement for get_panel metrics.

## Auth scope
`mcp.read`

## Equivalent API
GET /dashboard/simple-summary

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
    "scan_id": {
      "type": "string",
      "description": "Scan UUID. Omit to use the latest completed or running scan as the API does."
    },
    "regenerate": {
      "type": "boolean"
    },
    "lang": {
      "type": "string",
      "description": "es or en"
    },
    "prompt_set": {
      "type": "string",
      "enum": [
        "primary",
        "secondary"
      ],
      "description": "Analysis set. primary is the customer scan. secondary is a separate admin-plan scan. Omit on reads to use primary. Non-admin accounts are treated as primary."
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

