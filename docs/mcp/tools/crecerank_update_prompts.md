# Update analysis prompts (`crecerank_update_prompts`)

Replace the brand's analysis prompt list (text, included_in_scan, optional id, optional prompt_set). Enforces plan slot limits and 10–300 character texts. Secondary prompts are stored only on the admin plan.

## When to use
User wants a specific prompt list before scanning, including a secondary admin set.

## When not to use
To add prompts to an existing completed scan, use append_prompts instead. Include every prompt id from get_brand when editing one set, or omitted prompts are removed.

## Auth scope
`mcp.write`

## Equivalent API
PUT /setup/brand/{id}/prompts

## Side effects
Replaces prompt rows.

## Annotations
- readOnlyHint: `False` — Replaces data already stored in the CreceRank workspace.
- destructiveHint: `True` — Overwrites the prompt list already saved on the brand.
- openWorldHint: `False` — Stays inside the user's CreceRank workspace.
- idempotentHint: `True` — Same arguments can be retried without extra side effects.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "brand_id": {
      "type": "string",
      "description": "Brand UUID from crecerank_list_brands."
    },
    "prompts": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "id": {
            "type": "string",
            "description": "Existing prompt id from get_brand. Include it to update in place."
          },
          "text": {
            "type": "string"
          },
          "included_in_scan": {
            "type": "boolean"
          },
          "prompt_set": {
            "type": "string",
            "enum": [
              "primary",
              "secondary"
            ],
            "description": "Which analysis this prompt belongs to. Defaults to primary."
          }
        },
        "required": [
          "text"
        ],
        "additionalProperties": false
      }
    }
  },
  "required": [
    "brand_id",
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

