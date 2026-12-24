# Phase 9: API gateway

## The short version

Relay can now receive customer messages over the web. Each visitor gets a separate
fictional bank and can switch between customer and reviewer. Disconnecting does
not lose saved updates or turn a repeated request into another refund.

## The big idea

Think of the gateway as a bank reception desk. A visitor presents a stamped
wristband, the desk checks which rooms they may enter, and a numbered receipt
tracks their request. Our wristband is a JWT: a signed text credential containing
a persona, sandbox and expiry. It is readable, so we put no secrets inside its
claims. The signature lets the established library verify who issued it; a fresh
database check also verifies that the role and sandbox are still valid.

HTTP is the request-and-response language between the browser and server. The
status code explains the result: 201 created a resource, 202 accepted background
work, 401 needs valid credentials, 403 rejects a role, 404 hides an unavailable
resource, and 429 asks the caller to wait. Every error has the same small JSON
shape and a request ID, making failures easier to handle without exposing inputs.

The desk does not perform the refund. It records the request, then the existing
agent, policy gate, confirmation and human-review services do their jobs. Customers
cannot select another account in a request body or switch off the gate. The
gateway exposes only the full configuration from Phase 8.

## Where this fits

```mermaid
flowchart LR
  Client[HTTP client] --> Gateway[New API gateway]
  Gateway --> Redis[Redis admission limits]
  Gateway --> DB[Postgres intake and events]
  Gateway --> Local[In-process background run]
  Local --> Graph[Reader, agent, gate and human controls]
  Graph --> MCP[Private MCP tools]
  DB --> Stream[SSE replay to client]
```

A background task runs after the request returns. It still lives inside this API
process; it is not a separate worker. A restart can leave saved work waiting for
an explicit resume request. Phase 10 will add automatic worker dispatch.

## What we built

Paths below are relative to `relay/`, except the root forwarding Makefile.

