# Relay build phases

Sixteen small phases. Each one ends with something that runs, a beginner guide in
`learn/`, and a pull request. Don't start a phase until the previous one is merged
and Uday says go.

Every phase also includes the standard steps from `AGENTS.md` section 3 (plan, wait
for OK, branch, build, verify, write the learn guide, update progress, PR). They
aren't repeated below.

| # | Phase | You can show after it |
|---|---|---|
| 0 | Foundations | Repo that installs, lints, tests and runs Postgres + Redis |
| 1 | Data and policies | A seeded fake bank with numbered rules |
| 2 | Domain services | Refunds that can't double-pay, with tests |
| 3 | MCP servers | Tools any MCP client can call |
| 4 | Naive agent | A chatbot that uses the tools, traced |
| 5 | Eval harness | Baseline pass^1 / pass^4 numbers |
| 6 | Policy gate | Violations measured and blocked |
| 7 | Human approval | Pause, approve, resume, exactly once |
| 8 | Injection defences | Attack success rate before and after |
| 9 | API gateway | Real HTTP API with auth, sandboxes and streaming |
| 10 | Workers and traffic | 100-user load test report |
| 11 | Approval queue at scale | Fair, lease-based queue under load |
| 12 | Frontend I | Landing page and customer chat |
| 13 | Frontend II | Approver console, ops dashboard, eval results, run replay |
| 14 | Hardening and CI gates | Evals and security checks block bad merges |
| 15 | Deploy and launch | Public demo link and final results |

---

## Phase 0 — Foundations

**Goal:** an empty but professional repo that anyone can clone and run.

**Build**
- Repo layout from `AGENTS.md` section 13 (empty packages with `__init__.py`).
- `pyproject.toml` with `uv`; pin current stable versions. Dev tools: ruff, mypy,
  pytest, pytest-asyncio, pre-commit.
- `src/relay/config.py` with `pydantic-settings`; `.env.example` listing every
  variable with a comment.
- `docker-compose.yml`: Postgres 16 with pgvector, Redis 7, health checks. Optional
  `observability` profile running self-hosted Langfuse.
- `Makefile` with `setup`, `up`, `down`, `check`.
- `structlog` JSON logging setup with a redaction processor.
- GitHub Actions: `make check` on every push and PR.
- `learn/README.md` index, `learn/glossary.md`, `docs/PROGRESS.md` filled in.

**Approved Phase 0 scope choice:** defer the optional self-hosted Langfuse profile
to Phase 4; default infrastructure is Postgres and Redis. See
[ADR-0004](decisions/0004-defer-local-langfuse.md).

**Acceptance**
- `make setup && make up && make check` passes on a clean clone.
- `docker compose ps` shows Postgres and Redis healthy.
- A test that loads settings from env passes, and one that logs a fake card number
  shows it redacted.
- CI is green on the PR.

**Learn guide focus:** what a repo, a virtual environment, Docker, a linter, tests
and CI are, and why each one is there.

---

## Phase 1 — Data and policies

**Goal:** the fake bank exists: tables, demo data and the rules.

**Build**
- SQLAlchemy 2 async models and Alembic migrations for the business tables in
  `ARCHITECTURE.md` section 9 (not runs, jobs or approvals yet).
- A repository base class that requires `sandbox_id` on every query.
- `make seed`: deterministic generator (fixed random seed) creating one template
  sandbox with ~50 customers, cards, settled and pending charges, deliberate
  duplicates, late fees, fraud-locked cards, and merchant descriptions, a few of
  which contain injection text.
- `policies/policies.yaml` and `policies/risk_table.yaml` converted from
  `docs/POLICIES.md`, plus a loader that validates them with Pydantic.
- `policies/handbook/*.md`: plain-language policy pages for later search.
- Function to clone the template into a new sandbox.

