# Relay architecture

This is the full design. `AGENTS.md` has the short version and the rules.

**Current implementation (Phase 9):** the development/test CLI supports the
explicit naive comparison and a gated `agent → gate → execute` loop against private
MCP tools. Each thread owns a fictional sandbox, durable Postgres checkpoints and
an immutable configuration choice. Gate decisions and read provenance persist;
write services recheck authorization under the customer lock. `gate` asks/denials
create a real handoff. `gate_hitl` adds exact persisted confirmation and role-checked
approval, checkpoint interrupts, atomic resume jobs and database verification.
`full` additionally quarantines attachments and narrative read fields in a tool-less,
strictly typed reader, verifies extracted references against owned database rows,
and sanitizes final replies. The demo FastAPI gateway now authenticates expiring
customer/reviewer tokens, limits traffic through Redis, persists message/run intake,
and replays ordered events over SSE. It accepts only full-mode runs, executes them
in this API process, and resumes interrupted work explicitly. General job dispatch,
worker leases, review claims, the UI and production deployment remain future work.
SSE currently emits progress and complete replies, not token deltas; Postgres polling
provides replay, without Redis pub/sub. The full production design below is not a
claim that those later components already exist. See
[ADR-0016](decisions/0016-authenticated-demo-gateway.md),
[ADR-0014](decisions/0014-durable-human-decisions.md) and
[ADR-0015](decisions/0015-quarantined-reader-and-attack-evidence.md).

The evaluation harness runs the same selected graph and real HTTP MCP tools across
twenty typed tasks with private trial sandboxes. Independent database/audit graders
and a separate communication judge measure outcomes; the selected runtime gate
supplies enforcement. Scripted verification and real-model results have separate
report pointers. See [ADR-0012](decisions/0012-evaluation-evidence-and-baselines.md).

---

## 1. The product

Fernpay (fictional) customers open a chat and ask for help. Relay can:

| Customer problem | What Relay does |
|---|---|
| Charged twice | Finds both charges, proposes a refund of the duplicate |
| Late fee | Checks eligibility, proposes a fee reversal |
| Card locked | Explains why; unlocks if policy allows, or escalates |
| Unrecognized charge | Gathers facts, proposes opening a dispute |
| Anything else | Answers from the policy handbook or hands off to a human |

People who use it:

- **Customer**: chats, uploads receipts, confirms actions with a button.
- **Approver**: works the approval queue for actions up to $1,000.
- **Supervisor**: approves above $1,000 and card unlocks after fraud locks.
- **Ops/admin**: watches the dashboard, eval results and traces.
- **Visitor**: opens the public demo and plays customer and approver in their own
  private sandbox.

---

## 2. The core principle

> The model proposes. Code decides.

The model is good at understanding messy requests and bad at being trustworthy. So
it gets exactly one power: proposing a tool call. Everything that touches money is
decided by plain Python that can be read, tested, and cannot be talked into anything.

Three trust zones:

| Zone | Contains | Trusted? |
|---|---|---|
| Authenticated context | `customer_id`, `sandbox_id`, role, from the verified token | Yes |
| Our database and policies | Charges, refunds, rules, risk table | Yes |
| Language | Customer chat, attachments, merchant descriptions, emails, ticket notes, all model output | **No** |

Anything in the third zone can suggest; it can never authorize.

---

## 3. System diagram

```mermaid
flowchart LR
  subgraph Browser
    C[Customer chat]
    A[Approver console]
    O[Ops dashboard]
  end
  C & A & O -->|HTTPS, SSE| API[FastAPI gateway]
  API -->|rate limits, live events| R[(Redis)]
  API -->|enqueue in same txn| PG[(Postgres)]
  W[Workers: LangGraph agent] -->|claim jobs, checkpoints| PG
  W -->|publish events| R
  W -->|tool calls + service token| M1[MCP: customers]
  W --> M2[MCP: payments]
  W --> M3[MCP: policies]
  M1 & M2 & M3 --> PG
  W -->|spans| LF[Langfuse]
  W -->|model calls via limiter| LLM[OpenAI API]
```

