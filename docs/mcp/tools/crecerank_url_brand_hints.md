# URL brand hints (`crecerank_url_brand_hints`)

Read the title of a public web page and suggest brand-name variations for that URL. Does not save anything.

## When to use
User pasted a URL and wants name variations.

## When not to use
Does not persist. Use update_variations to save.

## Auth scope
`mcp.read`

## Equivalent API
POST /setup/url-brand-hints

## Side effects
None beyond returning data.

## Annotations
- readOnlyHint: `True` — Fetches data only; does not create, update, enqueue, or delete anything.
- destructiveHint: `False` — Not a write tool.
- openWorldHint: `True` — Fetches an arbitrary public URL. The destination is not limited to the CreceRank workspace.
- idempotentHint: `True` — Repeating the call returns the same snapshot aside from concurrent user edits.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "url": {
      "type": "string"
    },
    "country_iso": {
      "type": "string"
    }
  },
  "required": [
    "url"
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