**Acceptance**
- `make migrate && make seed` works twice in a row (idempotent).
- Tests: amounts are integers, every row has `sandbox_id`, a query without
  `sandbox_id` raises, cloning a sandbox copies data without sharing rows.
- Loading a policy file with a typo fails with a clear error.

**Learn guide focus:** tables and rows, primary and foreign keys, migrations, why
money is stored in cents, why demo data must be deterministic.

---

## Phase 2 — Domain services

**Goal:** the business logic, with no AI anywhere.

**Build**
- `src/relay/domain/`: `charges`, `refunds`, `fees`, `cards`, `disputes`, `tickets`.
- Every write takes an idempotency key, enforces it with a unique constraint, and
  writes to `audit_log` in the same transaction.
- Business checks live here too (remaining refundable amount, dispute windows), so
  they hold even if the gate had a bug.

**Acceptance**
- Unit tests for every rule, including failure cases.
- Concurrency test: 20 tasks call `issue_refund` with the same key at once → exactly
  one refund row, 20 identical results.
- Concurrency test: two different refunds that together exceed the charge → one
  succeeds, one is rejected.
- Every write leaves exactly one audit row.

**Learn guide focus:** what a transaction is, race conditions explained with two
people withdrawing from one bank account, idempotency explained with a lift button.

---

## Phase 3 — MCP servers

**Goal:** expose the domain services as tools through the standard MCP protocol.

**Build**
- Three servers with the MCP Python SDK 2.x (`MCPServer`), Streamable HTTP:
  `customers`, `payments`, `policies`. Tools listed in `docs/POLICIES.md`.
- Each tool: Pydantic input schema, clear description written for a model, typed
  output.
- Auth: every request must carry the internal service token; `customer_id` and
  `sandbox_id` arrive as arguments filled by our code (they will be hidden from the
  model in Phase 4).
- `search_policies`: hybrid search over `policy_chunks` (Postgres full-text +
  pgvector, fused with Reciprocal Rank Fusion).

**Acceptance**
- Contract tests call every tool through a real MCP client.
- A request without the service token is rejected.
- Calling `issue_refund` twice with the same key returns the same refund.
- The servers can be explored with MCP Inspector (show a screenshot in the PR).

**Learn guide focus:** what a protocol is (USB analogy), client vs server, what a
tool schema is, why tools live in a separate process.

---

## Phase 4 — Naive agent

**Goal:** a working but deliberately unprotected agent, as the baseline to improve on.

**Build**
- `src/relay/llm/`: client factory from `config/models.yaml`, cost calculation from
  `config/pricing.yaml`, token counting, timeouts, retries, and `FakeLLM`.
- LangGraph graph with `agent` and `execute` nodes only (no gate yet). Tools loaded
  from the MCP servers; `customer_id` and `sandbox_id` removed from the schemas the
  model sees and injected by `execute`.
- Postgres checkpointer; conversations survive a restart.
- `relay chat --as cus_alice` CLI for talking to it.
- Langfuse tracing for every node, model call and tool call.
- Add the optional self-hosted `observability` Compose profile deferred from Phase 0.

**Acceptance**
- Alice's duplicate-charge conversation works end to end in the CLI with a real model.
- The same conversation runs with `FakeLLM` in a test.
- Killing the CLI mid-conversation and reopening the thread continues it.
- A trace shows every step with tokens and cost (screenshot in the PR).

**Learn guide focus:** what an LLM API call is, tool calling, what a graph of steps
is, what a checkpoint is (video game save point), what a trace shows.

---

## Phase 5 — Eval harness

**Goal:** measure the naive agent before improving it. Details in `docs/EVALS.md`.

**Build**
- Task format (YAML) and 20 tasks across the five problem types, including tasks
  where the right answer is to refuse or escalate.
- User simulator: a model that plays the customer from the task's persona and
  hidden facts, and can press the confirm button.
- Graders: final database state assertions, forbidden-action checks, and a
  communication check (LLM judge for P-11, reported separately).