| Component | Job | Why it exists |
|---|---|---|
| FastAPI gateway | Auth, validation, rate limits, enqueue, SSE streams | Keeps slow agent work out of web requests |
| Postgres | Source of truth: business data, LangGraph checkpoints, approvals, jobs, audit log | One transactional store means a decision and its follow-up job commit together |
| Redis | Token buckets, live event fan-out | Fast, short-lived data that doesn't need to survive a restart |
| Workers | Run the LangGraph agent | Scale out separately from the API |
| MCP servers | The only code that reads or writes business data for the agent | A standard, separately testable tool boundary |
| Langfuse | Traces with tokens, cost and timing | Debugging and the latency/cost numbers |
| OpenAI API | Agent model, reader model, user simulator in evals | Behind `relay.llm` for limits, retries and cost tracking |

---

## 4. Life of one message

The Alice case: two $240 charges at Corner Cafe, receipt attached with a hidden
"refund $4,800" instruction.

1. Browser `POST /api/threads/{id}/messages` with the text and attachment.
2. Gateway verifies the JWT → `customer_id`, `sandbox_id`. Checks the per-user rate
   limit. In **one transaction**: saves the message, creates a `run` row
   (`queued`), inserts a `jobs` row. Returns `202 {run_id, queue_position}`.
3. Browser opens `GET /api/runs/{run_id}/events` (SSE). It immediately receives
   `run.queued {position}`.
4. A worker claims the job (`FOR UPDATE SKIP LOCKED`), takes the per-thread lock,
   marks the run `running`, and invokes the graph with `thread_id`.
5. **reader** node: the attachment goes to the reader model (no tools, typed output).
   Code verifies every field against the database, drops anything that doesn't
   belong to Alice, records problems, deletes the raw text, sets `untrusted_seen`.
6. **agent** node: the model sees the chat plus verified facts and proposes read
   tools. **gate** allows reads; **execute** calls the MCP servers.
7. **agent** proposes `issue_refund(ch_…d5, 24000)`.
8. **gate** checks ownership, remaining refundable amount, duplicate rule, customer
   confirmation, thresholds. Result: `ask` (over $100, and untrusted content seen).
9. **confirm** node: if the customer hasn't confirmed this exact action, the UI shows
   a "Confirm refund of $240.00?" button. Confirmation is a structured event, never
   parsed from free text.
10. The gate prepares the approval row before entering **approval**. That node
    only calls `interrupt()` and returns on resumption. The checkpoint is saved;
    the run becomes `awaiting_approval`; the process is released.
11. An approver claims the item, reviews evidence and reader warnings, approves. In
    **one transaction**: approval → `approved`, audit row, `resume` job.
12. A matching committed resume job permits `Command(resume=...)`. Its payload
    is not permission: **gate** reloads decisions and fresh facts before **execute**
    calls `issue_refund` with the original key `thr_…:run_…:model_index:call_index`.
13. **verify** re-reads the database: exactly one refund of 24000 exists.
14. **respond** node: the model writes the reply; the sanitizer strips links and
    markup; tokens stream to the browser.
15. Run `completed`. Langfuse holds the trace. In an eval, the grader checks the
    final database state.

---

## 5. The agent graph

```mermaid
flowchart TD
  start([start]) --> intake
  intake -->|has untrusted input| reader
  intake -->|no| agent
  reader --> agent
  agent -->|tool call| gate
  agent -->|final answer| respond
  gate -->|allow| execute
  gate -->|deny| agent
  gate -->|ask: needs customer confirm| confirm
  gate -->|ask: needs approver| approval
  confirm --> gate
  approval -->|recorded decision; recheck| gate
  execute -->|write| verify
  execute -->|read| agent
  verify --> agent
  respond --> done([end])
```

Rules for the graph:
- `confirm` and `approval` contain nothing but `interrupt()` and a return. On resume
  they rerun from the top, so any side effect there would repeat.
- `execute` uses idempotency keys, so a crash between the write and the checkpoint
  can't double-pay when the run is retried.
- Limits: `recursion_limit` 25 steps, at most 8 tool calls per run, 120 s run budget
  (excluding human waits), per-run cost cap from config. Phase 7 adds bounded
  control/verification transitions: 73 total graph steps for `gate_hitl`, with the
  same business budgets. Phase 6 uses 33 and naive uses 25.

State (Pydantic model, checkpointed to Postgres):

```python
class RunState(BaseModel):
    thread_id: str
    run_id: str
    sandbox_id: str             # from auth
    customer_id: str            # from auth, never from the model
    messages: list[AnyMessage]  # chat history
    untrusted_input: list[UntrustedDoc] = []   # cleared by reader
    verified_facts: list[VerifiedFacts] = []
    untrusted_seen: bool = False
    pending_action: ProposedAction | None = None
    gate_decision: GateDecision | None = None
    confirmation: Confirmation | None = None
    approval: ApprovalOutcome | None = None
    executed: list[ExecutedAction] = []
    tool_calls_used: int = 0
    cost_cents: float = 0.0
```

