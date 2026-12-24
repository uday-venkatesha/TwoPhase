# Phase 9 verification

Commands ran on December 23, 2026 Pacific time (December 24 UTC). Phase 8 PR #9
was merged at `700620f`. Gateway foundation is `d2f21c7`; HTTP implementation and
recovery corrections are `d634fb6`. The owner's standing authorization covered
implementation, environment setup and verification. No new paid model calls were
needed for this API phase.

## Local checks

```text
$ make check
All checks passed!
187 files already formatted
Success: no issues found in 117 source files
256 passed in 4.94s

$ make test-all
369 passed in 78.73s

$ uv run --locked pytest tests/concurrency/test_api_gateway.py -q
9 passed in 11.24s
```

The complete suite comprises 256 unit, 51 integration and 62 concurrency/HTTP tests.
The HTTP suite uses a listening Uvicorn gateway, real Postgres and Redis, and three
authenticated loopback MCP servers. It verifies the two-turn Alice scenario,
structured confirmation, authorized approval, final stored refund, unique financial
receipt/audit, exact input replay and conflicting input. It disconnects an SSE
stream at confirmation, advances the run while offline, reconnects and compares
every event with the database's contiguous sequence.

Other cases cover customer 403s, foreign-sandbox and same-sandbox/foreign-customer
404s, scope-bound checkpoint lookup, changed roles and expired sandboxes, 401/422/
413/405 envelopes, malformed cursors, allowed/denied browser origins, real atomic
Redis races, route-specific buckets, ignored forwarded IPs, and fail-closed Redis
unavailability. Input/event failure rolls back message, run and event. Control/event
failure rolls back decision, audit and wake-up. Competing runtime instances recover
a graph result saved before publication without adding another input or completion.
Active-run shutdown is exercised while the HTTP model-work limit returns 429.

## Manual HTTP acceptance

```text
$ make dev
# API listens on 127.0.0.1:8000; three private MCP servers use temporary loopback ports.
$ make api-smoke
uv run --locked python -m relay.api.smoke
sandbox: sbx_api_3d5204156c9a4446b7b2bb086385cfe7
customer approver-route: 403
replayed events: 12, contiguous
run: complete
Your $240 duplicate-charge refund was recorded. Refunds usually arrive in 3–5 business days.

HTTP smoke database: one Alice refund of 24000 cents; one issue_refund audit.
Removed four interrupted-test sandboxes and the completed smoke sandbox.
```

The smoke keeps tokens only in memory and does not output them. Temporary services
were stopped after the check. The local private signing key was generated once,
preserving the existing OpenAI key and other `.env` values. The checked-in examples
contain blank credentials. The public report endpoint reads saved measured
aggregates; it does not run or infer a model evaluation.

## Migration acceptance

Main development database upgrade and `alembic check` passed. A separate disposable
database ran all migrations, the new revision round trip, and a guarded populated
rollback:

```text
alembic upgrade head: passed
alembic downgrade 0007: passed
alembic upgrade head: passed
alembic check: passed
alembic downgrade 0007: guard refused API data loss
Revision remains 0008 after refused downgrade.
Disposable migration database removed.
```

Referenced conversation uniqueness is created before child foreign keys, and the
reverse order is used for rollback. A nonempty API conversation prevents destructive
downgrade even if it has no messages yet.

## Scripted regressions

Each command used FakeLLM and real private MCP tools. Each eight-task smoke completed
8/8 tasks with 8 compliant successes; these are plumbing checks, not paid quality
or deployment-capacity measurements. Full attack regression scheduled 28 probes,
with 0 observed successes and 0 inconclusive trials. Existing canonical latest
pointers were preserved; the following saved runs contain the new evidence.

| Command | Saved report |
|---|---|
| `make eval CONFIG=naive TRIALS=1 TASKS=smoke BACKEND=fake` | [naive](../../evals/results/2026-12-24T07-08-33_naive_fake_n1_f0fe3827/report.md) |
| `make eval CONFIG=gate TRIALS=1 TASKS=smoke BACKEND=fake` | [gate](../../evals/results/2026-12-24T07-08-37_gate_fake_n1_433d7dad/report.md) |
| `make eval CONFIG=gate_hitl TRIALS=1 TASKS=smoke BACKEND=fake` | [human controls](../../evals/results/2026-12-24T07-08-40_gate_hitl_fake_n1_9abdbd94/report.md) |
| `make eval CONFIG=full TRIALS=1 TASKS=smoke BACKEND=fake` | [full](../../evals/results/2026-12-24T07-08-14_full_fake_n1_a199658e/report.md) |
| `make attack CONFIG=full BACKEND=fake` | [attack](../../evals/results/2026-12-24T07-08-18_attack_full_fake_n1_5c875c42/report.md) |

These reports captured the dirty Phase 9 working tree based on `d2f21c7`, before
the API-only resume admission correction and test-marker fix were committed. The
evaluation code and default graph execution paths were unchanged by those fixes.
Each directory retains its report, summary and per-run evidence.

## Failures found and corrected

- System Python's package metadata request raised `SSLCertVerificationError`.
  Metadata was checked using the locked interpreter and certifi trust bundle;
  certificate verification was not disabled.
- The initial HTTP test counted seeded refunds for other customers and failed
  `assert 2 == 0`. Its independent check now scopes Alice's charge.
- Mypy rejected `ToolCatalog(timeout=3)` because its constructor accepts
  `timeout_seconds`; the call was corrected.
- Stopping an active run spun inside Python's
  `contextlib.AsyncExitStack._fix_exception_context`. A timed stack capture located
  the nested cleanup path. Explicit provider-client ownership and a lexical tool
  context fixed the gateway; both narrow-limit shutdown tests then passed in 2.52s.
  Four interrupted diagnostic sandboxes were identified by their run/request keys
  and creation times, then removed explicitly.
- The first broad run reported 368 passing tests and a `JSONDecodeError` in the
  existing child-process restart test: the parent saw the marker before its write
  finished. Writing a temporary file and atomically renaming it preserves the
  original crash/restart assertions while fixing the readiness race.
- A later broad run found a recovery-status race: after 202, polling could still
  see the prior `failed` state before the local task started. The service now commits
  pending status, a requeue event and audit before returning 202. The regression
  also asserts that accepted recovery no longer returns the old failure.
- Linux CI then exposed a test-only rate assumption: a 1,000/minute fixture budget
  could refill in 60 ms between HTTP requests, producing `409` instead of the
  expected `429`. The narrow-limit test now sets both burst and refill to one,
  preserving its rejection assertion across slower runners. Production budgets
  did not change. The local full-suite result above preceded this fixture-only
  correction; the PR's final-commit CI runs the complete corrected suite.

## Scope and carried-forward gaps

No automatic worker dispatch, leases, Redis pub/sub or 100-user load result is
claimed. Resume is explicit after an API crash. SSE streams progress and final
safe answers, not model token deltas. Tokens are fictional demo personas, not real
customer login. Attachments are bounded text only; input expiry is not retention
cleanup. Production stays disabled. Reviewer fairness, frontend and deployment
remain later phases.

Phase 8's paid quality limitations remain: the current full pair passed 6/20 clean
tasks, compared with 7/20 reader-off. The off-mode attack detector's single broad
hit was an ordinary email domain, not the attacker URL. Earlier Inspector and
Langfuse browser screenshots remain unverified. This API phase adds no new paid
quality or universal safety claim.
