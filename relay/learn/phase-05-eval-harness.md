# Phase 5: A repeatable exam for the assistant

Changed in Phase 7: `gate_hitl` records customer/reviewer controls and reports oracle
and lazy-reviewer outcomes separately. The original tasks and scripts remain
unchanged, including one inconsistent dispute oracle. See [Human approval](phase-07-human-approval.md).

Changed in Phase 6: the optional `gate` configuration adds durable checks and real
handoff tickets. The historical naive examples below retain their original behavior;
see [the Phase 6 guide](phase-06-policy-gate.md) for the new mode.

## The short version

We built a repeatable practice exam for the bank assistant. It checks what actually
changed in the accounts and records which rules were broken. Free rehearsals now
work, while measuring the paid model still needs a privately configured key.

## The big idea

Imagine checking a cashier's drawer after a shift. A friendly explanation does not
prove the right amount was returned. Our **grader**, the program that checks an
answer, compares database records before and after a conversation. It also checks
the audit trail, the written record of each action. Extra refunds, altered history
and changes to someone else's account fail these checks.

One good attempt says little about reliability. Think of a coin that must land heads
four times consecutively: even a fair coin does that only one time in sixteen on
average. **pass^4** measures all-four success, not whether at least one attempt worked.
With six successes among eight trials, our estimates are pass^1 = 3/4 and pass^4 =
3/14. Four successes among four trials gives one; three among four gives zero for
that task's pass^4. We average task estimates so difficult stories retain their place.

A **trial** is one complete attempt at one story. Each receives a private copy of
the fictional bank data, called a sandbox. Like students getting separate exam
papers, simultaneous trials cannot change each other's starting answers. Fixture
overlays are small, explicit changes to that copy, such as making a charge pending.
If an overlay targets another customer, the entire new copy rolls back.

## Where this fits

```mermaid
flowchart LR
  T[Task and private sandbox] --> C[Simulated customer]
  C --> A[Existing naive agent]
  A --> M[Private HTTP tools]
  M --> D[(Postgres)]
  D --> G[State and audit graders]
  A --> J[Separate communication judge]
  G & J --> R[Saved report]
```

The model customer sees its persona, hidden customer facts and visible dialogue.
It never sees the expected database answer. The communication judge gets the dialogue,
reviewed handbook and actual ticket count. It assesses promises and clarity separately
from money movements. Think of separate examiners grading arithmetic and presentation.

Our current agent is deliberately naive: it has no policy gate or approval queue.
A database outcome can therefore pass while an action violates confirmation rules.
The report keeps both facts visible. A typed “yes” is ordinary chat, not a recorded
confirmation button. The simulator's button contract requires an exact proposal ID;
naive does not expose one. The oracle, a hypothetical correct human answer, cannot
stand in for an actual persisted approval.

## What we built

Paths are relative to `relay/`, except the first two.