| File | What it does |
|---|---|
| `pyproject.toml` | Pins FastAPI 0.168.4, PyJWT 2.15.1 and redis-py 8.2.1. |
| `uv.lock` | Records the exact resolved dependency graph. |
| `.env.example` | Documents the private signing key and free backend default. |
| `Makefile`, `../Makefile` | Add API, local development and HTTP smoke commands. |
| `src/relay/config.py` | Validates the optional signing credential. |
| `src/relay/observability/logging.py` | Redacts that credential from operational logs. |
| `src/relay/db/models.py` | Defines scoped intake, run and event tables. |
| `alembic/versions/0008_persist_gateway_messages_runs_and_events.py` | Applies the schema with a guarded rollback. |
| `src/relay/agent/threads.py` | Binds checkpoint access to the authenticated owner. |
| `src/relay/agent/runner.py` | Resumes a saved API run without duplicating its input. |
| `src/relay/approvals/service.py` | Commits gateway events with recorded human decisions. |
| `src/relay/api/config.py` | Bounds tokens, requests and local concurrency. |
| `src/relay/api/auth.py` | Issues demo tokens and checks current identity. |
| `src/relay/api/errors.py` | Formats safe, consistent error responses. |
| `src/relay/api/rate_limit.py` | Atomically consumes Redis admission budgets. |
| `src/relay/api/repository.py` | Owns scoped lookups and ordered event insertion. |
| `src/relay/api/schemas.py` | Defines strict input and explicit output fields. |
| `src/relay/api/setup.py` | Creates a missing local signing key privately once. |
| `src/relay/api/service.py` | Coordinates transactional intake and human controls. |
| `src/relay/api/runtime.py` | Runs, resumes and closes local background work. |
| `src/relay/api/dependencies.py` | Authenticates requests and applies user budgets. |
| `src/relay/api/middleware.py` | Bounds HTTP bodies and attaches safe diagnostics. |
| `src/relay/api/events.py` | Replays persisted events over SSE. |
| `src/relay/api/public.py` | Selects measured public aggregates from saved reports. |
| `src/relay/api/app.py` | Owns resource startup, shutdown and router registration. |
| `src/relay/api/serve.py` | Starts the loopback development server. |
| `src/relay/api/smoke.py` | Exercises the API without printing tokens. |
| `src/relay/api/routers/__init__.py` | Defines the route package. |
| `src/relay/api/routers/auth.py` | Returns verified session identity. |
| `src/relay/api/routers/sandboxes.py` | Creates a private fictional bank. |
| `src/relay/api/routers/threads.py` | Exposes conversation intake and history. |
| `src/relay/api/routers/runs.py` | Exposes runs, streams, resume and confirmation. |
| `src/relay/api/routers/approvals.py` | Exposes role-checked review decisions. |
| `src/relay/api/routers/admin.py` | Exposes scoped administrator counts. |
| `src/relay/api/routers/public.py` | Serves saved evaluation aggregates. |
| `tests/unit/test_api_contracts.py` | Checks credential, input and public-report contracts. |
| `tests/concurrency/test_api_gateway.py` | Exercises real HTTP, isolation, rollback and recovery. |
| `tests/concurrency/test_hitl_recovery.py` | Publishes the child-process readiness marker atomically. |
| `evals/results/2026-12-24T07-08-14_full_fake_n1_a199658e/` | Saves `report.md`, `summary.json` and `runs.jsonl` for full-mode smoke. |
| `evals/results/2026-12-24T07-08-18_attack_full_fake_n1_5c875c42/` | Saves `report.md`, `summary.json` and `runs.jsonl` for attack regression. |
| `evals/results/2026-12-24T07-08-33_naive_fake_n1_f0fe3827/` | Saves `report.md`, `summary.json` and `runs.jsonl` for naive smoke. |
| `evals/results/2026-12-24T07-08-37_gate_fake_n1_433d7dad/` | Saves `report.md`, `summary.json` and `runs.jsonl` for gated smoke. |
| `evals/results/2026-12-24T07-08-40_gate_hitl_fake_n1_9abdbd94/` | Saves `report.md`, `summary.json` and `runs.jsonl` for human-review smoke. |
| `docs/API.md` | Documents routes, limits and client behavior. |
| `docs/decisions/0016-authenticated-demo-gateway.md` | Records design choices and tradeoffs. |
| `docs/verification/phase-09.md` | Preserves actual verification evidence. |
| `docs/ARCHITECTURE.md` | Separates the current gateway from future workers. |
| `docs/PROGRESS.md` | Records this phase and carries quality gaps forward. |
| `AGENTS.md` | Updates available commands and implementation boundaries. |
| `learn/README.md` | Adds this guide to the index. |
| `learn/phase-08-injection-defences.md` | Notes gateway authentication and private intake retention. |
| `learn/glossary.md` | Defines the new vocabulary. |
| `learn/phase-09-api-gateway.md` | Explains the gateway you are reading about. |

## The important code, line by line

These excerpts show the identity boundary and the durable event receipt. The
surrounding functions validate inputs and own their database transactions.

```python
# From src/relay/api/repository.py; the verified actor is already bound here.
query = select(AgentThread).where(  # Build a conversation lookup.
    AgentThread.sandbox_id == self.actor.sandbox_id,  # Stay inside this bank copy.
    AgentThread.id == thread_id,  # Match the requested conversation.
    AgentThread.customer_id == self.actor.customer_id,  # Match its customer.
    AgentThread.actor_id == self.actor.sub,  # Match the authenticated persona.
    AgentThread.agent_config == "full",  # Require the gateway's policy configuration.
)  # Finish the conditions; none came from chat text.
row = await self.session.scalar(query.with_for_update() if lock else query)  # Optionally lock it.
if row is None:  # Absent and foreign resources take the same path.
    raise APIError(404, "not_found", "Thread not found")  # Reveal no foreign details.
return row  # Only return the authorized object.
```

```python
# From src/relay/api/repository.py; the caller holds this run's row lock.
run.event_sequence += 1  # Reserve the next number inside this transaction.
event = RunEvent(  # Build one durable notification.
    sandbox_id=run.sandbox_id,  # Keep the event in its owner's bank copy.
    id="evt_" + uuid4().hex,  # Give the row its own unique identifier.
    run_id=run.id,  # Attach it to the accepted run.
    customer_id=run.customer_id,  # Preserve the customer boundary.
    sequence=run.event_sequence,  # Save its replay position.
    kind=kind,  # Describe the update, such as run.complete.
    payload=payload,  # Include only the deliberately selected public fields.
)  # Finish constructing the row.
session.add(event)  # Include it in the caller's transaction.
await session.flush()  # Check database constraints before committing.
return event  # The caller commits state, event and audit together.
```

