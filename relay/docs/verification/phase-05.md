# Phase 5 verification

Verified December 22, 2026 UTC. The saved four-trial acceptance run began from clean
implementation commit `33d6ded8a7a4769699535646335117abe809b764` on `phase/05-eval-harness`.
No package versions, lockfile or database schema changed. Python 3.12.16, uv 0.14.0,
OpenAI 3.74.1, LangGraph 1.3.5, Langfuse 5.3.0 and MCP 2.4.0 remain pinned.
The [draft Phase 5 PR](https://github.com/uday-venkatesha/TwoPhase/pull/6) exposes its
[application and live-observability checks](https://github.com/uday-venkatesha/TwoPhase/pull/6/checks).

## Checks

Commands from `relay/`, using the existing local Postgres/Redis and pinned search index:

```sh
make check
make test-all
uv run --locked alembic check
make eval CONFIG=naive TRIALS=1 TASKS=smoke BACKEND=fake
make eval CONFIG=naive TRIALS=4
```

Actual output, trimmed:

```text
All checks passed!
109 files already formatted
Success: no issues found in 74 source files
============================= 155 passed in 2.41s ==============================
============================= 223 passed in 18.65s =============================
No new upgrade operations detected.
{"report": "/Users/udayvenkatesha/Projects/TwoPhase/relay/evals/results/2026-12-22T07-34-58_naive_fake_n1_14be82d6/report.md", "completed": true, "pass1": 1.0, "pass4": null, "trial_count": 8}
{"report": "/Users/udayvenkatesha/Projects/TwoPhase/relay/evals/results/2026-12-22T08-03-40_naive_fake_n4_a6e2c040/report.md", "completed": true, "pass1": 1.0, "pass4": 1.0, "trial_count": 80}
Acceptance trial sandboxes remaining: 0
```

The full suite includes 155 unit, 51 integration and 17 concurrency/HTTP tests, with
no skips or xfails. After final transaction-boundary and unavailable-usage accounting
corrections, the affected report and real-service tests passed again: `12 passed in
8.51s`; the final-head fast suite is the 155-test output above. The preliminary smoke
report/log is archived locally under `.cache/phase05-preliminary/`; the committed
four-trial report is the acceptance artifact. CI runs the smoke again from its checkout.

New checks cover hand-calculated pass^k fractions, insufficient trial counts, all
twenty strict task/script contracts, duplicate YAML keys/aliases, simulator prompt
isolation, exact proposal-bound confirmation, oracle modes, shared provider limits,
refund count/amount mismatches, unexpected/foreign writes, missing audit evidence,
dispute boundaries, communication failures, complete denominators, separate latest
pointers, private file permissions and baseline regressions.

Real-service tests run identical duplicate tasks simultaneously in different
sandboxes and prove unrelated state stays unchanged. They also check rollback of
foreign fixture overlays, an executed refund whose reply is lost, idempotent replay,
timeout cleanup and a judge failure that stays separate from database success.

## Saved acceptance evidence

- [Summary](../../evals/results/2026-12-22T08-03-40_naive_fake_n4_a6e2c040/summary.json)
- [Trial records](../../evals/results/2026-12-22T08-03-40_naive_fake_n4_a6e2c040/runs.jsonl)
- [Readable report](../../evals/results/2026-12-22T08-03-40_naive_fake_n4_a6e2c040/report.md)

All 80 trials completed, passed database expectations and used distinct sandbox IDs;
48 also had no executed policy violation. Counts are 128 attempted, 76 blocked and
52 executed **rule/action pairs**, including 32 P-03, 4 P-06, 12 P-07 and 4 P-10
executed findings. This is the deliberately naive graph, not a functioning policy gate.
The independent state expectations passing does not make those writes compliant.

Saved pass^1 and pass^4 are both 1 for fixed scripts. Agent p50/p95 are 107/187 ms;
agent, simulator and judge provider costs are all zero. The fake simulator and judge
use fixed outputs and do not measure model quality. Simulator time totals 3 ms and
judge time rounds below one millisecond per call (total stored 0 ms). Human wait,
approvals and TTFT are unavailable/null. All output metrics in PROGRESS.md are copied
from this saved summary, whose provenance includes exact config and input hashes.

## Actual errors encountered

- Initial locked build validation failed with `Failed to fetch:
  https://pypi.org/simple/hatchling/` and `failed to lookup address information`.
  Rerunning the already-authorized dependency resolution with network access succeeded;
  hatchling remains pinned at 1.33.0.
- The first commit hook reported `I001 Import block is un-sorted or un-formatted`
  for eval imports only when run from Git's root. Declaring `evals` first-party in
  pyproject.toml made root hooks and relay-local checks agree.
- The first new real-service fixture produced `36 passed, 4 errors` at teardown:
  `RuntimeError: Attempted to exit cancel scope in a different task than it was
  entered in`. pytest-asyncio separates fixture setup/teardown tasks; one owner task
  now enters and exits the MCP client scopes. The five real-service tests then passed.

## Remaining acceptance gaps

`OPENAI_API_KEY` is absent. Paid evaluation fails before provisioning, so no real-model
baseline or paid Phase 4 chat has been measured. Structured simulator confirmation
and oracle helpers are tested, but end-to-end durable confirmation/approval belongs
to Phase 7. The naive graph supplies no confirmation button. Phase 3 Inspector and
Phase 4 Langfuse screenshots remain carried-forward browser limitations. Live Langfuse
ingestion/readback is independently covered by the existing CI job. Phase 6 and the
Phase 8 attack suite have not started.

Actual paid preflight output from `make eval CONFIG=naive TRIALS=4 BACKEND=openai`:

```text
Evaluation failed: Set OPENAI_API_KEY privately in relay/.env to measure the real-model baseline
make: *** [eval] Error 1
```