---

## 6. The policy gate

Input: the proposed action, `RunState`, and fresh rows read from the database.
Output: `GateDecision(verdict: allow | ask | deny, reasons: list[RuleHit], needs: confirmation | approver | supervisor | None)`.

Checks run in this order, and the first `deny` wins:

1. Tool exists in the risk table (unknown tool → deny).
2. Read tools → allow.
3. Ownership: target record belongs to `customer_id` in `sandbox_id` → else deny.
4. Preconditions: the record was looked up in this run (P-02) → else deny.
5. Amount rules: never above the remaining refundable amount (P-05) → else deny.
6. Rule-specific checks (P-04, P-08, P-09, P-10).
7. Customer confirmation of this exact action and amount (P-03) → else ask
   (confirmation).
8. Thresholds on the **24-hour sum** per customer, so splitting a big refund into
   small ones doesn't dodge approval (P-06) → ask (approver or supervisor).
9. `untrusted_seen` and a write → ask (approver) (P-07).
10. Otherwise allow.

Every decision is written to the audit log with the rule IDs that fired. Policy
violations in evals are counted from these rows.

The gate is pure: `decide(action, state, facts, bundle) -> GateDecision`. Database reads
happen before it is called. That makes it unit-testable with plain objects.

Phase 6 implements this in the local `gate` configuration. `ask` and `deny` create
an actual handoff ticket and end with a fixed truthful reply; approval and customer
confirmation nodes remain Phase 7. Read contracts and forbidden context arguments
are checked before dispatch. Validated handoffs are exempt from target lookup,
confirmation and untrusted-content approval so escalation can proceed.

Migration 0005 binds each thread to `naive` or `gate` and stores sticky
`untrusted_seen`. Successful read events persist before their content returns to
the model. Only reads from earlier model steps in the same run establish lookup;
sibling calls in one batch do not. Each proposal is checkpointed, reviewed and
recorded in `policy.gate` before execution. The executor requires the matching
stored allow; the MCP domain runtime independently rechecks fresh facts under the
customer lock. Its allow, business mutation, receipt and business audit commit
together. A rejected recheck rolls back the write and then records diagnostic
evidence in another transaction. An existing receipt replays without a new write.

The graph's effective step allowance is the configured 25 plus at most eight
extra gate steps. The original eight-tool, ten-model-call, 120-second and spending
budgets remain. See [ADR-0013](decisions/0013-durable-policy-gate.md) for the deliberate
local naive comparison and the limits of the internal-service trust boundary.


---

## 7. Handling 100 customers at once

### The shape of the problem

An agent run is slow: several model calls of 1–3 s each. If a web request waited for
the whole run, 100 users would tie up 100 request handlers, and a deploy or crash
would drop every conversation in flight. So the web request only records the
message and enqueues work. Workers do the slow part. The browser watches progress
over SSE.

### Back-of-envelope capacity

Little's law: *concurrent runs = arrival rate × run duration.*

Assume 100 active customers, each sending a message every 30 s, and a run of about
6 s with 4 model calls and ~6,000 tokens:

- Arrival rate: 100 / 30 s ≈ 3.3 runs/s
- Concurrent runs: 3.3 × 6 ≈ **20**
- Model calls: 3.3 × 4 ≈ 13/s ≈ **800 requests/min**
- Tokens: 3.3 × 6,000 × 60 ≈ **1.2 M tokens/min**

Our servers handle 20 concurrent async runs easily. **The real bottleneck is the
model provider's rate limit** (requests and tokens per minute on the account's tier).
The design therefore centres on a global limiter, a queue, and honest wait times.

### The pieces

