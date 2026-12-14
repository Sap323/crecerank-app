# Suggest and save prompts only (`crecerank_suggest_prompts`)

Replace the active brand's saved analysis prompts with a newly generated set. Keeps existing included_in_scan flags when possible.

## When to use
Refresh prompts without touching variations.

## When not to use
Requires keywords on the brand for good results.

## Auth scope
`mcp.write`

## Equivalent API
POST /setup/suggest-prompt

## Side effects
Overwrites prompt texts on the active brand.

## Annotations
- readOnlyHint: `False` — Replaces data already stored in the CreceRank workspace.
- destructiveHint: `True` — Overwrites the prompt texts already saved on the brand.
- openWorldHint: `False` — Stays inside the user's CreceRank workspace.
- idempotentHint: `False` — A repeat generates a new replacement set.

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