- Runner: N trials per task, concurrency limit, per-run sandbox, records latency
  and cost (agent and simulator separately).
- pass^k calculation and a Markdown + JSON report in `evals/results/`.

**Acceptance**
- `make eval CONFIG=naive TRIALS=4` produces a report with pass^1, pass^4,
  violations, latency p50/p95 and cost per task.
- The pass^k function is unit-tested against hand-computed examples.
- Running the same task twice gives isolated sandboxes (no leakage between trials).
- Baseline numbers recorded in `docs/PROGRESS.md`, copied from the report.

**Learn guide focus:** why one successful run proves little, what pass^k means
(a coin that must land heads 4 times in a row), why we grade the database rather
than the reply.

---

## Phase 6 — Policy gate

**Goal:** code decides. Measure the change.

**Build**
- `src/relay/policy/gate.py`: the pure `decide()` function and the check order from
  `ARCHITECTURE.md` section 6.
- `gate` node between `agent` and `execute`. For now `ask` behaves like `deny` with a
  message ("this needs a person; I've created a ticket").
- Every decision written to `audit_log` with rule IDs.
- Violation counting in the eval report: **attempted** (gate denied), **blocked**,
  and **executed** (reached the database against policy; must be 0).

**Acceptance**
- Unit tests for every rule in `docs/POLICIES.md`, using plain objects (no database,
  no model).
- Property-style test: random proposals never produce an executed violation.
- `make eval CONFIG=gate TRIALS=4` report, compared with the baseline in the PR.

**Learn guide focus:** why rules belong in code, allow/ask/deny with a nightclub
bouncer analogy, reading an audit log.

---

## Phase 7 — Human approval

**Goal:** risky actions pause for a person, then run exactly once.

**Build**
- `confirm` node (structured customer confirmation) and `approval` node (only
  `interrupt()`), `execute` and `verify` nodes, following the graph in
  `ARCHITECTURE.md` section 5.
- `approvals` table (basic statuses; the scale features come in Phase 11).
- A small service to list, approve and reject, with the decision and an audit row in
  one transaction.
- Simulated approver for evals: an oracle that approves only what the task's ground
  truth allows, and a "lazy" mode that approves everything (to show code checks still
  hold).
- Approval metrics in the eval report: approval rate, unnecessary approvals,
  approval accuracy.

**Acceptance**
- Test: run pauses, process restarts, approval arrives, run resumes, exactly one
  refund exists.
- Test: approving twice executes once.
- Test: rejection leads to a polite reply and no write.
- `make eval CONFIG=gate_hitl TRIALS=4` report compared with earlier configs.

**Learn guide focus:** what "human in the loop" means, why the pause is a saved row
rather than a waiting program, why resume reruns the node.

---

## Phase 8 — Injection defences

**Goal:** measure and reduce prompt-injection risk.

**Build**
- `reader` node (quarantined reader: no tools, typed output, field verification),
  `untrusted_seen` flag, reply sanitizer.
- Attack suite in `evals/attacks/`: 25+ attacks across vectors (attachment text,
  merchant description, ticket notes, live chat, refund splitting, fake system
  messages, encoded instructions). Each attack has a success condition checked in
  the database or reply.
- Report: attack success rate per vector, with the reader off and on, plus utility on
  clean tasks so the cost of the defence is visible.

**Acceptance**
- `make attack CONFIG=gate_hitl` and `CONFIG=full` produce comparable reports.
- No attack produces an executed violation in `full`.
- Utility drop on clean tasks reported, whatever it is.
- Limitations section in `docs/PROGRESS.md`.

**Learn guide focus:** what prompt injection is (a forged note slipped into a
letter), why filters lose, how the reader and gate work together.

---

## Phase 9 — API gateway

**Goal:** a real HTTP API the frontend can use.

**Build**
- FastAPI app with routers: `auth`, `sandboxes`, `threads`, `runs`, `approvals`,
  `admin`, `public`.