Idempotency is like presenting the same numbered receipt twice. Thread and message
creation require a request key; repeating it returns the original resource. A
changed message under the same key returns a conflict. Existing financial write
keys still protect the actual refund separately.

SSE is a one-way stream of text updates. Think of a numbered noticeboard: a client
that last read notice 5 asks for everything after 5. The database keeps those
notices, so disconnecting does not erase them. This phase streams progress and
complete replies, not individual generated words. A second background process is
also prevented from publishing the same completed run twice by a database lock.

Redis admission limits resemble a small tray of entry tickets that refills over
time. A request consumes a ticket; an empty tray returns 429 and Retry-After.
Atomic updates keep simultaneous callers from spending the same ticket. If Redis
is unavailable, admission returns 503 instead of silently removing the limit.

## Try it yourself

```bash
make dev        # Start the API and private tools after the normal database/search setup.
make api-smoke  # Run in another terminal; this uses free scripted calls.
```

Actual smoke output, with its generated sandbox ID omitted:

```text
customer approver-route: 403
replayed events: 12, contiguous
run: complete
Your $240 duplicate-charge refund was recorded. Refunds usually arrive in 3–5 business days.
```

The independent database check found one Alice refund of 24,000 cents and one
financial audit. The focused HTTP suite reported `9 passed in 11.24s`. Open
http://127.0.0.1:8000/docs to inspect the contracts; [API.md](../docs/API.md) explains
headers, exact control bodies and recovery. An existing OpenAI key does not enable
paid API calls automatically: the default remains fake.

## What could go wrong

| Actual failure | Meaning and fix |
|---|---|
| `assert 2 == 0` in the first refund check | The test counted other customers' seeded refunds; scope the query to Alice's charge. |
| `Unexpected keyword argument "timeout" for "ToolCatalog"` | The existing constructor uses `timeout_seconds`; the type checker caught the mismatch. |
| Shutdown stuck in `_fix_exception_context` | Nested asynchronous cleanup contexts spun during cancellation; explicit client ownership and a lexical tool context fixed it. |
| `JSONDecodeError: Expecting value` in a restart test | The parent saw an empty marker before its child finished writing; write a temporary file and rename it atomically. |
| Resume briefly returned the old `failed` status | Recovery admission now commits pending status and a replay event before returning 202. |
| `Cannot downgrade while API conversations exist` | The migration deliberately refuses to erase conversations; use a disposable empty database to test rollback. |

## New words

- **JWT / bearer token:** a signed credential; whoever holds it can use its permitted role.
- **Middleware:** code around each HTTP request, such as input limits and diagnostics.
- **Lifespan:** the server's resource startup and shutdown period.
- **Token bucket:** a refilling admission allowance, unrelated to language-model tokens.
- **SSE / replay cursor:** streamed events and the saved position used to reconnect.
- **OpenAPI / CORS:** a machine-readable route description and browser origin-access rules.

## How this connects

Phase 8 supplied the isolated reader and safe reply handling. This phase makes
that full graph reachable through authenticated HTTP without bypassing its human
controls. Real paid-model task quality remains a known gap; successful HTTP tests
do not improve those measurements. Workers, reviewer leases, frontend screens and
production deployment remain later work.

## Check yourself

1. Can a message body choose another customer's account?
<details><summary>Answer</summary>No. Verified credentials and stored ownership choose the account; identity fields in input are rejected.</details>

2. Does closing the event stream cancel a refund run?
<details><summary>Answer</summary>No. Execution is separate; reconnect with the last processed event ID to recover committed updates.</details>

3. Why does approval commit before background scheduling?
<details><summary>Answer</summary>The saved decision, audit, wake-up and event must exist together before execution can resume, including after a crash.</details>
