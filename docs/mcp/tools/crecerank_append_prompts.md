# Append prompts to last scan (`crecerank_append_prompts`)

Add one or more prompts to the last completed scan of the active brand and analyze only those prompts. Sends only the new prompts to external answer engines. 10–300 characters each, max 50 per call. prompt_set chooses primary (default) or the admin secondary set.

## When to use
User wants extra questions without a full rescan.

## When not to use
If they want to replace the whole set, use update_prompts + start_scan.

## Auth scope
`mcp.write`

## Equivalent API
POST /dashboard/append-prompt and POST /dashboard/append-prompts

## Side effects
Creates/fills prompt slots and starts a background merge job.

## Annotations
- readOnlyHint: `False` — Changes state and reaches outside the CreceRank workspace.
- destructiveHint: `False` — Adds prompts to an existing scan. It does not delete or replace the scan.
- openWorldHint: `True` — Sends the new prompts to external answer engines.
- idempotentHint: `False` — Repeating the call may enqueue another job, send another email, or append another record.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "prompts": {
      "type": "array",
      "items": {
        "type": "string"
      }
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
    "prompts"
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

