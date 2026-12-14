# Create brand share invite (`crecerank_create_share_invite`)

Create an invite link (co_owner or viewer). If notify_email is set, email that person. The email cannot be unsent. Does not accept invites.

## When to use
Owner wants to add a teammate.

## When not to use
Do not try to accept tokens via MCP.

## Auth scope
`mcp.write`

## Equivalent API
POST /setup/brands/{id}/share-invites

## Side effects
Creates a tokenized invite; may send email.

## Annotations
- readOnlyHint: `False` — Changes state and reaches outside the CreceRank workspace.
- destructiveHint: `True` — Sending the invite email cannot be unsent.
- openWorldHint: `True` — Can email an invitee outside the CreceRank workspace.
- idempotentHint: `False` — Repeating the call may enqueue another job, send another email, or append another record.

## Input schema
```json
{
  "type": "object",
  "properties": {
    "brand_id": {
      "type": "string",
      "description": "Brand UUID from crecerank_list_brands."
    },
    "role": {
      "type": "string",
      "enum": [
        "co_owner",
        "viewer"
      ]
    },
    "notify_email": {
      "type": "string"
    }
  },
  "required": [
    "brand_id",
    "role"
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

