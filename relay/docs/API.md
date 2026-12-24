# Local gateway contract

Run `make setup`, `make up`, `make migrate`, `make seed`, `make search-setup`, then
`make dev`. The API listens on `http://127.0.0.1:8000`; private MCP servers use
temporary loopback ports. `make api` instead uses configured MCP endpoints.
`make api-smoke` drives the free Alice scenario. Open `/docs` for interactive
OpenAPI documentation. This phase has no frontend or separate worker process.

Default `API_BACKEND=fake` is scripted. Alice's first message produces a duplicate
charge explanation. Her second message proposes the refund, then pauses for exact
customer confirmation and human approval. Chat text alone does not approve either
control. Set `API_BACKEND=openai` on the server for paid model calls; a configured
OpenAI key does not change the default. The server always binds `full` policy mode.

## Routes

All bodies use JSON and reject unexpected fields. Protected routes require exactly
one `Authorization: Bearer <token>` header. Never put tokens into URLs. All errors
use `{"error":{"code":"...","message":"...","request_id":"..."}}` and the
matching X-Request-ID header. HTTP 401 includes WWW-Authenticate; 429 and dependency
503 include Retry-After. Validation responses omit rejected values.

| Method and route | Role | Body / result |
|---|---|---|
| POST `/api/sandboxes` | anonymous | `{}` → 201 fresh sandbox, expiry, backend and three persona tokens |
| GET `/api/auth/me` | any valid token | Current verified identity and token expiry |
| POST `/api/threads` | customer | `{}` plus Idempotency-Key → 201 conversation |
| GET `/api/threads` | customer | Up to 100 owned conversations |
| GET `/api/threads/{id}` | customer | Owned conversation |
| GET `/api/threads/{id}/messages` | customer | Up to 200 visible messages, no attachments |
| POST `/api/threads/{id}/messages` | customer | `{"text":"...","attachments":[]}` plus Idempotency-Key → 202 run |
| GET `/api/runs/{id}` | customer | Persisted state, safe output, waiting control, last event ID |
| POST `/api/runs/{id}/resume` | customer | `{}` → 202; recover interrupted work without adding a message |
| GET `/api/runs/{id}/events` | customer | SSE; optional Last-Event-ID replay cursor |
| GET `/api/confirmations/{id}` | customer | Exact amount, target prompt and status |
| POST `/api/confirmations/{id}` | customer | `{"accepted":true}` → 202 after recorded consent; false declines |
| GET `/api/approvals` | approver/supervisor | Up to 100 pending, published API proposals this role can decide |
| GET `/api/approvals/{id}` | approver/supervisor | Scoped proposal, amount, reasons and arguments |
| POST `/api/approvals/{id}/decision` | approver/supervisor | `{"approved":true,"note":"Reviewed."}` → 202 after committed decision |
| GET `/api/admin/metrics` | admin | Counts by run status within the token's sandbox |
| GET `/api/public/summary` | anonymous | Saved real-evaluation aggregates; unavailable if absent/invalid |
| GET `/healthz`, `/readyz` | anonymous | Process health / DB, Redis and private MCP readiness |
| GET `/docs`, `/openapi.json` | anonymous | Generated API documentation |

Bootstrap returns customer, approver and supervisor tokens, never an administrator
token. A trusted local administrator can issue a stored admin identity through
`Tokens.issue`; there is no public role-selection endpoint. Tokens default to one
hour and cannot exceed the sandbox's 24-hour expiry. There is no refresh endpoint.
Expired demos require a new sandbox. This is a fictional persona demo, not real
customer authentication.

Idempotency-Key contains 1–100 letters, digits, underscores or hyphens. Identical
thread/message retries return the same resource; changed message input with the
same key returns 409. Bootstrap creates a new sandbox on every successful request.
One active run is allowed per thread, including failed runs awaiting explicit
resume. Completion or a terminal limit permits another message. Pending controls
remain paused until their exact decision is recorded. Repeating a matching decision
does not create another resume job or financial effect; an opposite decision conflicts.

## Streaming and recovery

Use a fetch-based browser stream so Authorization and Last-Event-ID can be supplied
as headers. Native EventSource cannot supply these custom headers. An event looks like:

```text
id: run_example:3
event: run.awaiting_confirmation
data: {"status":"awaiting_confirmation","output":"...","waiting_id":"cfm_example","waiting_kind":"confirmation"}
```

Persist the last processed ID. Reconnect to the same owned run with that value in
Last-Event-ID; all later committed events replay in sequence. A foreign-run or
future cursor returns 400. Client processing should tolerate replay if it disconnects
before saving its cursor. A disconnect does not stop execution. Complete, limited
and failed streams close after their saved events; waiting controls keep a stream
open. A `stream.error` without an ID means reconnect and authenticate again.

Events include queue/start status, completed tool names, recorded controls and final
safe output. They do not include tool arguments, private attachments, checkpoint
payloads or token-by-token generation. An interrupted tool step can repeat a progress
notification on resume; financial writes retain their existing idempotency protection.

This phase schedules local tasks after commit. After process death, call resume on
pending, running or failed work. There is no automatic dispatcher yet. An accepted
run can finish after its initiating token expires, but later HTTP access and new
stream updates require a valid identity. Production mode is disabled.

## Bounds and storage

Defaults are IP 180/minute (burst 60), user 120/minute (burst 30), model intake
6/minute (burst 3), and sandbox creation 1/minute (burst 3). Redis owns the shared
clock and atomic counters; unavailability fails admission closed. Forwarded IP
headers are ignored. Hosts default to localhost, 127.0.0.1 and testserver; the allowed
browser origin defaults to http://localhost:5173. Deploying behind a proxy requires
the later deployment design, not trusting arbitrary forwarded headers.

Messages allow 2,000 characters; attachments allow four UTF-8 texts of up to 8,000
characters each. Total HTTP input is at most 128 KiB. Binary uploads are absent.
Private input attachments clear after durable graph progress returns; failure
retains them for recovery. Database backups may retain older copies. Expiry blocks
access but is not deletion; automated retention cleanup belongs to deployment work.
The default cap is 50 runs per sandbox, 50 threads per customer and four concurrent
local tasks. These are bounded-demo controls, not a verified 100-user capacity claim.
