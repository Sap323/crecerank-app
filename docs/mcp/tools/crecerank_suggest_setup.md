# Suggest and save variations + prompts (`crecerank_suggest_setup`)

Generate name variations and analysis prompts for the active brand from its keywords/URL and SAVE them (same as the setup Suggest button). This is a write.

## When to use
User wants automatic prompts after Paso 1.

## When not to use
If they already curated prompts, prefer update_prompts. Requires edit role.

## Auth scope
`mcp.write`

## Equivalent API
POST /setup/suggest

## Side effects
Replaces variations and prompt rows for the active brand.

## Annotations
- readOnlyHint: `False` — Creates or updates CreceRank data (brand, scan, prompts, notes, or invites).
- destructiveHint: `False` — Additive or reversible within the product; it does not delete brands, scans, or members.
- openWorldHint: `False` — Does not post to the public internet as the user. Third-party LLM queries run inside CreceRank.
- idempotentHint: `False` — Repeating the call may enqueue another job or append another record.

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

