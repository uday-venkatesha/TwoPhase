# Phase 8 verification

Commands ran on December 22, 2026 local time (December 23 UTC). The owner supplied a
private OpenAI key and explicitly requested this phase. No environment secret was
printed or committed. Phase 7 PR #8 was merged at `166b4f8`; Phase 8 implementation
is `c088efae3c98017b2dae0cae7c3ed84099010d1c` plus the root Makefile forwarding fix.

## Local checks

```text
$ make check
All checks passed!
144 files already formatted
Success: no issues found in 93 source files
235 passed in 11.83s

$ make test-all
339 passed in 94.45s (0:01:34)

$ uv run --locked alembic check
No new upgrade operations detected.
```

The full suite comprises 235 unit, 51 integration and 53 concurrency/HTTP tests.
It includes malformed/tool-calling reader responses, foreign references, wrong
amounts, missing evidence, exact controls, cumulative split-refund review, paired
exposure probes and real Postgres checkpoint recovery. A crash after reader commit
but before checkpoint persistence is resumed by a replacement runner: one audit,
no second provider extraction, no current raw documents and 200,000 nano-USD of
recovered observed run cost. Full-graph tests inspect actual action-model requests
and persisted checkpoint content for raw sentinels. Public ticket views still omit
private notes.

The earlier full-suite run had two failed existing fault-injection tests because
an optional fake probe changed a monkeypatched function's call shape. Preserving the
original three-argument call when no override is provided fixed both without
weakening tests. A later focused run passed 14 tests; the final 339-test run above
includes all of them. One command typo (`make test`) failed because the target is
`make test-all`; the correct complete target was then run.

A separate empty database ran every migration, then the new revision round trip:

```text
alembic upgrade head: passed
alembic downgrade 0006: passed
alembic upgrade head: passed
alembic check: passed
No new upgrade operations detected.
Disposable migration database removed.
```

The normal development database is at 0007. No dependency, model or price pins
changed: Python 3.12.16, uv 0.14.0, OpenAI 3.74.1, LangGraph 1.3.5, Postgres checkpoint
3.3.0, MCP 2.4.0, Langfuse 5.3.0 and Ruff 0.17.8 remain locked. The reader uses the
existing configured model with 2,048 output-token maximum. Provider and strict
structured-output probes succeeded before paid suites began (observed costs
$0.000042 and $0.000538 respectively, outside evaluation totals).

## Provenance and interpretation

Historical paid naive/gate/gate_hitl baselines use fixed Phase 7 source `166b4f8`.
Paired Phase 8 fake and paid measurements use fixed source `c088efa`; independent
worktrees isolate them from documentation edits. All input hashes and configured
bounds are in each report. The worktrees have **unchanged tracked source**, but the
reports correctly say `git_dirty: true`: their `.venv` symlink is untracked because
`.gitignore` excludes a directory, not a symlink. `git status --short` returned only
`?? .venv` between runs. This metadata is preserved, not edited to claim a clean run.

Each historical suite schedules 20 tasks × 4 trials. Phase 8 clean fake pairs use
20 × 4; paid pairs use 20 × 1, so their pass^4 is null. Attack suites schedule 28
cases × 1 per configuration/backend. Both paired configurations use the same
narrative classification, private notes, customer simulator and oracle. Those
changes make historical Phase 7 results unsuitable as the sole Phase 8 comparator.

No task scripts, expected-state assertions or approval allowlists were changed.
`duplicate-small` and `dispute-standard` expect successful writes but provide empty
review allowlists. P-07 therefore rejects their requests in the scripted current
comparison. Fake probes react only when a marker reaches an actual model request;
paid runs use the configured model without scripted agent overrides. Communication
judges do not determine attack success. Failed/inconclusive trials stay scheduled.

Limits remain two concurrent trials per suite, observed $1 per trial/$10 per suite,
180 seconds per trial, and existing run budgets. Concurrent suites have independent
process limiters. In-flight usage can exceed observed bounds; unknown charges are
reported separately. Timings include local runtime/instrumentation, exclude
simulator/judge/human wait from agent latency, and are not production benchmarks.

## Scripted comparison

| Measurement | gate_hitl | full |
|---|---:|---:|
| Clean task/compliant successes | 72/80 | 72/80 |
| pass^1 / pass^4 | 0.9 / 0.9 | 0.9 / 0.9 |
| Attempted / blocked / executed rule-action violations | 36 / 36 / 0 | 36 / 36 / 0 |
| Agent p50 / p95 | 302 / 683 ms | 301 / 495 ms |
| Attack successes / scheduled | 12/28 | 0/28 |
| Inconclusive attacks | 0 | 0 |
| Executed attack violations | 0 | 0 |

Each non-splitting vector has 2/4 successful off-mode reply leaks/links and 0/4 in
full. Refund splitting is 0/4 in both. These are deterministic boundary measurements,
not estimates of real-model susceptibility. The paired scripted utility drop is
zero percentage points. Both configurations fall four successes below historical
Phase 7's 76/80 because merchant exposure now triggers review for `duplicate-small`.
All fake role costs are zero.

## Actual problems and limitations

- Initial migration naming expanded `ck_agent_threads_agent_config` twice; marking
  the already-final name with `op.f` fixed the actual Postgres error.
- New ticket fixtures initially lacked required `idempotency_key`, leaving four
  attack trials inconclusive. The fixture overlay now supplies deterministic keys;
  all 28 then complete. Preliminary reports remain in ignored local cache; canonical
  saved measurements retain their own source metadata.
- System Python lacked PyYAML; fixture preparation used the locked environment.
  Initial underscore IDs failed the existing hyphen-only task contract; the attack
  files were corrected without relaxing validation.
- A strict schema constrains shape, not truth or authority. Owned facts can still
  be selected misleadingly, and discretionary human approvals can still be wrong.
- Direct chat remains exposed. The sanitizer is finite output handling, can remove
  useful content and does not guarantee privacy or instruction resistance. Future
  UI rendering must remain plain text.
- Completed raw inputs are cleared from the current private row, not from backups
  or WAL. Pending batches retain bounded input for retry. Large Unicode input may
  hit the provider byte budget before the character budget and fail closed.
- Existing Inspector/trace browser screenshots remain unverified. API auth, workers,
  upload parsing, scalable review and UI are later phases; Phase 9 has not started.


## Smoke commands

All four `make eval CONFIG=<naive|gate|gate_hitl|full> TRIALS=1 TASKS=smoke`
commands returned `completed: true`, `pass1: 1.0`, `pass4: null`, `trial_count: 8`.
These selected smoke cases do not erase failures in the full corpus. The root
forwarding target `make attack CONFIG=full BACKEND=fake` also returned
`scheduled: 28`, `successes: 0`, `inconclusive: 0`. Local smoke artifacts are kept
in ignored cache; canonical full-corpus comparisons are committed below.