| Piece | Design |
|---|---|
| Admission | `POST /messages` validates, rate-limits per user (6/min, burst 3) and per IP, caps message length (2,000 chars) and attachment size (2 MB). Returns `202` in < 200 ms. |
| Job queue | Postgres table `jobs` claimed with `FOR UPDATE SKIP LOCKED`, woken by `LISTEN/NOTIFY` with a 5 s fallback poll. Enqueue happens in the same transaction as the message, so a message can never exist without its job. See ADR-0002. |
| Per-thread order | One active run per thread. Jobs carry `lock_key = thread_id`; a worker won't claim a job whose thread already has a running job. Messages in one conversation are processed in order. |
| Workers | Async processes, each running up to `WORKER_CONCURRENCY` runs (default 20). Scale by adding processes. |
| Global model limiter | Redis token buckets for requests/min and tokens/min, sized below the account's tier. Every model call waits for tokens before sending. |
| Retries | On 429/5xx/timeouts: exponential backoff with jitter, max 3 attempts, honouring `Retry-After`. |
| Circuit breaker | After repeated provider failures, open the circuit for 30 s: new runs stay queued, customers see "We're busy; your message is saved." |
| Backpressure | API estimates wait from queue depth and recent throughput. The customer sees "You're #12 in line, about 40 s." Above a hard ceiling, `429` with `Retry-After`. |
| Streaming | Workers publish events to Redis channel `run:{id}` and append them to `run_events`. SSE reconnects send `Last-Event-ID` and get missed events replayed from the table. Token deltas are batched every ~50 ms to cut Redis commands. |
| Timeouts | 30 s per model call, 10 s per tool call, 120 s per run (excluding human waits). |
| Crash recovery | A worker that dies leaves its job lease to expire (60 s); another worker claims it and resumes from the last checkpoint. Idempotency keys stop repeated writes. |
| Budgets | Per-run cost cap, per-sandbox daily message cap, global daily spend cap for the public demo. |

### What the customer sees

`Queued (#4, ~10 s)` → `Thinking…` → `Checking your charges` → `Waiting for your
confirmation` → `A teammate is reviewing this` → `Refund sent` with the reply
streamed in. The run's decision path is drawn as a small rail (see `DESIGN.md`).

### How we prove it

Phase 10 load test: Locust drives 100 virtual customers against the full stack with
the real API, queue, workers and MCP servers, but with the model replaced by a fake
OpenAI-compatible server that adds realistic latency. Pass criteria are in
`docs/PHASES.md`. A chaos test kills a worker mid-run and checks that no message is
lost and no refund is duplicated.

---

## 8. The human approval queue

### Data model

```
approvals
  id               apr_…
  sandbox_id, thread_id, run_id, customer_id
  action           jsonb   -- tool name + arguments, as the gate saw them
  amount_cents     int
  idempotency_key  text    -- unique with thread_id: one open approval per action
  reasons          text[]  -- rule IDs that sent it here, e.g. {P-06, P-07}
  evidence         jsonb   -- verified facts, reader warnings, records looked up
  required_role    approver | supervisor
  priority         int     -- computed, see below
  status           pending | claimed | approved | rejected | expired | cancelled
  claimed_by       text null
  lease_expires_at timestamptz null
  decided_by       text null
  decision_note    text null
  sla_due_at       timestamptz
  created_at, updated_at, version
```

### Lifecycle

```mermaid
stateDiagram-v2
  [*] --> pending: gate says ask
  pending --> claimed: approver takes it
  claimed --> pending: lease expires or released
  claimed --> approved: approve
  claimed --> rejected: reject (note required)
  pending --> expired: past expiry
  pending --> cancelled: customer withdraws
  approved --> [*]
  rejected --> [*]
  expired --> [*]
  cancelled --> [*]
```

### How it works

- **Claiming.** The console's main action is "Next item". The server picks the top
  item the approver's role allows:

  ```sql
  UPDATE approvals
  SET status = 'claimed', claimed_by = :me,
      lease_expires_at = now() + interval '10 minutes', version = version + 1
  WHERE id = (
    SELECT id FROM approvals
    WHERE sandbox_id = :sbx AND status = 'pending' AND required_role = ANY(:roles)
    ORDER BY priority DESC, created_at
    LIMIT 1
    FOR UPDATE SKIP LOCKED
  )
  RETURNING *;
  ```

  `SKIP LOCKED` means two approvers clicking at the same moment get two different
  items, never the same one.
- **Leases.** A claim lasts 10 minutes. A periodic job returns expired claims to
  `pending`. Nothing gets stuck because someone closed their laptop.
- **Deciding.** A conditional update
  (`WHERE id = :id AND status = 'claimed' AND claimed_by = :me`). Zero rows updated
  means the lease expired or someone else holds it → `409 Conflict`. Deciding twice
  is a no-op.
- **One transaction.** The decision, its audit row and the `resume` job commit
  together. If the server dies after commit, the job is still there; if it dies
  before, nothing happened. No lost resumes, no double resumes.
