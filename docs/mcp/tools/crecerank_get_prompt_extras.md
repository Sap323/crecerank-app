# Prompt extras (`crecerank_get_prompt_extras`)

Extra analysis for one prompt (citations/snippets used on the prompt detail page).

## When to use
User asks why a prompt ranked a certain way.

## When not to use
Needs a real prompt UUID from get_prompts or get_brand.

## Auth scope
`mcp.read`

## Equivalent API
GET /dashboard/prompts/{id}/extras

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
    "prompt_id": {
      "type": "string"
    },
    "scan_id": {
      "type": "string",
      "description": "Scan UUID. Omit to use the latest completed or running scan as the API does."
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
  "required": [
    "prompt_id"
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

