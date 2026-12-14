# Start GEO analysis (`crecerank_start_scan`)

Enqueue a visibility scan for a brand using its saved prompts. Sends those prompts to external answer engines. Returns scan_id immediately, plus secondary_scan_id when the admin plan also has a secondary set. Omit prompt_set to run every set that has included prompts. Pass primary or secondary to run only that set. Trial accounts are limited to one completed owned scan. Then poll get_scan_status.

## When to use
User asks to measure or refresh AI visibility.

## When not to use
Do not start another scan while one is running for the brand. Do not use for billing.

## Auth scope
`mcp.write`

## Equivalent API
POST /dashboard/run

## Side effects
Enqueues LLM queries (cost to CreceRank). Emails the user when finished.

## Annotations
- readOnlyHint: `False` — Changes state and reaches outside the CreceRank workspace.
- destructiveHint: `False` — Adds a scan. It does not delete brands, scans, or members.
- openWorldHint: `True` — Sends the brand's prompts to external answer engines.
- idempotentHint: `False` — Repeating the call may enqueue another job, send another email, or append another record.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "brand_id": {
      "type": "string",
      "description": "Defaults to the active brand if omitted."
    },
    "fast_scan": {
      "type": "boolean",
      "description": "If true, run the fast scan path when the API allows it."
    },
    "prompt_set": {
      "type": "string",
      "enum": [
        "primary",
        "secondary"
      ],
      "description": "Run only this set. Omit to enqueue every set that has included prompts."
    }
  },
  "additionalProperties": false
}
```

## Example arguments
```json
{
  "brand_id": "11111111-1111-1111-1111-111111111111"
}
```

## Example result (illustrative)
```json
{}
```

## Errors
`UNAUTHENTICATED`, `FORBIDDEN`, `PLAN_LIMIT`, `TRIAL_ONE_SCAN`, `NOT_FOUND`, `SCAN_RUNNING`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.

