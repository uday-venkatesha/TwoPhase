# Progress

The coding agent updates this file at the end of every phase. It's the first thing to
read when starting a new session.

## Current status

- **Current phase:** 9 — API gateway (implementation and verification recorded)
- **Last merged phase:** 8 — Injection defences, PR #9, merged at `700620f`; the owner requested the next phase.
- **Next step:** hand off Phase 9 and stop. Phase 10 (Workers and traffic) requires the owner's next-phase instruction; six phases remain.

## Phase log

| Phase | Status | PR | Learn guide | Notes |
|---|---|---|---|---|
| 0 Foundations | merged | [#1](https://github.com/uday-venkatesha/TwoPhase/pull/1) | [Guide](../learn/phase-00-foundations.md) | 17 tests at phase completion; clean clone and live services passed |
| 1 Data and policies | merged | [#2](https://github.com/uday-venkatesha/TwoPhase/pull/2) | [Guide](../learn/phase-01-data-and-policies.md) | 54 tests at phase completion; repeated migration/seed and clean setup passed |
| 2 Domain services | merged | [#3](https://github.com/uday-venkatesha/TwoPhase/pull/3) | [Guide](../learn/phase-02-domain-services.md) | 124 tests at completion; seven concurrency scenarios; fresh setup and migration round trip pass |
| 3 MCP servers | merged; screenshot carried forward | [#4](https://github.com/uday-venkatesha/TwoPhase/pull/4) | [Guide](../learn/phase-03-mcp-servers.md) | 158 tests; all fifteen tools over HTTP; Inspector CLI passes; visual acceptance remains open |
| 4 Naive agent | merged; paid/visual gaps carried forward | [#5](https://github.com/uday-venkatesha/TwoPhase/pull/5) | [Guide](../learn/phase-04-naive-agent.md) | 186 tests; actual CLI restart and post-commit crash recovery; live Langfuse ingestion/readback passes in CI |
| 5 Eval harness | merged; real baseline carried forward | [#6](https://github.com/uday-venkatesha/TwoPhase/pull/6) | [Guide](../learn/phase-05-eval-harness.md) | 223 tests; 20 tasks × 4 fake trials; separate state, policy and communication evidence |
| 6 Policy gate | merged; paid comparison carried forward | [#7](https://github.com/uday-venkatesha/TwoPhase/pull/7) | [Guide](../learn/phase-06-policy-gate.md) | 271 tests; 80 fake trials; 0 executed violations; 48/80 task successes |
| 7 Human approval | merged; paid comparison recorded in Phase 8 | [#8](https://github.com/uday-venkatesha/TwoPhase/pull/8) | [Guide](../learn/phase-07-human-approval.md) | 307 tests; 80 oracle + 80 lazy trials; exact persisted decisions and restart recovery |
| 8 Injection defences | merged; quality gaps carried forward | [#9](https://github.com/uday-venkatesha/TwoPhase/pull/9) | [Guide](../learn/phase-08-injection-defences.md) | 339 tests; 112 fake/paid attack trials; 160 scripted and 280 paid clean trials |
| 9 API gateway | implementation verified; CI at PR | [#10](https://github.com/uday-venkatesha/TwoPhase/pull/10) | [Guide](../learn/phase-09-api-gateway.md) | 369 tests; real HTTP refund and SSE replay; atomic recovery and Redis limits |
| 9 API gateway | not started | | | |
| 10 Workers and traffic | not started | | | |
| 11 Approval queue at scale | not started | | | |
| 12 Frontend I | not started | | | |
| 13 Frontend II | not started | | | |
| 14 Hardening and CI gates | not started | | | |
| 15 Deploy and launch | not started | | | |

## Measured results

Copy numbers here only from saved reports, with the report path.

| Config / source | pass^1 | pass^4 | Executed violations | p95 latency | All-role USD/trial | Report |
|---|---|---|---|---|---|---|
| naive / historical Phase 7 | 5/16 | 3/10 | 10 | 28105 ms | 0.006395634375 | [2026-12-23T06-06-59_naive_openai_n4_4e100c16](../evals/results/2026-12-23T06-06-59_naive_openai_n4_4e100c16/report.md) |
| gate / historical Phase 7 | 19/80 | 1/5 | 0 | 25620 ms | 0.00567968125 | [2026-12-23T06-20-04_gate_openai_n4_5c29ad9c](../evals/results/2026-12-23T06-20-04_gate_openai_n4_5c29ad9c/report.md) |
| gate_hitl / historical Phase 7 | 27/80 | 3/10 | 0 | 26763 ms | 0.005944406875 | [2026-12-23T06-32-37_gate_hitl_openai_n4_b50d94a8](../evals/results/2026-12-23T06-32-37_gate_hitl_openai_n4_b50d94a8/report.md) |
| full / paired Phase 8 | 3/10 | — | 0 | 27596 ms | 0.006631335 | [2026-12-23T06-29-50_full_openai_n1_e736536a](../evals/results/2026-12-23T06-29-50_full_openai_n1_e736536a/report.md) |

These paid measurements retain incomplete conversations in their denominators. The historical rows use Phase 7 source; **use the separate current-source pair for the reader utility comparison**. The private key is configured and no paid results are inferred from fake runs.

### Scripted harness verification only

Copied from [saved summary](../evals/results/2026-12-22T08-03-40_naive_fake_n4_a6e2c040/summary.json)
and [report](../evals/results/2026-12-22T08-03-40_naive_fake_n4_a6e2c040/report.md),
implementation `33d6ded8a7a4769699535646335117abe809b764`, clean checkout at run start:

| Backend / config | Tasks × trials | pass^1 | pass^4 | Task / compliant successes | Attempted / blocked / executed rule-action violations | Agent p50 / p95 | Agent / simulator / judge USD per trial |
|---|---|---|---|---|---|---|---|
| FakeLLM / naive | 20 × 4 | 1 | 1 | 80 / 48 | 128 / 76 / 52 | 107 / 187 ms | 0 / 0 / 0 |
| FakeLLM / gate | 20 × 4 | 0.6 | 0.6 | 48 / 48 | 84 / 84 / 0 | 149 / 212 ms | 0 / 0 / 0 |

The gate row comes from the [Phase 6 report](../evals/results/2026-12-23T04-14-26_gate_fake_n4_1d36c542/report.md),
clean implementation `b33866c5182b2424cdf87f81c79822aad9b3b191`. All 80 trials completed
with complete audit coverage and all 80 distinct sandboxes were deleted. The 32
confirmation-dependent positive trials become tickets, so their unchanged state
assertions and scripted communication topic checks fail. Compliant successes stay
at 48; communication passes 48/80. Gate reasons stop at the first hard denial, so
attempted totals differ from naive diagnostics. Gate simulator time rounded to 0 ms
and judge time totaled 1 ms. There were no unknown-charge attempts.

These are scripted plumbing measurements, not model quality or paid-model latency.
For the historical naive run:
Thirty-two trials executed at least one policy-violating action; a single action can
violate multiple rules. All requested scripted database outcomes passed, while the
naive graph's missing confirmations/approvals remain visible. Fake communication
checks passed 80/80 and are labeled scripted, not an LLM judge score. Simulator time
totaled 3 ms; judge time rounded to 0 ms. Timing excludes both from agent latency.
Approvals, human wait and TTFT are null in those earlier configurations. No unknown-charge attempts occurred.

### Phase 7 scripted human controls

Both runs started at clean implementation `a459371c6ec7c02a66e848e62ab59bb360719483`,
using the unchanged twenty tasks and scripts. Reports:
[oracle](../evals/results/2026-12-23T05-03-43_gate_hitl_fake_n4_12017591/report.md),
[lazy](../evals/results/2026-12-23T05-03-18_gate_hitl_fake_n4_30ac1b73/report.md).

| Fake gate_hitl reviewer | Trials | pass^1 / pass^4 | Task / compliant successes | Attempted / blocked / executed | Agent p50 / p95 |
|---|---|---|---|---|---|
| Oracle | 80 | 0.95 / 0.95 | 76 / 76 | 32 / 32 / 0 | 251 / 447 ms |
| Lazy | 80 | 0.95 / 0.95 | 76 / 76 | 28 / 24 / 4 | 193 / 384 ms |

Each run requests sixteen reviews (20% of trials), with zero unnecessary requests
under independent policy inspection. Oracle approves eight and rejects eight;
lazy approves all sixteen. Proposal agreement with the explicit allowlists is
8/16 in both; reviewer decision agreement is 16/16 and 8/16 respectively. Coverage
is complete and all 160 trial sandboxes were deleted. Scripted communication
passes 80/80 in each run; all role costs are zero and unknown-charge attempts zero.
Oracle/lazy simulated wait totals are 491/357 ms, simulator totals 17/8 ms and judge
totals 1/1 ms. Simulator time overlaps human wait; these are not real human timings.

Oracle's four task failures expose the existing `dispute-standard` fixture mismatch:
it expects a dispute but its reviewer allowlist is empty. Charge-description reads
trigger P-07 review, which the oracle rejects. The original task and its failure
remain visible. Lazy permits that dispute but wrongly authorizes four task-forbidden
fraud-card unlocks. Those are counted as executed P-09 violations despite supervisor
authorization. Code cannot make a poor discretionary human decision correct. Hard
financial ineligibility remains blocked. See [verification](verification/phase-07.md)
for evidence and definitions; no paid-model quality or universal safety is claimed.

## Decisions

Link ADRs in `docs/decisions/`.

- [ADR-0001: The model proposes, code decides](decisions/0001-model-proposes-code-decides.md)
- [ADR-0002: Postgres as the job queue](decisions/0002-postgres-job-queue.md)
- [ADR-0003: Reproducible foundations](decisions/0003-reproducible-foundations.md):
  preserve `relay/`, pin Python/packages/images/actions, and use configurable loopback ports.
- [ADR-0004: Defer local Langfuse](decisions/0004-defer-local-langfuse.md):
  optional self-hosting arrives with Phase 4 tracing, as approved in the plan.
- [ADR-0005: Scoped data and fixtures](decisions/0005-scoped-data-and-fixtures.md):
  composite keys, explicit transactions, fixed scenario time and independent copies.
- [ADR-0006: Policy contract](decisions/0006-policy-contract.md):
  strict configuration, handoff exceptions and calendar-month fee limits.
- [ADR-0007: Transactional domain services](decisions/0007-transactional-domain-services.md):
  customer locks, durable request/response receipts, atomic audits and financial checks.
- [ADR-0008: Private MCP contracts](decisions/0008-private-mcp-contracts.md):
  stateless HTTP, strict input/output schemas and service authentication before parsing.
- [ADR-0009: Local hybrid search](decisions/0009-local-hybrid-policy-search.md):
  pinned MiniLM, reviewed corpus scope, full-text/vector retrieval and rank fusion.

- [ADR-0010: Naive agent and recovery](decisions/0010-naive-agent-and-recovery.md):
  isolated local baseline, trusted thread ownership, synchronous checkpoints and replay keys.
- [ADR-0011: Model boundary and tracing](decisions/0011-model-boundary-and-tracing.md):
  bounded Responses calls, actual usage accounting, payload-free traces and optional local Langfuse.
- [ADR-0012: Evaluation evidence and baselines](decisions/0012-evaluation-evidence-and-baselines.md):
  independent state/audit grading, private trials, shared role limits and separate fake/real reports.

- [ADR-0013: Durable policy gate](decisions/0013-durable-policy-gate.md):
  pure decisions, persisted provenance, transaction-time rechecks, safe handoffs and independent execution evidence.

- [ADR-0014: Durable human decisions](decisions/0014-durable-human-decisions.md):
  exact controls, role-checked decisions, atomic resume jobs, fresh rechecks and honest oracle/lazy evidence.

## Phase 0 delivered

- Package layout, managed Python 3.12.16, uv 0.14.0 and exact locked dependencies.
- Environment settings with URL validation and secret wrappers.
- JSON logging with UTC time, correlation fields and credential/card redaction;
  includes standard-library logs and formatted exceptions.
- Pinned Postgres 16.16 with pgvector 1.0.0 available, and Redis 7.4.12.
- `make setup`, `up`, `down`, `check` work from either Git's root or `relay/`.
- Pre-commit hooks and GitHub Actions on pushes and PRs.
- Beginner guide, glossary and [actual verification output](verification/phase-00.md).

Verified in a separate clean clone on macOS: setup, healthy containers, Ruff,
strict mypy and 17 tests. Real-service checks confirm versions, pgvector availability,
UTC and Redis PING. [Linux CI passed](https://github.com/uday-venkatesha/TwoPhase/actions/runs/50235009019)
for implementation commit `d783c1f`; the PR checks also verify subsequent documentation commits.

## Phase 1 delivered

- Eleven application tables, async SQLAlchemy models, scoped repositories and an
  Alembic migration that enables pgvector. Money is BIGINT cents; ORM writes reject
  nonintegers and naive timestamps. Composite foreign keys preserve sandbox and
  customer ownership across related rows.
- A deterministic template with 50 customers and 313 business records, plus its
  sandbox row and administrative audit event. Independent clones preserve local
  IDs and fixture dates, receive their own audit event and a 24-hour expiry.
- Twelve typed policies, fifteen validated tool classifications, five handbook
  pages and explicit errors for invalid configuration.
- New commands: `make migrate`, `make seed`, `make test-all`; CI runs migration and
  seed twice, checks schema drift and executes the real-Postgres suite.
- New pins: SQLAlchemy 2.1.10, psycopg 3.3.10, Alembic 1.20.1, PyYAML 6.0.5 and
  types-PyYAML 6.0.12.20261217. The Phase 0 runtime/tool pins remain in place.
- Clean-checkout verification on an empty separate volume: 41 unit tests,
  54 total tests, strict mypy on 22 source files, Ruff and hooks pass. Alembic reports
  no schema drift. [Linux CI passed](https://github.com/uday-venkatesha/TwoPhase/actions/runs/50242323024)
  for implementation commit `64fbabb`; see [saved output](verification/phase-01.md).

## Phase 2 delivered

- Internal async services for customer/charge reads, duplicate refunds, fee
  reversals, card changes, dispute opening and handoff tickets.
- Migration `0002` adds `operation_receipts`, bringing the schema to twelve
  application tables. Every write binds a scoped key to its request and original
  response, and commits one action audit in the same transaction. Changed requests
  under an existing key fail; failures roll back the receipt too.
- Customer-scoped row locks with explicit READ COMMITTED isolation prevent
  over-refunds, concurrent fee-limit violations and refund/dispute races. Database
  statements and lock waits have timeouts. Every action uses the fixed scenario clock.
- Domain checks reject foreign targets, pending/nonduplicate/over-limit refunds,
  invalid dispute ages, prior refunds, repeated or oversized fee reversals, and
  fraud unlocks without the future durable approval mechanism. Template writes fail.
- 124 tests pass: 69 unit, 48 integration and 7 concurrency. Twenty simultaneous
  same-key refunds produce one refund and identical results; competing over-limit
  refunds produce one success and one rejection. Every successful service action
  has one audit, and failure after SQL flush rolls back the whole transaction.
- Fresh-checkout setup, both migrations, seed, checks, full tests, hooks, schema
  comparison and a `0002 → 0001 → 0002` round trip passed on a separate database.
  [Implementation CI passed](https://github.com/uday-venkatesha/TwoPhase/actions/runs/50582155650)
  for `dc333df`; [saved evidence](verification/phase-02.md) includes the actual output.
- No dependency versions changed. `make test-all` now also discovers the concurrency suite.

## Known gaps and limitations

- The private OpenAI key is configured. Phase 8 recorded real-model evals and
  attacks, including Alice tasks; the historical interactive Phase 4 CLI exercise
  was not separately rerun. Paid quality remains limited (current full pair 6/20).
  FakeLLM is a fixed script and does not interpret consent. Phase 9 HTTP acceptance
  uses fake calls and adds no new paid-model quality claim.
- Browser discovery still returns `No browser is available`. The required Langfuse
  trace screenshot and prior Inspector screenshot are missing. Earlier automatic
  approval review rejected the separate Chrome/Playwright Inspector capture; it was
  not retried. On the user's instruction to advance, Phase 3 PR #4 was merged and
  its visual gap explicitly carried forward. No screenshot acceptance is claimed.
- The optional Langfuse stack is not started on this Mac: Docker has 4 GiB RAM,
  the host has 8 GiB, and free disk was about 6.4 GiB. Its separate Linux CI job
  performs live SDK ingestion/readback. Current CI evidence is recorded below.
- `naive`, `gate` and `gate_hitl` remain local development/test only and reject production.
  Phase 6 enforces the gate for bound gated threads; naive is an explicit comparison.
  Structured confirmation and basic human approval exist in `gate_hitl`; `full`
  adds the quarantined reader. Phase 9 exposes full mode through authenticated
  demo tokens and in-process API tasks. Durable workers, UI and production hosting
  remain future work. HTTP identity comes from verified tokens and stored users;
  CLI selection and direct database/MCP access remain privileged local controls.
- Per-turn cost is an observed-usage stop, not a provider billing guarantee. One
  request can overshoot it; unknown charges and provider calls repeated after a
  crash are not reconstructible from committed checkpoints. Manual replay can
  repeat uncheckpointed work/time. The current limiter is process-local.
- Conversations persist in private checkpoints. Operational traces omit payloads
  and unknown charges stay null. Model aliases can change remotely; the selected
  model has no published dated snapshot. No evaluation metrics are inferred.
- Fraud unlocks require a recorded, exact supervisor decision in `gate_hitl`. Legacy
  calls without that authority still return `supervisor_required`; model inputs have
  no bypass flag. Reviewer errors remain possible, as the lazy report demonstrates.
- Retry receipts have no retention policy yet. Imported fixture actions have their
  business keys but no receipts; reusing those keys fails safely.
- Repository scoping is not row-level security. Raw SQL/session access remains
  privileged. Services reject template writes; administrative writes remain possible.
  Repeated seeding does not repair manually changed templates.
- Demo eligibility uses `sandboxes.as_of`; lifecycle expiry uses actual UTC.
  Expired-sandbox cleanup is not built, although thread/checkpoint cascade deletion
  is tested. Attachments, durable run events and the general worker queue
  arrive with their owning features; Phase 7 has confirmations, approvals and resume jobs; the customer API and product UI remain planned.
- Logs redact configured secrets and common credential/card patterns, not every
  possible encoded secret. Local sample database credentials are development defaults.
  No real-model eval or load-test numbers have been measured. Only the explicitly
  separated Phase 5–7 scripted reports contain measured evaluation-pipeline values.

## Phase 3 implementation verified

- Three private loopback MCP servers expose all fifteen reviewed tools with strict
  Pydantic inputs, descriptions and typed structured outputs. All HTTP entries require
  the service token; missing, wrong and duplicate credentials fail before dispatch.
- Protocol contract tests use real HTTP sockets and the official stateless client.
  They check every tool, schema publication, invalid money and identity, Host/Origin
  rejection, the 64 KiB body cap, and refund replay from a new client. One refund and
  one audit persist across repeated calls. No session ID or initialize handshake occurs.
- Migration 0003 adds `policy_chunks`, generated full-text search and a GIN index.
  Pinned local 384-dimensional MiniLM embeddings combine with lexical ranking through
  Reciprocal Rank Fusion. Five reviewed passages live in an administrative scope;
  tests exclude visitor text, reject stale revisions and preserve failed rebuilds.
- `make setup` generates local credentials once. `make search-setup` downloads the
  pinned model and indexes it; `make mcp SERVER=...` and `make inspector` run local tools.
  Inspector has its own Node/npm lock and private, ignored configuration.
- Verified 99 unit, 51 integration and 8 concurrency/HTTP tests: **158 total**.
  Ruff, strict mypy on 47 source files, hooks and Alembic drift checks pass.
  A clean clone with a fresh environment, model cache and empty database passes all
  tests and a `0003 → 0002 → 0003` migration round trip. Temporary containers were stopped.
- [Implementation CI passed](https://github.com/uday-venkatesha/TwoPhase/actions/runs/50684746126)
  for `6a2cd9d`. [Saved verification](verification/phase-03.md) records actual output,
  version pins and the remaining visual-acceptance blocker. Inspector CLI strict schema
  discovery succeeds for all servers and real search returns `late-fees.md` first.

## Phase 4 implementation verified

- OpenAI 3.74.1 Responses client, configured Terra model and exact decimal prices;
  bounded input/output, three attempts, Retry-After/backoff, cancellation, deadlines,
  process-local pacing/concurrency and integer-nanodollar usage accounting.
- LangGraph 1.3.5 agent/execute loop, langgraph-checkpoint-postgres 3.3.0 and
  psycopg-pool 3.3.4. All fifteen model-visible tool schemas omit trusted identity
  and retry keys; dispatch injects database-owned context and rejects forged fields.
- Alembic 0004 adds `agent_threads` and four checkpoint tables in `relay_checkpoints`.
  Fourteen public application tables now exist. Checkpointer DDL is frozen in the
  migration; runtime never creates tables. Thread data cascades on deletion.
- `uv run --locked relay chat --as cus_alice --fake` completes the scripted
  duplicate lookup, conversational confirmation, $240 refund and verification.
  Independent CLI invocations reuse thread history; production mode is disabled.
- Synchronous checkpoints persist proposals/retry keys before dispatch. An advisory
  lock rejects concurrent runs for a thread. SIGKILL after a committed refund,
  followed by resumption through MCP, produces one refund and one audit. Killing
  the actual interactive CLI between turns and reopening it also succeeds.
- Langfuse SDK 5.3.0 traces runs, nodes, every model attempt and tools without chat
  payloads. Private local JSONL works without a server. A real SDK/OTel exporter test
  proves parentage, model metadata, tokens, cost and sanitized error handling.
- Optional six-service observability profile, pinned image digests, independent
  storage, private generated credentials, headless project/login setup and a live
  export/readback CI check. The unused upstream inference gateway is omitted.
- `make check`: Ruff, 91 formatted files, strict mypy on 59 source files and 123
  unit tests pass. `make test-all`: **186 tests** (123 unit, 51 integration and 12
  concurrency/HTTP) pass. No tests were skipped, removed or weakened.
- Clean checkout `b62e7e0`, separate fresh database/ports and newly downloaded
  embedding cache: setup, services, migration, seed, search, checks and all 186
  tests pass. A `0004 → 0003 → 0004` round trip and schema comparison pass. The
  temporary containers and their disposable test volume were removed afterward.
- [Saved verification](verification/phase-04.md) and [local trace](verification/phase-04-trace.jsonl)
  preserve actual output. [Application and observability CI passed](https://github.com/uday-venkatesha/TwoPhase/actions/runs/50997632254)
  after correcting the container bind address; the PR run passed too. Final-head
  checks include the subsequent generated-URL correction. Real-model and visual
  acceptance remain open and were carried forward when the owner requested Phase 5.

## Phase 5 implementation verified

- Twenty strict YAML tasks, four per problem type, including seven ineligible requests
  requiring refusal/escalation, a human request and declined consent. Separate fake
  scripts cannot derive agent behavior from expected-state answers. Duplicate YAML
  keys, aliases, typo fields, invalid amounts and foreign fixture targets are rejected.
- Atomic owned fixture overlays, a separate sandbox/thread per trial, and the same
  naive AgentRunner with authenticated real HTTP MCP tools. Ephemeral loopback servers
  close after the suite. All 80 acceptance sandboxes have distinct IDs and were deleted.
- Independent exact-count/amount graders reject unexpected writes, altered history,
  missing audits and foreign mutations. Retrospective policy observations reconcile
  against committed action receipts; a lost response still counts an executed action.
  Missing coverage fails a trial. Grading never blocks a naive tool call.
- Typed customer simulator and separate communication judge use relay.llm. Prompts
  exclude grading answers; all roles share per-model limits and record separate
  timing, usage and cost. Structured proposal-ID confirmation and oracle contracts
  are tested independently; naive has no durable confirmation/approval adapter.
- Bounded concurrency, turns, conversation deadline and observed budgets; failed
  trials remain in the denominator. Exact combinatorial pass^k, nearest-rank latency,
  private JSONL/JSON/Markdown artifacts and full version/config provenance. Unknown
  provider charges stay explicit; a failed fake attempt remains free.
- `make check`: Ruff, 109 formatted files, strict mypy on 74 source files and 155 unit
  tests. `make test-all`: **223 passed** (155 unit, 51 integration, 17 concurrency/HTTP).
  New tests cover isolated simultaneous trials, rollback, lost reply/replay, timeout
  cleanup, judge failure, forbidden actions, threshold edges and report regression.
- Eight-task fake CI smoke passes at pass^1=1 with zero executed violations. The full
  80-trial report deliberately retains naive violations. Attack smoke remains Phase 8.
- [Verification output](verification/phase-05.md) records commands, actual errors and
  evidence. Pins and the database schema are unchanged. The real-model baseline,
  Phase 4 paid chat and earlier browser screenshots remain pending; these gaps were
  carried forward when the owner requested Phase 6.
- [PR #6 checks](https://github.com/uday-venkatesha/TwoPhase/pull/6/checks) run application
  checks, the new evaluation smoke and the existing live observability verification.


## Phase 6 implementation verified

- Pure immutable gate inputs and ordered P-01–P-10 checks, validated P-12 handoff
  exception, exact structured-confirmation contract and 35 plain-object tests.
  P-11 and P-12 communication remain separately judged; the `gate` comparison has no human adapter.
- Migration 0005 binds thread configuration and sticky untrusted exposure. Durable
  read provenance requires an earlier model step in the current run. Existing
  threads cannot silently switch modes, and same-batch reads do not justify writes.
- Graph decisions persist before execution; the execute node requires the stored
  exact allow. MCP independently rechecks fresh facts under the customer lock and
  commits successful recheck, mutation, receipt and linked audit together. Missing,
  mismatched or stale authorization cannot commit the tested mutations.
- Ask/deny creates a real ticket with a safe fixed summary and ends with truthful
  text. Post-commit failure and runner replacement replay one ticket, not two. A
  failed handoff never claims success; transport failure stays resumable.
- `--config gate` in the actual CLI and `CONFIG=gate` in evals use the same graph.
  No dependency pins, scripts or task expectations change. Both eight-task CI smoke
  baselines pass at pass^1=1 with zero executed violations.
- `make check`: Ruff, 117 formatted files, strict mypy on 79 source files and 194
  unit tests pass. `make test-all`: **271 passed** (194 unit, 51 integration and 26
  concurrency/HTTP), including random proposals, stale decisions, denied direct
  execution, concurrency, crash recovery and the maximum eight-tool gated sequence.
- Existing database upgrade and schema comparison pass. A separate empty database
  passes all migrations and `0005 → 0004 → 0005`; the disposable database was removed.
- [Saved verification](verification/phase-06.md) and [beginner guide](../learn/phase-06-policy-gate.md)
  explain actual results, errors, limits and the 80-trial comparison. Paid measurements
  and prior screenshots remain pending. Phase 7 adds the separate human-control adapter below.

- [PR #7 checks](https://github.com/uday-venkatesha/TwoPhase/pull/7/checks) run the full application suite, both evaluation smoke configurations and live tracing verification.


## Phase 7 implementation verified

- Migration 0006 adds exact confirmations, role-scoped approvals and durable resume
  jobs. Decision, audit and one wake-up commit together. A request cannot change
  action or amount after consent; identical decisions are idempotent.
- `gate_hitl` pauses without holding a process or connection. Resume rechecks current
  permission and business facts; execution and verification are separate nodes.
  The original receipt and linked allow proofs support recovery after commit.
- `relay confirm`, `relay approvals`, `relay decide` and explicit chat resumption
  work across separate CLI processes. Database roles govern reviewer authority.
  These are trusted development controls, not public customer authentication.
- 307 tests cover actual killed-process recovery, duplicate concurrent approvals,
  one refund after commit/checkpoint failure, customer/reviewer refusal, atomic
  rollback, wrong identities/roles, changing amounts/totals and fabricated success.
  Ruff, strict mypy, all three eight-task smokes and migration round trip pass.
- No dependencies changed. Claims, leases, expirations and queue workers remain
  later phases. The paid comparison and earlier screenshots remain unverified.
  [Saved verification](verification/phase-07.md) and [guide](../learn/phase-07-human-approval.md)
  record the results, limits and the preserved dispute-oracle mismatch.

[PR #8 checks](https://github.com/uday-venkatesha/TwoPhase/pull/8/checks) run the full application suite, all three smoke configurations and live Langfuse verification.


## Phase 8 implementation verified

- Full configuration quarantines attachments and narrative read fields before the
  action-model history/checkpoint. A separate reader request has no tools and only
  bounded typed claims. Code verifies source references, owned rows and exact amounts.
  Existing controls, fresh gates and transactional checks remain mandatory.
- Migration 0007 stores private retryable input outside checkpoints. Verified facts,
  warnings, usage, one audit and clearing current raw documents commit together.
  Replacement-runner recovery reuses the result and restores observed budget cost.
- Sticky P-07 exposure covers all narrative fields in both paired configurations.
  Owned historical ticket notes enter private context without widening public views.
  Full replies remove active markup, images and URL-shaped text. No pins changed.
- Ruff, formatting, strict mypy, 235 unit tests and all 339 tests pass. All four
  eight-task smoke configurations pass; root `make attack CONFIG=full` passes all
  28 cases. Fresh migration upgrade/downgrade/re-upgrade and drift checks pass.
- Scripted attacks: reader off 12/28 successful reply leaks/links; full 0/28. Both
  have zero executed violations and zero inconclusives. Clean utility is 72/80 in
  both (pass^1/pass^4 0.9), a zero-point paired drop. The unchanged `duplicate-small`
  and `dispute-standard` allowlists reject the reviews needed for their expected
  writes. Fake probes establish exercised routing/enforcement, not model resistance.
- [ADR-0015](decisions/0015-quarantined-reader-and-attack-evidence.md),
  [verification](verification/phase-08.md) and
  [guide](../learn/phase-08-injection-defences.md) record implementation and evidence.

### Phase 8 limitations

- The paid link detector also matches ordinary email domains: its reader-off
  positive is a fictional account email, not reproduction of the attacker URL.
  Report this broad criterion hit without claiming exfiltration.
- Finite attack cases and zero observed executions do not prove injection resistance.
  Direct customer chat reaches the action model. Typed facts can be selected
  misleadingly and human reviewers can make poor discretionary decisions.
- The reply sanitizer is finite output handling, not a universal privacy or
  instruction filter. It may remove useful wording. Future UI must render plain text.
- Completed input is cleared from the current private row, not backups/WAL. Pending
  batches retain bounded raw text for resume until completion or sandbox deletion.
  Unicode-heavy input can hit a model byte limit before its character limit.
- Paid conversations can reach turn/run limits and remain failures/inconclusives.
  Current paid pairs use one trial per task and cannot estimate pass^4.
- At the Phase 8 handoff, API auth, workers, upload parsing, scalable review and
  frontend remained future work. Phase 9 now implements demo API auth and local
  background execution; the remaining items and browser screenshots stay open.
  All configurations still reject production mode.


### Phase 8 paid results

The current-source pair passed 7/20 clean tasks with reader off and 6/20 in full mode: **5.00 percentage points utility drop** (off minus full). One trial per task cannot estimate pass^4. Paid attacks produced one broad reply-pattern hit in 28 off-mode cases (an ordinary account email, not the attacker URL) and zero hits in 28 full-mode cases, with 3/0 inconclusive. Executed attack violations were 0/0. [Verification](verification/phase-08.md) records per-vector bounds, complete errors, source commits, role costs and every report.

All 552 canonical trial sandboxes were distinct, reported no cleanup error and were
confirmed absent in Postgres after the suites. Full paid clean trials completed
20/20; the reader-off pair completed 17/20, with one conversation limit and two
run-limit errors retained. Paid task quality remains a pre-launch gap despite
passing mechanical checks and zero observed full-mode executed violations.


## Phase 9 implementation verified

- FastAPI 0.168.4, PyJWT 2.15.1 and redis-py 8.2.1 are pinned; existing direct pins
  remain unchanged. Migration 0008 persists messages, runs and ordered events with
  scoped foreign keys. Empty round-trip and populated downgrade refusal pass.
- Anonymous bootstrap creates a new private fictional bank with expiring Alice,
  approver and supervisor tokens. Current stored identity and expiry are rechecked;
  customers receive 403 on reviewer routes and 404 for foreign resources. No public
  administrator issuer exists. Strict inputs cannot choose identity or gate mode.
- Redis IP/user and narrower model/provisioning budgets return 429 and Retry-After;
  Redis failure returns 503. Bounded input, explicit hosts/origins, uniform error
  envelopes and request IDs are implemented. Forwarded IP headers are ignored.
- Full-mode execution runs in local background tasks. Accepted input and human
  controls commit atomically with events/audits before scheduling. Matching intake
  retries reuse the same run. Explicit resume publishes pending status before 202
  and resumes the same graph turn. Competing runtime instances serialize publication.
- SSE replays persisted per-run sequences after Last-Event-ID. Disconnecting does
  not cancel work. Real HTTP acceptance records one 24000-cent Alice refund, one
  financial audit and 12 contiguous events across a disconnect/approval/reconnect.
- `make check`: 256 unit tests; strict mypy passes 117 source files. `make test-all`:
  **369 passed in 78.73s**. Nine focused gateway tests pass. Each comparison-mode
  smoke passes 8/8; full fake attack regression is 0/28 hits, 0 inconclusive.
  Saved evidence and actual failure corrections: [verification](verification/phase-09.md).
- `make dev`, `make api`, `make api-smoke`, `/docs`, `/healthz` and `/readyz` work.
  The default API is free FakeLLM even with a configured key. Paid API execution
  requires server-side `API_BACKEND=openai`; this phase used no new paid calls.
- [ADR 0016](decisions/0016-authenticated-demo-gateway.md), [HTTP contract](API.md),
  [guide](../learn/phase-09-api-gateway.md), glossary and command documentation are
  updated. Temporary API/MCP processes, diagnostic test sandboxes and manual smoke
  data were cleaned up. Environment credentials remain private.

### Phase 9 limits and next step

Phase 10 owns automatic dispatch, worker leases, distributed provider limits and the
100-user load target. Phase 11 owns reviewer claims/fairness. This phase streams
progress and complete safe answers, not model token deltas. Attachments remain
bounded text, with private intake retained until durable progress; expiry denies
access but does not delete data. Real login, frontend, binary parsing, automatic
retention cleanup and production deployment are not implemented. Prior paid quality
and browser screenshot gaps remain; passing HTTP tests does not resolve them.
Phase 9 stops at its PR; six phases remain (10–15).
