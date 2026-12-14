# Contract: Agent API

One API; both channel adapters call it (FR-004). JSON over HTTP.

## POST /chat
Request: `{ "channel": "imessage"|"web", "user_id": str, "text": str }`
Response: `{ "reply": str, "request_id": str|null, "pending_approval": Approval|null }`
Behaviour: parses intent (track / cancel / status / update_cap / unknown). Unknown returns a clarifying reply and no action. A message of "yes"/"no" with a pending approval resolves it.

## POST /approve
Request: `{ "approval_id": str, "decision": "approved"|"declined", "channel": str }`
Used by the dashboard button fallback. Same effect as a chat "YES".

## GET /ledger
Response: `[ { id, service, monthly_price, cap, status, history[], site_url, login_username, has_credentials } ]`

Subscription detail and login management use the [credentials API](credentials-api.md).

## GET /requests/{id}
Response: state, outcome, receipt (if done), trace_url, recording_url.

## Live events (Supabase Realtime, not an HTTP endpoint)
The agent inserts rows into the `events` table with type `step`, `block`, `approval_requested`, `viewer_url` or `done`. The dashboard subscribes through Supabase Realtime. There is no `/events` route.

## Outbound to channels
`send(user_id, text, image_ref|null)`. Approval message: "Cancel IronGym? <summary>. Reply YES." For an over-cap offer there is no approval request; the agent says: "IronGym offers $30/mo, above your $20 cap, so I declined it. Say 'set cap to $35' if you want me to consider it."

## Errors
`400` bad input, `404` unknown id, `409` approval already decided. Never include credentials in any response.
