# Delete scan (`crecerank_delete_scan`)

Delete a completed scan. Cannot delete queued/running scans. Requires mcp.destructive.

## When to use
User explicitly wants that analysis removed from history.

## When not to use
Never while status is queued or running.

## Auth scope
`mcp.destructive`

## Equivalent API
DELETE /dashboard/scan/{id}

## Side effects
Deletes scan results for that id.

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
    "scan_id": {
      "type": "string"
    }
  },
  "required": [
    "scan_id"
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
`UNAUTHENTICATED`, `FORBIDDEN`, `NOT_FOUND`, `VALIDATION`, `SCOPE_DENIED`

## Plan and ownership
Same gates as the SPA: active trial or paid plan, brand access role, prompt/brand limits, trial one-scan cap on start_scan.

## Pagination / payload caps
List tools accept `limit`/`offset` where the HTTP API does. Compact payloads (`compact: true`, default) cap nested lists (sources, prompts, playbook tasks) for LLM context. Pass `compact: false` only when the client can handle a large JSON blob.

## Positive conversation
User asks to measure AI visibility → `crecerank_whoami` then `crecerank_get_panel` (and `crecerank_get_prompts` if they want per-prompt rows).

## Negative conversation
Do not call this tool to perform Polar checkout, delete the user account, impersonate, or access admin testing APIs — those are not MCP tools.

