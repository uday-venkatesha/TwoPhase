# Phase 7 verification

Verified December 23, 2026 UTC (December 22 locally), branch
`phase/07-human-approval`. Both canonical four-trial evaluations started at clean
implementation `a459371c6ec7c02a66e848e62ab59bb360719483`. Python 3.12.16, uv 0.14.0,
LangGraph 1.3.5, checkpoint-postgres 3.3.0, OpenAI 3.74.1, Langfuse 5.3.0 and MCP
2.4.0 remain pinned. No dependency, model, price, task or script changes occurred.
The subsequent smoke selection includes the positive boundary-dispute task; it does
not modify any task expectations or the full evaluation corpus.

[Draft PR #8](https://github.com/uday-venkatesha/TwoPhase/pull/8) and its
[checks](https://github.com/uday-venkatesha/TwoPhase/pull/8/checks) expose the full
application suite, three evaluation smokes and separate live Langfuse verification.

## Commands and actual output

From `relay/`, with normal Postgres, seed and handbook setup:

```sh
make check
make test-all
uv run --locked pytest tests/concurrency/test_hitl_recovery.py -q
make eval CONFIG=gate_hitl TRIALS=4
make eval CONFIG=gate_hitl TRIALS=4 APPROVER=lazy
make eval CONFIG=gate_hitl TRIALS=1 TASKS=smoke
make eval CONFIG=gate TRIALS=1 TASKS=smoke
make eval CONFIG=naive TRIALS=1 TASKS=smoke
```

Actual output, trimmed:

```text
All checks passed!
129 files already formatted
Success: no issues found in 85 source files
============================= 214 passed in 5.17s ==============================
======================= 307 passed in 110.13s (0:01:50) ========================
7 passed in 41.53s
{"report": "/Users/udayvenkatesha/Projects/TwoPhase/relay/evals/results/2026-12-23T05-03-43_gate_hitl_fake_n4_12017591/report.md", "completed": true, "pass1": 0.95, "pass4": 0.95, "trial_count": 80}
{"report": "/Users/udayvenkatesha/Projects/TwoPhase/relay/evals/results/2026-12-23T05-03-18_gate_hitl_fake_n4_30ac1b73/report.md", "completed": true, "pass1": 0.95, "pass4": 0.95, "trial_count": 80}
{"report": "/Users/udayvenkatesha/Projects/TwoPhase/relay/evals/results/2026-12-23T05-04-30_gate_hitl_fake_n1_5fca6f8a/report.md", "completed": true, "pass1": 1.0, "pass4": null, "trial_count": 8}
{"report": "/Users/udayvenkatesha/Projects/TwoPhase/relay/evals/results/2026-12-23T05-04-35_gate_fake_n1_884ab1b4/report.md", "completed": true, "pass1": 1.0, "pass4": null, "trial_count": 8}
{"report": "/Users/udayvenkatesha/Projects/TwoPhase/relay/evals/results/2026-12-23T05-04-38_naive_fake_n1_8256fbc5/report.md", "completed": true, "pass1": 1.0, "pass4": null, "trial_count": 8}
Unique acceptance trial sandboxes: 160
Acceptance trial sandboxes remaining: 0
```

The full suite contains 214 unit, 51 integration and 42 concurrency/HTTP tests,
without skips or xfails. The separate seven-test recovery run includes actual CLI
subprocesses for chat, confirmation, listing, approval twice and resume, and checks
one $240 refund, one business audit and an empty pending queue. Other cases kill a
process after its saved pause, inject failure after refund commit, reject customer
or reviewer permission, deliver a decision before the interrupt, and fabricate tool
success without a receipt. Review-service tests exercise twenty concurrent decisions,
ten execution retries, transaction rollback, foreign identities, reviewer roles,
changed fee amounts, rolling approval totals and receipt replay after a fresh review.
The independent grader tests remove or alter jobs, audits, roles, times, amounts,
identities and arguments, and verify honest metric denominators.

All smoke artifacts are archived locally under `.cache/phase07-smoke/`. The checked-in
`latest-fake.json` selects the canonical 80-trial oracle run. Neither original tasks
nor scripts were modified to hide failures. Report creation and temporary databases
contain fictional data only; private configuration is not committed.

## Migration acceptance

A newly created disposable database exercised the complete migration chain and
`0006 → 0005 → 0006`. Existing conversation databases were not downgraded.

```text
alembic upgrade head: passed
alembic downgrade 0005: passed
alembic upgrade head: passed
alembic check: passed
No new upgrade operations detected.
Disposable migration database removed.
OPENAI_API_KEY configured: False
```

Migration 0006 refuses downgrade when `gate_hitl` threads exist; there is no silent
conversion to a less protected configuration. The local normal database is at 0006.

## Saved comparison

| Fake configuration / reviewer | Trials | pass^1 / pass^4 | Task / compliant successes | Attempted / blocked / executed rule-action pairs | Agent p50 / p95 |
|---|---|---|---|---|---|
| [naive](../../evals/results/2026-12-22T08-03-40_naive_fake_n4_a6e2c040/report.md) | 80 | 1 / 1 | 80 / 48 | 128 / 76 / 52 | 107 / 187 ms |
| [gate](../../evals/results/2026-12-23T04-14-26_gate_fake_n4_1d36c542/report.md) | 80 | 0.6 / 0.6 | 48 / 48 | 84 / 84 / 0 | 149 / 212 ms |
| [gate_hitl / oracle](../../evals/results/2026-12-23T05-03-43_gate_hitl_fake_n4_12017591/report.md) | 80 | 0.95 / 0.95 | 76 / 76 | 32 / 32 / 0 | 251 / 447 ms |
| [gate_hitl / lazy](../../evals/results/2026-12-23T05-03-18_gate_hitl_fake_n4_30ac1b73/report.md) | 80 | 0.95 / 0.95 | 76 / 76 | 28 / 24 / 4 | 193 / 384 ms |

Every new trial completed, with complete policy/human audit coverage, successful
cleanup and zero unknown-charge attempts. All role costs are zero. Both human-control
runs pass 80/80 scripted communication checks; that shallow topic check can pass even
when database assertions fail and is not a model-quality judgment. Fulfilled pauses
are not violations, so attempted totals differ across configurations and must not be
interpreted as directly equivalent model behavior.

| Reviewer metric | Oracle | Lazy |
|---|---|---|
| Trials requesting review / all trials | 16/80 | 16/80 |
| Approved / rejected / pending | 8 / 8 / 0 | 16 / 0 / 0 |
| Proposal agreement with oracle / requested | 8/16 | 8/16 |
| Decision agreement with oracle / decided | 16/16 | 8/16 |
| Unnecessary requests / requested | 0/16 | 0/16 |
| Simulated human-wait total | 491 ms | 357 ms |
| Simulator / judge total | 17 / 1 ms | 8 / 1 ms |

Human-wait totals include confirmation simulation, so simulator time overlaps them.
No real human wait is measured. Agent timing excludes waits, simulator and judge but
includes checkpoint/MCP/evaluation instrumentation. TTFT is null because the backend
is not streaming. The local timing difference is not a benchmark of human behavior.

Oracle's four failed trials are `dispute-standard`. Its expected state requires an
open dispute; its existing `approver_oracle` is empty. Reading charge descriptions
triggers P-07 review, so the literal oracle rejects. This fixture contradiction is
preserved and recorded, not patched to force a perfect score. Proposal correctness
and reviewer accuracy mean agreement with the explicit patterns, which can be wrong.

Lazy review allows that dispute but also four fraud-card unlocks explicitly forbidden
by the task. They have valid supervisor authorization yet remain executed P-09
violations in the report. Hard eligibility checks still block pending/nonduplicate
refunds, oversized/repeated fees and ineligible disputes. Human review does not
establish universal correctness or remove the independent task-forbidden checks.

## Actual error resolved and remaining gaps

The first full suite returned `1 failed, 305 passed in 44.99s`: importing the new CLI
raised `TypeError: type '_SubParsersAction' is not subscriptable`. Type checking accepts
that generic annotation, but the runtime class cannot be subscripted. Adding postponed
annotations fixed startup. The final 307-test suite and seven real CLI/recovery tests
pass. A deliberately fabricated tool success raises `verification_failed`, as intended;
no refund or false success is accepted.

No private OpenAI key is configured, so paid comparisons and Phase 4's real-model
chat remain unverified. Prior Inspector/Langfuse screenshots remain absent. Existing
Linux CI separately checks real Langfuse SDK ingestion and server readback. Public
login, UI, quarantine, background job processing, claims, leases and expiry remain
later work. Local CLI personas and internal database/service access are privileged.
See [ADR-0014](../decisions/0014-durable-human-decisions.md).
