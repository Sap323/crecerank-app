# Delete brand (`crecerank_delete_brand`)

Permanently delete a brand the user owns, including its scans. Requires mcp.destructive. Trial plans cannot delete via this path (same as the SPA).

## When to use
User explicitly asks to remove a project forever.

## When not to use
Never infer this. Confirm the URL/id. Shared members cannot delete.

## Auth scope
`mcp.destructive`

## Equivalent API
DELETE /setup/brands/{id}

## Side effects
Irreversible delete of brand data.

## Annotations
- readOnlyHint: `False` — Deletes user data.
- destructiveHint: `True` — Removes a brand, scan, or collaborator. Not undoable from MCP.
- openWorldHint: `False` — Closed CreceRank workspace only.
- idempotentHint: `True` — Deleting an already-missing resource is a no-op or a not-found error.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "brand_id": {
      "type": "string",
      "description": "Brand UUID from crecerank_list_brands."
    }
  },
  "required": [
    "brand_id"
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
`UNAUTHENTICATED`, `FORBIDDEN`, `NOT_FOUND`, `SCOPE_DENIED`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.