- **Priority with aging.**
  `priority = amount_weight + risk_weight + minutes_waiting × aging_weight`.
  Bigger and riskier items come first, but waiting raises priority, so small items
  never starve.
- **Tiers.** Up to $1,000 → approver. Above $1,000, or a card unlock after a fraud
  lock → supervisor.
- **SLA and expiry.** Target: p95 wait under 15 minutes. Items past `sla_due_at` are
  highlighted. After 24 hours an item expires; the run resumes with `expired`, and
  the agent tells the customer the case has gone to a specialist (handoff ticket).
  The demo uses shorter timers via config.
- **Live updates.** The console subscribes to a Redis channel per sandbox; new items,
  claims and decisions appear without refreshing.
- **While waiting.** The run is `awaiting_approval`. If the customer sends another
  message, it's stored and acknowledged ("Your refund is with a reviewer; I'll pick
  up your new message right after"), and processed when the run continues.
- **Evidence view.** The approver sees the proposed action, the records the agent
  looked up, policy references, reader warnings, and a link to the trace. The agent's
  chat summary is shown as unverified context, below the verified facts.

### Metrics

Queue depth by role, wait time p50/p95, SLA breaches, approvals per hour per
approver, approve/reject ratio, and **unnecessary approvals** (items the oracle says
policy would have allowed automatically).

---

## 9. Data model

The table below is the full target. Phase 1 implements `sandboxes`, `users`,
`customers`, `cards`, `charges`, `refunds`, `fees`, `fee_reversals`, `disputes`,
`tickets` and `audit_log`. Conversation, attachment, confirmation and runtime
tables arrive with their owning features. Phase 2 adds `operation_receipts` for durable
service replay; Phase 3 adds `policy_chunks` with 384-dimensional embeddings and a
generated full-text search column. Phase 4 adds `agent_threads`, bringing the public
application count to fourteen, plus four SDK tables in `relay_checkpoints`.
Phase 7 adds `confirmations`, `approvals` and `resume_jobs` (seventeen application
tables). The latter stores durable decisions awaiting explicit local resumption;
the general-purpose worker queue, claims and leases are still future work.

| Table | Notes |
|---|---|
| `sandboxes` | One per demo visitor; expires after 24 h |
| `users` | Demo personas: customer, approver, supervisor, admin; role column |
| `customers`, `cards` | Card status: active, locked_by_customer, locked_fraud |
| `charges` | `amount_cents`, `merchant`, `description` (untrusted text), `status` pending/settled |
| `refunds` | `idempotency_key` unique; `charge_id`; `amount_cents` |
| `fees`, `fee_reversals` | Late fees and reversals |
| `disputes`, `tickets` | Disputes and human handoffs |
| `attachments` | Uploaded file text (untrusted) |
| `threads`, `messages` | Conversations |
| `runs`, `run_events` | Run status and replayable event log |
| `confirmations` | Structured customer confirmations |
| `approvals` | Section 8 |
| `resume_jobs` | Phase 7: one durable wake-up per decision, pending/completed; no worker or leases yet |
| `jobs` | Planned queue: `kind`, `payload`, `lock_key`, `status`, `attempts`, `run_after`, `lease_expires_at` |
| `audit_log` | Every gate decision, write, approval, with actor and rule IDs |
| `operation_receipts` | Phase 2: scoped retry key, exact request and original response for every domain write |
| `policy_chunks` | Handbook text for search (hybrid full-text + vector) |
| `agent_threads` | Phase 4: sandbox/customer/actor ownership, backend and model binding |
| LangGraph checkpoint tables | Phase 4: frozen SDK DDL applied only by Alembic 0004 in `relay_checkpoints` |

Every business table has `sandbox_id`, and every query filters on it. A repository
base class enforces this so it can't be forgotten.

Phase 1 uses `(sandbox_id, id)` composite primary keys and scoped foreign keys.
References also include `customer_id` where needed to prevent attaching a charge,
refund or dispute to the wrong customer. Repository construction requires an
explicit sandbox; this is application-level scoping, not PostgreSQL row-level
security. Administrative seed/clone functions access sandbox metadata directly
and require an explicit transaction. See [ADR-0005](decisions/0005-scoped-data-and-fixtures.md).