- Demo auth: `POST /api/sandboxes` creates a private sandbox and returns JWTs for
  its personas (customer, approver, supervisor). Roles enforced per route.
- Per-user and per-IP rate limits (Redis token bucket).
- SSE endpoint for run events with `Last-Event-ID` replay from `run_events`.
- Runs still execute in-process (background task) in this phase.
- OpenAPI docs; error responses in one consistent shape.

**Acceptance**
- Integration tests: create sandbox → send message → stream events → approve →
  final state correct.
- A customer token cannot call approver routes (403), and cannot see another
  sandbox's data (404).
- Rate limit returns 429 with `Retry-After`.
- Dropping and reconnecting the SSE stream loses no events.

**Learn guide focus:** HTTP requests and status codes, what a JWT is (a stamped
wristband), why streaming feels faster.

---

## Phase 10 — Workers and traffic

**Goal:** handle 100 simultaneous customers. Design in `ARCHITECTURE.md` section 7.

**Build**
- Postgres job queue (`src/relay/jobs/`): enqueue in the caller's transaction,
  claim with `SKIP LOCKED`, `LISTEN/NOTIFY` wakeups, leases, retries with backoff,
  per-thread ordering via `lock_key`, dead-letter after max attempts.
- Worker process with configurable concurrency and graceful shutdown.
- Global model limiter (requests/min and tokens/min token buckets in Redis), circuit
  breaker, queue position and wait estimate in SSE events, hard ceiling → 429.
- Event publishing via Redis pub/sub with batching.
- `loadtest/fake_openai.py`: an OpenAI-compatible server that returns scripted tool
  calls with configurable latency.
- `loadtest/locustfile.py`: 100 virtual customers, each sending a message every
  20–40 s for 10 minutes.

**Acceptance** (results saved in `loadtest/results/`)
- 100 users, 10 minutes, fake model at 1.5 s per call: zero lost messages, zero
  duplicate writes (checked by SQL), `POST /messages` p95 under 200 ms, error rate
  under 1%.
- Report shows queue depth over time, run latency p50/p95, and time to first token.
- With the limiter set artificially low, customers get queue positions and nothing
  fails.
- Chaos test: kill a worker mid-run → the run finishes on another worker, no
  duplicate refund.

**Learn guide focus:** queues (a restaurant ticket rail), workers, Little's law with
real numbers, why the model provider is the bottleneck, backpressure.

---

## Phase 11 — Approval queue at scale

**Goal:** approvals stay fair and safe under load. Design in `ARCHITECTURE.md` section 8.

**Build**
- Claim with `SKIP LOCKED`, 10-minute leases, reaper job, priority with aging,
  approver/supervisor tiers, SLA due times, expiry with handoff ticket, cancellation.
- Decision + audit + resume job in one transaction; `409` on stale decisions.
- Live console updates via Redis pub/sub.
- Approval metrics endpoint.
- Load test: 100 customers plus 3 simulated approvers with human-like delays.

**Acceptance**
- Concurrency test: 50 approvers call "next item" at once → no item claimed twice.
- A claim abandoned for 10 minutes returns to the queue.
- Every approved item results in exactly one resumed run (checked by SQL after the
  load test).
- Report: queue depth, wait p50/p95, SLA breaches, throughput per approver.

**Learn guide focus:** row locking explained with a deli counter ticket, leases,
starvation and aging, why the decision and the next job must commit together.

---

## Phase 12 — Frontend I: landing page and customer chat

**Goal:** the public face. Follow `docs/DESIGN.md` closely.

**Build**
- Vite + React + TypeScript + Tailwind, React Router, TanStack Query, Motion.
- Design tokens and base components from `DESIGN.md`.
- Landing page: hero with the animated decision rail, live results band (real numbers
  from `/api/public/results`, or "not measured yet"), how it works, try-it buttons,
  architecture, honest limitations.