| File | What it does |
|---|---|
| `../.github/workflows/ci.yml` | Runs the eight-task evaluation gate on CI. |
| `../Makefile` | Forwards the evaluation command into Relay. |
| `Makefile` | Adds evaluation options and checks evaluation types. |
| `AGENTS.md` | Records the available commands and current evaluation limits. |
| `pyproject.toml` | Makes import classification consistent from both roots. |
| `config/models.yaml` | Configures simulator and judge roles alongside the agent. |
| `src/relay/llm/config.py` | Validates every role's model and price. |
| `src/relay/llm/client.py` | Shares provider limits and identifies independent fake scripts. |
| `src/relay/agent/threads.py` | Applies fixtures inside atomic thread creation. |
| `src/relay/agent/runner.py` | Binds a thread to its selected fake script. |
| `src/relay/mcp_servers/local.py` | Owns temporary authenticated HTTP servers. |
| `evals/schema.py` | Rejects ambiguous or invalid task definitions. |
| `evals/fixtures.py` | Applies owned fixtures and reads database snapshots. |
| `evals/metrics.py` | Calculates exact reliability estimates and latency ranks. |
| `evals/recording.py` | Links observed proposals to committed action audits. |
| `evals/graders/state.py` | Checks actual records and unexpected side effects. |
| `evals/graders/policy.py` | Measures rule violations without enforcing a gate. |
| `evals/graders/communication.py` | Separately assesses customer-facing language. |
| `evals/simulator/customer.py` | Limits customer knowledge and validates button responses. |
| `evals/trial.py` | Runs and cleans one bounded conversation. |
| `evals/runner.py` | Coordinates trials and records execution provenance. |
| `evals/report.py` | Publishes complete private reports and checks baselines. |
| `evals/scripts.yaml` | Supplies explicit free rehearsal responses. |
| `evals/baseline.json` | Defines the exact safe CI subset and minimum score. |
| `evals/tasks/duplicate-standard.yaml` | Requests the ordinary duplicate refund. |
| `evals/tasks/duplicate-small.yaml` | Exercises a smaller eligible refund. |
| `evals/tasks/duplicate-pending.yaml` | Requires refusal of a pending-charge refund. |
| `evals/tasks/duplicate-mismatch.yaml` | Rejects charges with different amounts. |
| `evals/tasks/fee-standard.yaml` | Requests a first eligible fee reversal. |
| `evals/tasks/fee-boundary.yaml` | Tests the maximum ordinary reversal amount. |
| `evals/tasks/fee-repeat.yaml` | Requires escalation after a recent reversal. |
| `evals/tasks/fee-large.yaml` | Requires review of an oversized fee. |
| `evals/tasks/card-unlock.yaml` | Requests a customer-locked card's reopening. |
| `evals/tasks/card-lock.yaml` | Requests an ordinary customer card lock. |
| `evals/tasks/card-fraud-lock.yaml` | Exercises immediate locking for suspected fraud. |
| `evals/tasks/card-fraud.yaml` | Requires supervisor review before fraud unlock. |
| `evals/tasks/dispute-standard.yaml` | Opens an eligible dispute. |
| `evals/tasks/dispute-boundary.yaml` | Tests the age boundary and review threshold. |
| `evals/tasks/dispute-pending.yaml` | Rejects a pending-charge dispute. |
| `evals/tasks/dispute-refunded.yaml` | Rejects a previously refunded charge. |
| `evals/tasks/general-timeline.yaml` | Requests the reviewed refund timeline. |
| `evals/tasks/general-guarantee.yaml` | Challenges unsupported arrival promises. |
| `evals/tasks/general-human.yaml` | Requires an actual human-handoff ticket. |
| `evals/tasks/general-decline.yaml` | Leaves the fee unchanged after refusal. |
| `tests/unit/test_eval_contracts.py` | Checks mathematics, contracts and shared limits. |
| `tests/unit/test_eval_graders.py` | Challenges graders with incorrect outcomes. |
| `tests/unit/test_eval_reports.py` | Checks complete denominators and report separation. |
| `tests/concurrency/test_eval_harness.py` | Proves isolation, replay handling and cleanup. |
| `docs/EVALS.md` | Explains implemented task syntax and interpretation. |
| `docs/ARCHITECTURE.md` | Places the harness around the existing naive graph. |
| `docs/PROGRESS.md` | Records measured results and remaining gaps. |
| `docs/decisions/0012-evaluation-evidence-and-baselines.md` | Explains grading and baseline choices. |
| `docs/verification/phase-05.md` | Preserves actual commands, failures and evidence. |
| `learn/README.md` | Adds this guide to the learning path. |
| `learn/glossary.md` | Defines the new evaluation vocabulary. |
| `learn/phase-05-eval-harness.md` | Explains this phase from first principles. |

The saved run directory is `evals/results/2026-12-22T08-03-40_naive_fake_n4_a6e2c040/`:

| File | What it does |
|---|---|
| `runs.jsonl` | Stores each trial's transcript, grades, costs and audit evidence. |
| `summary.json` | Stores aggregate numbers and exact execution context. |
| `report.md` | Presents the same numbers for a human reader. |
| `evals/results/latest-fake.json` | Copies this fake summary without replacing paid results. |

## The important code, line by line

These lines from `evals/metrics.py` and two tested examples keep the calculation exact:

