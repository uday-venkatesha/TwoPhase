# ADR 0016: authenticated demo gateway and durable event replay

Date: 2026-12-24. Status: accepted for Phase 9 development/test.

## Context

The frontend needs HTTP access to the full graph without being able to select a
different customer, disable policy checks or execute tools directly. Existing
checkpoints, exact human decisions, transaction-time policy checks and private MCP
servers remain the execution boundary. Phase 10 owns worker dispatch; Phase 11
owns reviewer claims and leases.

## Decision

Pin FastAPI 0.168.4, PyJWT 2.15.1 and redis-py 8.2.1. Preserve Python 3.12.16,
uv 0.14.0 and all existing direct dependency pins. Verify the installed APIs and
the official [FastAPI lifespan](https://fastapi.tiangolo.com/advanced/lifespan/),
[PyJWT usage](https://pyjwt.readthedocs.io/en/stable/usage.html),
[Redis asyncio](https://redis.readthedocs.io/en/stable/examples/asyncio_examples.html)
and [SSE framing](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events)
documentation.

`POST /api/sandboxes` always creates a fresh private fictional bank and returns
customer Alice, approver and supervisor tokens. It never recovers credentials for
a caller-selected sandbox. Public bootstrap does not mint administrator tokens;
the scoped admin view requires a credential issued by trusted local administration.
This is demo persona selection, not real customer login or workforce identity.

PyJWT signs and verifies fixed HS256 credentials with required issuer, audience,
identity and timestamps. Tokens last one hour by default, bounded by the sandbox's
24-hour expiry. Every authenticated request checks the stored user role and sandbox
expiry again. Only Authorization bearer headers carry tokens; URLs and logs do not.
`make setup` fills a missing signing key once and keeps `.env` private. Keys and
tokens are neither committed nor printed by the smoke command.

Requests cannot choose identity, backend or policy configuration. Routes delegate
to a service; owned lookups bind sandbox, customer and actor. Gateway execution
binds `ThreadStore` to that same stored owner before reading checkpoints. Customers
get 403 on review routes and 404 for foreign resources. All public runs use `full`.
The default backend is the free scripted Alice scenario even when an OpenAI key is
configured; `API_BACKEND=openai` explicitly enables paid execution.

Migration 0008 adds messages, runs and ordered run events, with composite foreign
keys and a unique active run per conversation. Thread and message intake require
an `Idempotency-Key`. A matching replay returns the same resource; changed message
content conflicts. Input, run, first event and audit commit together. Failed runs
remain active until resumed; new messages cannot overtake them. Sandbox admission
allows at most 50 runs by default. Thread creation is capped per customer too.

Messages accept 2,000 characters and up to four 8,000-character UTF-8 text
attachments, within a 128 KiB HTTP envelope. Pending attachments live in a private
intake column, then the existing reader pipeline. Intake copies clear after durable
graph progress returns; failed work retains them for recovery. Neither history nor
SSE exposes attachments, policy evidence or checkpoints. Final replies retain the
existing plain-text sanitizer. Binary uploads are not implemented.

Redis uses its own clock and an atomic Lua token-bucket operation for shared IP
and user budgets. Model intake and sandbox creation have narrower budgets. Limits
return 429 with Retry-After; unavailable Redis returns 503. Loopback serving ignores
forwarded IP headers. Origins and hosts are explicit settings, and admission errors
are visible to the allowed development origin. Request logs contain method, status,
duration and correlation ID, without request payloads or exception strings.

Background tasks run in this API process under bounded concurrency. A per-run
Postgres connection lock prevents competing publishers, while the existing graph
thread lock protects checkpoints. Persisted run IDs make replay resume the same
graph turn. A decision callback appends its event in the existing decision/audit/
resume-job transaction; scheduling occurs only after commit. Repeated schedules
coalesce, including a decision arriving while the previous local task finishes.
Provider requests still share the existing process-local limiter.
Explicit recovery commits a failed run back to pending with a requeue event and
audit before returning 202, avoiding a race where clients still saw the old failure.

SSE reads `run_events` in fresh short transactions. Each event has a per-run
sequence and `id: run_id:sequence`; Last-Event-ID must match the owned run and cannot
point ahead. Disconnecting closes only the stream. Reconnecting replays persisted
events without losing committed updates. Streams recheck identity every second,
send heartbeats and close after terminal results. They stream progress and final
answers, not individual model tokens. Redis pub/sub is unnecessary at this stage.

## Consequences and limits

An API crash can leave committed work pending or running. Explicit
`POST /api/runs/{id}/resume` recovers it; automatic dispatch, worker leases, global
provider limits and the 100-user load target remain Phase 10. Approval leases and
fairness remain Phase 11. Process cancellation marks interrupted work failed when
the database is available; abrupt death may leave its previous status until resume.
An uncheckpointed provider call can repeat and incur additional cost.

`/healthz` checks the process; `/readyz` checks Postgres, Redis and authenticated
MCP discovery. `/docs` and `/openapi.json` describe the routes. Public summary reads
only allowlisted aggregates from the saved real-model report, with its measured
date and limitations. No model-quality improvement is inferred from HTTP tests.
Production mode stays disabled. The frontend, deployment and binary upload parsing
are later work.

Cancellation testing exposed a Python `AsyncExitStack._fix_exception_context` spin
while unwinding nested MCP contexts. The gateway now owns the tool context
lexically and closes its optional provider client explicitly. Real active-run
shutdown tests cover the corrected lifecycle without changing library versions.
