# Progress

The coding agent updates this file at the end of every phase. It's the first thing to
read when starting a new session.

## Current status

- **Current phase:** 3 — MCP servers (implementation verified; Inspector screenshot blocked)
- **Last merged phase:** 2 — Domain services, PR #3
- **Next step:** finish the Inspector screenshot and Phase 3 review; do not start Phase 4 yet.

## Phase log

| Phase | Status | PR | Learn guide | Notes |
|---|---|---|---|---|
| 0 Foundations | merged | [#1](https://github.com/uday-venkatesha/TwoPhase/pull/1) | [Guide](../learn/phase-00-foundations.md) | 17 tests at phase completion; clean clone and live services passed |
| 1 Data and policies | merged | [#2](https://github.com/uday-venkatesha/TwoPhase/pull/2) | [Guide](../learn/phase-01-data-and-policies.md) | 54 tests at phase completion; repeated migration/seed and clean setup passed |
| 2 Domain services | merged | [#3](https://github.com/uday-venkatesha/TwoPhase/pull/3) | [Guide](../learn/phase-02-domain-services.md) | 124 tests at completion; seven concurrency scenarios; fresh setup and migration round trip pass |
| 3 MCP servers | implementation verified; screenshot blocked | [draft #4](https://github.com/uday-venkatesha/TwoPhase/pull/4) | [Guide](../learn/phase-03-mcp-servers.md) | 158 tests; all fifteen tools over HTTP; Inspector CLI passes; visual acceptance remains open |
| 4 Naive agent | not started | | | |
| 5 Eval harness | not started | | | |
| 6 Policy gate | not started | | | |
| 7 Human approval | not started | | | |
| 8 Injection defences | not started | | | |
| 9 API gateway | not started | | | |
| 10 Workers and traffic | not started | | | |
| 11 Approval queue at scale | not started | | | |
| 12 Frontend I | not started | | | |
| 13 Frontend II | not started | | | |
| 14 Hardening and CI gates | not started | | | |
| 15 Deploy and launch | not started | | | |

## Measured results

Copy numbers here only from saved reports, with the report path.

| Config | pass^1 | pass^4 | Executed violations | p95 latency | Cost/task | Report |
|---|---|---|---|---|---|---|
| naive | | | | | | |
| gate | | | | | | |
| gate_hitl | | | | | | |
| full | | | | | | |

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

- The required Phase 3 Inspector UI screenshot is missing. Browser discovery returned
  `No browser is available` and an empty browser list. Automatic approval review rejected
  a separate Playwright/Chrome capture with a local Inspector credential. The PR remains
  draft; CLI verification is saved but does not replace the screenshot requirement.
- MCP servers authenticate an internal service token. They are private primitives,
  not public customer endpoints. Context validation checks persona relationships;
  the trusted caller supplies identity arguments, with model-side hiding due in Phase 4.
  Run lookups, structured confirmation, approval thresholds and untrusted-content
  review still require the planned policy gate and approval phases.
- Fraud unlocks always return `supervisor_required` until durable approvals exist;
  there is no boolean override. Communication judging and automatic handoff after
  a refusal belong to later orchestration. The ticket service itself works now.
- Retry receipts have no retention policy yet. Imported fixture actions have their
  business keys but no operation receipts; reusing those keys fails safely.
- Repository scoping is not row-level security. Raw database/session access is
  privileged. Services reject template writes, but direct administrative changes
  remain possible; repeated seeding does not repair manually changed templates.
- Demo services use `sandboxes.as_of` for eligibility and action times; lifecycle
  expiry uses actual UTC time. Expired-sandbox cleanup is not built yet.
- Conversations, attachments, confirmations, runs, approvals, jobs and checkpoints
  arrive with their owning features. Shared reviewed search chunks exist now.
- There is no working agent, customer API, product UI, chat-model client or tracing
  integration yet. Local embedding inference and the developer Inspector exist now.
- Redaction covers configured secret values, sensitive field names, connection
  credentials, bearer/API-key patterns and card-like numbers. It is not a complete
  detector for arbitrary or encoded secrets; callers must avoid logging sensitive payloads.
- Local `.env.example` credentials and loopback services are development defaults.
- Optional self-hosted Langfuse is deferred to Phase 4. No eval or load-test numbers
  have been measured; the results table intentionally remains empty.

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
