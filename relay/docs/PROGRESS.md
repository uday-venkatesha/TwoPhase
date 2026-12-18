# Progress

The coding agent updates this file at the end of every phase. It's the first thing to
read when starting a new session.

## Current status

- **Current phase:** 0 — Foundations (implemented and verified; awaiting PR review)
- **Last merged phase:** none
- **Next step:** review and merge Phase 0; start Phase 1 only after Uday's explicit OK.

## Phase log

| Phase | Status | PR | Learn guide | Notes |
|---|---|---|---|---|
| 0 Foundations | verified; awaiting review | [#1](https://github.com/uday-venkatesha/TwoPhase/pull/1) | [Guide](../learn/phase-00-foundations.md) | 17 tests; clean-clone checks and live services pass |
| 1 Data and policies | not started | | | |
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

## Known gaps and limitations

- Phase 0 is not merged yet. Application tables, migrations and seeded data begin
  in Phase 1; pgvector is installed but not yet enabled by an application migration.
- There is no working agent, API, UI, model client or tracing integration yet.
- Redaction covers configured secret values, sensitive field names, connection
  credentials, bearer/API-key patterns and card-like numbers. It is not a complete
  detector for arbitrary or encoded secrets; callers must avoid logging sensitive payloads.
- Local `.env.example` credentials and loopback services are development defaults.
- Optional self-hosted Langfuse is deferred to Phase 4. No eval or load-test numbers
  have been measured; the results table intentionally remains empty.