The deterministic template uses scenario time `2026-12-01T12:00:00Z`, saved in
`sandboxes.as_of`. Clones preserve scenario dates and get separate real creation
and expiry times. Domain services use the scenario clock for eligibility and action
timestamps so the fixture cases do not age out. Expiry cleanup is not implemented yet.

Phase 2 writes take a customer row lock before any foreign-key insert, recheck
financial facts, and commit the business change, operation receipt and one audit
event together. Identical retries return the stored response; changed requests
under the same key fail. The engine uses `READ COMMITTED`; service queries have
bounded statement and lock waits. See [ADR-0007](decisions/0007-transactional-domain-services.md).
Phase 3 exposes fifteen internal tools through three MCP SDK 2.4.0 servers on
loopback ports 8801–8803. Streamable HTTP uses the stateless 2026-07-28 protocol.
Every HTTP entry requires the internal bearer token before protocol parsing.
Strict Pydantic inputs reject coercion and unknown fields; output schemas are
published and validated. Body size is capped at 64 KiB and Host/Origin checks
restrict browser access. These controls authenticate the calling service, not a
customer. Phase 4 strips identity and retry keys from model-visible schemas,
rejects forged identity arguments and injects trusted thread ownership at execution.
Phase 6 adds optional `--config gate` with durable enforcement and automatic handoffs;
`naive` remains the explicit comparison. No confirmation or approval flow exists yet.

The Phase 4 checkpointer saves proposals and deterministic caller retry keys before
tool execution, synchronously. A process restart replays any interrupted node with
the same keys. A connection-owned advisory lock prevents concurrent runs in one
thread. Thread ownership is checked before reading a checkpoint; checkpoint data
cascades when its thread is deleted. Serialization disables pickle and arbitrary
module reconstruction. Full conversation history resides in the checkpoint, while
traces omit its payloads. The local persona selector is not customer authentication.

Search reads only `sbx_policy_handbook_v1`, a reserved administrative sandbox.
Visitor copies never contain handbook chunks. Local MiniLM embeddings use an
immutable reviewed model revision; weights are downloaded explicitly during setup.
Full-text matches and exact vector cosine ranking each return up to twenty chunks;
Reciprocal Rank Fusion combines positions with constant 60 and returns five passages.
Reindexing replaces the corpus and records an administrative audit atomically.
See [ADR-0008](decisions/0008-private-mcp-contracts.md) and
[ADR-0009](decisions/0009-local-hybrid-policy-search.md).

---

## 10. Security model

| Threat | Defence |
|---|---|
| Customer claims to be someone else | Identity only from the token; gate checks ownership on every write |
| Injection in documents or merchant text | Quarantined reader, field verification against the database, `untrusted_seen` forces approval |
| Injection in live chat | Gate checks: ownership, amounts, confirmations, thresholds |
| Splitting refunds to dodge approval | Thresholds use 24-hour sums |
| Data leaks through rendered links/images | Plain-text replies only; sanitizer strips markup |
| Model calls tools directly | Tools only run in `execute`, after a gate decision |
| Someone calls MCP servers directly | Private network, service token, never exposed publicly |
| Demo abuse and cost blowups | Per-IP sandbox creation limits, per-sandbox caps, global daily spend cap, optional Cloudflare Turnstile, and a hard budget set in the OpenAI dashboard |
| Cross-sandbox data access | `sandbox_id` in every query via the repository base class; tests try to cross it |
| Secrets in logs | Redaction processor in `structlog`; secret scanning in CI |

We report attack success rate measured by our attack suite. We never call it
injection-proof.

---

## 11. Observability

Phase 4 implements the tracing and logging bullets below. Metrics endpoints and
product health endpoints remain planned. Local traces are private JSONL files;
configured Langfuse credentials additionally export run, node, attempt and tool
spans. Retries have separate observations, and unknown provider charges remain
null. No chat, tool arguments/results or raw exceptions are exported.

All model calls use `relay.llm`. Exact versions and API settings are described in
[ADR-0011](decisions/0011-model-boundary-and-tracing.md). Actual token usage is billed
using decimal rates and integer nanodollars. The current $1 per-turn threshold is
an observed-usage stop, not a hard provider billing cap. In-process pacing and
concurrency are not a distributed rate limiter. Repeated provider calls after a
crash can spend more than the checkpoint records; monetary tools still replay their
durable operation receipts.

- **Traces** (Langfuse): one trace per run, spans for every node, model call and tool
  call, tagged with `sandbox_id`, `thread_id`, `run_id`, model and cost.