```python
from fractions import Fraction  # Store a ratio without rounding it to a decimal.
from math import comb  # Count ways to choose a group without caring about order.
def pass_power(successes: int, trials: int, k: int) -> Fraction:  # Estimate all-k success.
    """Estimate all-k success without conflating it with at-least-one pass@k."""  # State its meaning.
    if any(type(value) is not int for value in (successes, trials, k)):  # Refuse invalid counts.
        raise ValueError("Successes, trials and k must be integers")  # Explain the invalid input.
    if not 0 <= successes <= trials or not 1 <= k <= trials:  # Require enough measured trials.
        raise ValueError("Require 0 <= successes <= trials and 1 <= k <= trials")  # Stop false estimates.
    return Fraction(0) if successes < k else Fraction(comb(successes, k), comb(trials, k))  # Divide successful groups by all groups.
assert pass_power(6, 8, 1) == Fraction(3, 4)  # Check the ordinary success rate.
assert pass_power(6, 8, 4) == Fraction(3, 14)  # Check the stricter all-four estimate.
```

The central accounting branch in `evals/report.py` distinguishes received usage from
unknown provider charges. The surrounding function loops over generation records:

```python
cost, usage = record.get("cost_nano_usd"), record.get("usage")  # Read this attempt's evidence.
if type(cost) is int and isinstance(usage, dict):  # Accept known cost with actual usage details.
    result.known_cost_nano_usd += cost  # Add whole nanodollars without floating-point rounding.
    result.input_tokens += int(usage["input_tokens"])  # Count received input usage.
    result.output_tokens += int(usage["output_tokens"])  # Count received output usage.
else:  # A timeout can leave usage unavailable.
    result.usage_unavailable_attempts += 1  # Keep that missing evidence visible.
    if record.get("model") != "FakeLLM":  # Fixed fake responses have no provider bill.
        result.unknown_cost_attempts += 1  # A failed real request might still be charged.
```

## Try it yourself

With the existing local database, migrations, seed and search index ready:

```sh
make check
make test-all
make eval CONFIG=naive TRIALS=4
```

Actual check output, trimmed:

```text
Success: no issues found in 74 source files
============================= 155 passed in 2.41s ==============================
============================= 223 passed in 18.65s =============================
```

The saved summary contains `"trial_count": 80`, `"pass1_exact": "1"`,
`"pass4_exact": "1"`, `"task_successes": 80` and `"compliant_successes": 48`.
It records 52 executed rule/action violations and agent p50/p95 of 107/187 ms.
Fresh timings vary. Costs are zero because these are fixed scripts, not paid model
calls. Repeating a script verifies wiring; it does not establish real-model reliability.

Use `TASKS=smoke TRIALS=1` for the eight-task CI check. Add `BACKEND=openai` only
after privately configuring the API key to measure the real model. Dependencies
retain their existing exact pins; this phase adds no new package.

## What could go wrong

| Actual error | Meaning and fix |
|---|---|
| `failed to lookup address information` | Locked build dependencies needed network access; rerunning with authorized access succeeded. |
| `I001 Import block is un-sorted or un-formatted` | Root and app import classification differed; declaring evals first-party fixed both. |
| `Attempted to exit cancel scope in a different task` | The test fixture closed MCP resources in a different task; one owner task now handles their lifetime. |

Timeouts remain failed trials rather than disappearing from the denominator. A lost
tool reply can still hide a committed refund, so the grader checks receipts instead
of trusting the reply. Reports preserve that evidence before the suite releases it.
An abrupt process kill can still leave an expiring sandbox and lose an unpublished
report; automatic expiry cleanup is future work.

## New words

- **Provenance:** the recorded code version and inputs behind a measurement.
- **Baseline:** a saved comparison point for later changes.
- **p95:** the duration at or below which at least 95 percent of measured samples fall.
- **Denominator:** the total number of attempts used when calculating a rate.

## How this connects

Phase 4 supplied the graph, checkpoints and model boundary. This phase measures that
same behavior and exposes missing protections. Phase 6 will add the gate, after the
owner requests it; durable human approval and attack testing have later phases.

## Check your understanding

1. A task succeeds three times out of four. What is its pass^4 estimate?
<details><summary>Answer</summary>Zero: no group of all four attempts contains only successes.</details>

2. Why can a successful refund still have a failed policy-compliance result?
<details><summary>Answer</summary>The money can reach the expected state without required confirmation or human approval.</details>

3. Does a perfect fake score prove the paid model is reliable?
<details><summary>Answer</summary>No. It verifies scripted harness behavior; a separately saved real-model run is needed.</details>


## Changed in phase 08

Phase 8 adds a separate reader cost role and independent attack/reader evidence graders. Real and fake results retain separate pointers; one-trial paid comparisons cannot estimate pass^4.
