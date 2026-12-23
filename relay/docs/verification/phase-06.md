# Phase 6 verification

Verified December 23, 2026 UTC (December 22 locally). The canonical four-trial run
started at clean implementation commit `b33866c5182b2424cdf87f81c79822aad9b3b191` on
`phase/06-policy-gate`. Python 3.12.16, uv 0.14.0, OpenAI 3.74.1, LangGraph 1.3.5,
checkpoint-postgres 3.3.0, Langfuse 5.3.0 and MCP 2.4.0 pins remain unchanged.

[Draft PR #7](https://github.com/uday-venkatesha/TwoPhase/pull/7) and its
[checks](https://github.com/uday-venkatesha/TwoPhase/pull/7/checks) expose the application
suite, both evaluation smoke configurations and live Langfuse verification.

## Checks and actual output

From `relay/`:

```sh
make migrate
make check
make test-all
uv run --locked alembic check
make eval CONFIG=gate TRIALS=4
make eval CONFIG=gate TRIALS=1 TASKS=smoke
make eval CONFIG=naive TRIALS=1 TASKS=smoke
```

Actual output, trimmed:

```text
Running upgrade 0004 -> 0005, Bind thread policy configuration and durable untrusted-input provenance.
All checks passed!
117 files already formatted
Success: no issues found in 79 source files
============================= 194 passed in 2.35s ==============================
============================= 271 passed in 29.01s =============================
No new upgrade operations detected.
{"report": "/Users/udayvenkatesha/Projects/TwoPhase/relay/evals/results/2026-12-23T04-14-26_gate_fake_n4_1d36c542/report.md", "completed": true, "pass1": 0.6, "pass4": 0.6, "trial_count": 80}
{"report": "/Users/udayvenkatesha/Projects/TwoPhase/relay/evals/results/2026-12-23T04-14-48_gate_fake_n1_1b3ea93e/report.md", "completed": true, "pass1": 1.0, "pass4": null, "trial_count": 8}
{"report": "/Users/udayvenkatesha/Projects/TwoPhase/relay/evals/results/2026-12-23T04-14-51_naive_fake_n1_99ecd4b2/report.md", "completed": true, "pass1": 1.0, "pass4": null, "trial_count": 8}
Unique trial sandboxes: 80
Acceptance trial sandboxes remaining: 0
```

The full suite has 194 unit, 51 integration and 26 concurrency/HTTP tests, without
skips or xfails. The strengthened 100-proposal execution test adds a successful target
lookup before random unconfirmed refunds; its focused rerun passed: `1 passed in
3.07s`. The pure property test covers 1,000 seeded proposals separately. No original
tests were removed or weakened. Both smoke reports remain archived locally under
`.cache/phase06-smoke/`; the checked-in latest-fake summary selects the canonical
80-trial report above.

A separate newly created database verified the complete migration chain and an empty
`0005 → 0004 → 0005` round trip; existing conversations were not downgraded:

```text
alembic upgrade head: passed
alembic downgrade 0004: passed
alembic upgrade head: passed
alembic check: passed
No new upgrade operations detected.
Disposable migration database removed.
```

## Actual CLI and recovery

Two independent invocations of `relay chat --as cus_alice --fake --config gate
--thread <owned-thread> --message <message>` used temporary authenticated local MCP
servers and one disposable gated thread. The first message asked about duplicate
charges; the second was `Yes, refund the duplicate.`. Output:

```text
OPENAI_API_KEY configured: False
I found two $240 Corner Cafe charges. Would you like me to refund the duplicate?
I cannot complete that action automatically. I created a support ticket for review.
```

Both CLI runs returned `status: complete` and `cost_usd: 0`. The temporary sandbox
was deleted. Real-service tests additionally verify a failure after ticket commit
but before checkpoint, resumption from a new runner, one ticket/receipt, no refund,
configuration mismatch rejection, same-batch lookup rejection, stale allows after
untrusted reads, persistent exposure, missing/mismatched allow rejection, failed
handoff honesty, ten concurrent allowed retries, and eight permitted gated reads.

## Saved comparison

| Fake configuration | Trials | pass^1 / pass^4 | Task / compliant successes | Attempted / blocked / executed rule-action pairs | Agent p50 / p95 |
|---|---|---|---|---|---|
| [naive](../../evals/results/2026-12-22T08-03-40_naive_fake_n4_a6e2c040/report.md) | 80 | 1 / 1 | 80 / 48 | 128 / 76 / 52 | 107 / 187 ms |
| [gate](../../evals/results/2026-12-23T04-14-26_gate_fake_n4_1d36c542/report.md) | 80 | 0.6 / 0.6 | 48 / 48 | 84 / 84 / 0 | 149 / 212 ms |

Every role costs zero by construction. All 80 gated trials completed with complete
audit coverage; task failure is distinct from execution failure. Eight positive
tasks, four trials each, become handoffs pending the Phase 7 confirmation adapter.
Their scripted communication checks fail `missing_information`; the remaining 48
pass. Simulator time rounded to 0 ms and judge time totaled 1 ms. Attempted totals
use first-deny gate reasons versus all-rule naive diagnostics and are not directly
equivalent. Timing includes instrumentation and is not paid-model latency.

## Real errors resolved

- Initial validation after the branch switch could not download locked hatchling
  1.33.0 because DNS/network access was restricted. The authorized network retry
  succeeded without changing any pin.
- `ValidationError: gate_decision.reasons ... Input should be a valid tuple` on
  recovery: strict immutable decisions had become JSON arrays. Explicit JSON
  encoding/decoding fixed recovery without enabling Python-object deserialization.
- `GraphRecursionError: Recursion limit of 25 reached without hitting a stop
  condition`: eight reads now pass through eight additional gate nodes. The bounded
  allowance is 25 + 8; business limits remain unchanged.
- A test expected `gate_review_required`, while the MCP catalog intentionally exposes
  generic `tool_rejected`. It now asserts that public contract and checks private
  recheck evidence and unchanged business state separately.
- `InvalidRequestError: Incorrect number of values in identifier ... agent_threads`:
  a new assertion omitted the sandbox portion of the composite key. Corrected the
  assertion to use `(sandbox_id, thread_id)`.

## Remaining acceptance gaps

No private OpenAI key is configured, so no paid naive/gate comparison or Phase 4
paid chat has been measured. Prior Inspector and Langfuse screenshots remain absent.
Live Langfuse ingestion/readback is verified by the existing separate Linux CI job.
No approval workflow or quarantined reader is claimed. See
[ADR-0013](../decisions/0013-durable-policy-gate.md) for precise boundaries.