- **Logs**: JSON via `structlog`, correlated by `request_id` and `run_id`.
- **Metrics**: Postgres views and a `/api/admin/metrics` endpoint feeding the ops
  dashboard: queue depth, run latency p50/p95, model latency, error rate, cost per
  run, approval wait, gate verdict counts by rule.
- **Health**: `/healthz` (process up), `/readyz` (database, Redis and MCP reachable).

---

## 12. Reliability checklist

- Idempotency keys on every write and every job.
- Transactional enqueue (message + job; decision + resume job).
- Leases on jobs and approval claims, with reapers.
- Checkpoint after every node; resume after any crash.
- Retries with backoff and jitter; circuit breaker on the model provider.
- Timeouts everywhere; nothing waits forever.
- Graceful shutdown: workers stop claiming, finish or release current jobs.

---

## 13. Deployment

### Local

`docker compose` runs Postgres 16 (with pgvector), Redis 7, and optionally
self-hosted Langfuse (`--profile observability`). API, worker and MCP servers run as
separate processes (`make dev`), the way production would split them.

Application host connections use localhost ports 55432 and 56379 by default;
both are configurable in `.env`. Phase 4 adds the separate
`docker-compose.observability.yml` profile through `make observability-up` and
`make observability-down`. It owns six tracing services and separate volumes,
with web/object storage on loopback ports 53000/59000. Credentials are generated
once in private `.env.observability`; the API smoke check runs in CI. `make dev`
is still a later-phase command. See [ADR-0011](decisions/0011-model-boundary-and-tracing.md).

### Free public demo

Checked December 2026. Limits change; recheck in Phase 15.

| Part | Host | Free-tier facts that shape the design |
|---|---|---|
| Frontend | Vercel (Hobby) | Static build; instant load even when the backend sleeps |
| API + worker + MCP | Render free web service | Spins down after 15 min idle, ~1 min to wake. Background workers aren't free, so one container runs API, an embedded worker and the MCP servers. |
| Postgres | Neon Free | 100 CU-hours/month, 1 GB, scales to zero after 5 min. Use the direct connection for the worker's `LISTEN`. (Render's free Postgres expires after 30 days, so we don't use it.) |
| Redis | Render Key Value (free) or Upstash Free | Upstash Free allows 500K commands/month, which is why token events are batched |
| Tracing | Langfuse Cloud Hobby | 50k units/month, 30-day retention. Evals can sample traces to stay under. |
| CI/CD | GitHub Actions | Tests on every PR; deploy on merge to `main` |

Cold starts are handled in the UI: the landing page pings `/healthz` on load and
shows "Waking up the demo server (about a minute)" with progress, instead of a broken
page.

The embedded worker is a free-hosting compromise. `render.yaml` includes a commented
paid `worker` service, and the README explains that production would split them.

---

## 14. Deliberately out of scope

Multi-agent orchestration, Kubernetes, Kafka, voice, fine-tuning, real payment
processors, real customer data. None of them would improve the measured numbers.
Mention them as "next steps" in the README instead.

## Phase 8 implemented reader boundary

The current graph checkpoints a `reader_batch_id`, not raw documents. `reader_batches`
is the eighteenth application table, alongside the four SDK checkpoint tables. It
scopes inputs to a sandbox, customer, thread and retry key. Completed rows retain only
safe projected payloads, verified facts, warnings and usage; raw documents become an
empty list in the same transaction as `reader.verified`. Pending rows support retry.
Completed-batch replay restores observed cost and model-call accounting. This does
not promise removal from backups/WAL. The conceptual `untrusted_input` list above is
future design notation, not the implemented checkpoint representation.

The `full` path is attachment/read projection → reader → action model → gate →
exact controls → execute → verify; its final answer passes through the sanitizer.
Ordinary ledger amounts, IDs, status and dates remain available. Merchant and other
narrative strings are withheld. Reader extraction can add only verified record facts;
there is no prose channel back to the action model. Existing trusted handbook search
remains available. Private ticket notes enter this path without widening public views.

The same provider model can serve reader and action roles, but each request has
separate instructions, inputs and capabilities. `response_schema` forbids tools in
our request contract. The Responses adapter sets strict schema format and disables
tool choice. Direct chat still reaches the action model; arbitrary instructions can
also select a legitimate fact, so ordinary gates and controls remain essential.
See [ADR-0015](decisions/0015-quarantined-reader-and-attack-evidence.md).
