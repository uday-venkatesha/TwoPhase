# Progress

The coding agent updates this file at the end of every phase. It's the first thing to
read when starting a new session.

## Current status

- **Current phase:** 1 — Data and policies (implemented and verified; awaiting PR review)
- **Last merged phase:** 0 — Foundations, PR #1
- **Next step:** review Phase 1; merge and start Phase 2 when Uday says to continue.

## Phase log

| Phase | Status | PR | Learn guide | Notes |
|---|---|---|---|---|
| 0 Foundations | merged | [#1](https://github.com/uday-venkatesha/TwoPhase/pull/1) | [Guide](../learn/phase-00-foundations.md) | 17 tests at phase completion; clean clone and live services passed |
| 1 Data and policies | verified; awaiting review | [#2](https://github.com/uday-venkatesha/TwoPhase/pull/2) | [Guide](../learn/phase-01-data-and-policies.md) | 54 tests; repeated migration/seed and clean Postgres setup pass |
| 2 Domain services | not started | | | |
| 3 MCP servers | not started | | | |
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

## Known gaps and limitations

- Services and monetary concurrency guarantees arrive in Phase 2. Valid policies
  are configuration, not an implemented policy gate. Current audit events cover
  administrative provisioning; per-action auditing arrives with services.
- Repository scoping is not row-level security. Raw database/session access is
  privileged. Template immutability is an administrative convention; repeated
  seeding does not repair manually changed templates.
- Future demo services must use `sandboxes.as_of` for fixture eligibility, while
  lifecycle expiry uses actual UTC time. Expired-sandbox cleanup is not built yet.
- Conversations, attachments, confirmations, runs, approvals, jobs, checkpoints
  and search chunks arrive with their owning features.
- There is no working agent, API, UI, model client or tracing integration yet.
- Redaction covers configured secret values, sensitive field names, connection
  credentials, bearer/API-key patterns and card-like numbers. It is not a complete
  detector for arbitrary or encoded secrets; callers must avoid logging sensitive payloads.
- Local `.env.example` credentials and loopback services are development defaults.
- Optional self-hosted Langfuse is deferred to Phase 4. No eval or load-test numbers
  have been measured; the results table intentionally remains empty.