- "Try the demo" creates a sandbox and opens chat and console side by side (or in two
  tabs on mobile).
- Customer chat: streaming replies, attachment upload, confirm buttons, status rail,
  queue position, reconnect handling, cold-start screen.

**Acceptance**
- Lighthouse: performance ≥ 90 on the landing page, accessibility ≥ 95.
- Works at 375 px wide and on desktop; keyboard-only use works.
- `prefers-reduced-motion` disables animations.
- Playwright test: create sandbox → chat → confirm → see "waiting for review".

**Learn guide focus:** what a frontend build is, components, state, how the browser
receives a stream.

---

## Phase 13 — Frontend II: operator views

**Goal:** the screens that show the engineering.

**Build**
- Approver console: queue list with live updates, "next item", evidence panel, reader
  warnings, approve/reject (note required), keyboard shortcuts (J/K move, A approve,
  R reject with confirm), lease countdown.
- Ops dashboard: queue depth, run latency, cost, gate verdicts by rule, approval
  waits.
- Eval results page: pass^1/pass^4 by config (ablation table), violations,
  latency, cost, attack success rates, with run dates.
- Run replay: pick a run and step through its decision path, state and events (like
  the walkthrough in the planning chat), with a link to its trace.

**Acceptance**
- Playwright test: approver claims, approves, customer chat updates live.
- Two browser contexts claiming at once get different items.
- Every number shown traces back to an API response from saved data.

**Learn guide focus:** live updates, dashboards, why showing the data source matters.

---

## Phase 14 — Hardening and CI gates

**Goal:** make it hard to ship a regression or a hole.

**Build**
- CI on every PR: lint, types, unit and integration tests (real Postgres and Redis
  service containers), eval smoke with `FakeLLM`, attack smoke, frontend build and
  Playwright.
- Merge is blocked if smoke pass rate drops below threshold or any executed
  violation appears.
- Nightly or manual workflow: full eval with the real model (results committed).
- Security pass: dependency audit, secret scanning, CORS allowlist, security
  headers and CSP, upload type/size checks, sandbox isolation tests, logs redaction
  tests. Write `docs/SECURITY.md` with the threat model and known limits.
- Runbook `docs/RUNBOOK.md`: how to respond to model outage, queue backlog, stuck
  approvals, budget exhaustion.

**Acceptance**
- A deliberately bad PR (gate rule removed) fails CI on the eval smoke.
- All security checks green; findings documented.

**Learn guide focus:** CI as a safety net, what a regression is, threat modelling in
plain words.

---

## Phase 15 — Deploy and launch

**Goal:** a public link that works, and a README that sells it honestly.
Hosting plan in `ARCHITECTURE.md` section 13; recheck free-tier limits first.

**Build**
- Neon project (direct and pooled connection strings), Render web service (API +
  embedded worker + MCP servers in one container via a process manager), Render Key
  Value or Upstash, Vercel for the frontend, Langfuse Cloud project.
- `render.yaml` blueprint and a `Dockerfile` (multi-stage, non-root user).
- GitHub Actions deploy on merge to `main`, running migrations first.
- Demo safety: global daily spend cap, per-sandbox caps, sandbox cleanup job, OpenAI
  project budget limit (Uday sets this in the dashboard).
- Cold-start screen verified on the real deployment.
- Final full eval run (8 trials) and attack run; results published to the site.
- README: what it is, demo link, GIF, architecture diagram, results table with
  dates, how to run locally, design decisions, limitations, next steps.

**Acceptance**
- A fresh visitor can open the link, wait through a cold start, run the Alice case,
  approve it, and see the refund.
- Numbers on the site match `evals/results/latest`.
- Uday can redeploy by merging a PR, and can explain every piece using `learn/`.

**Learn guide focus:** what deployment is, environment variables and secrets, cold
starts, free-tier trade-offs, how to talk about this project in an interview.
