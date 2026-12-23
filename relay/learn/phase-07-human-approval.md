# Phase 07: Human approval

## The short version

The assistant can now save a request and wait for a person to decide. Closing or
restarting the program does not lose that request or pay the same refund twice.
We tested both careful and careless reviewers, and recorded where their decisions
helped or failed.

## The big idea

Imagine a repair shop that needs your permission before replacing a part. The
mechanic gives you a numbered quote showing the exact repair and price. Approving
that quote does not approve a different repair tomorrow. Our **structured
confirmation** works the same way: it records the action, amount, customer and
request identifier. Saying “yes” somewhere in chat does not identify that quote.

Some actions also need a staff reviewer. A **role** determines which requests that
reviewer may decide. Ordinary approvers handle their permitted tier; supervisors
handle higher authority. A supervisor's signature still cannot make someone else's
charge yours or turn an ineligible refund into an eligible one. The rules run again
immediately before the write, because facts can change while someone is deciding.

Waiting resembles leaving a numbered parcel at a collection desk. The parcel stays
on a shelf; an employee need not stand there holding it overnight. Here a
**checkpoint** saves the graph's position in Postgres. An **interrupt** ends the
current execution and returns its waiting status. A later process reads that saved
position and continues. No database connection stays occupied during human waiting.

The decision, its audit record and a **resume job** go into one transactional
envelope. Either all three commit or none do. Otherwise we could save approval but
forget to wake the waiting conversation. Phase 7 stores this job and consumes it
when the CLI or evaluator resumes; background workers and fair queue claims come
later.

## Where this fits

```mermaid
flowchart LR
  agent[Model proposes] --> gate[Code checks]
  gate -->|missing permission| prepare[Save exact request]
  prepare --> pause[Checkpoint interrupt]
  person[Customer or reviewer] --> decision[Decision + audit + resume job]
  decision --> pause
  pause -->|resume| gate
  gate -->|allow| execute[Write with original key]
  execute --> verify[Check receipt and real result]
```

Resuming reruns the paused node from its first line. Therefore our pause nodes only
interrupt and return; they never issue refunds or create requests. The execution
node uses the original **idempotency key**, the label identifying one operation.
After a crash, its receipt returns the earlier result. A separate verification node
checks that result against the receipt, permission evidence and actual account row
before the assistant can report success.

## What we built

Paths are relative to `relay/`; each listed file changed. No dependency pins changed.

| File | What it does |
|---|---|
| `src/relay/db/models.py` | Defines the three durable review tables. |
| `alembic/versions/0006_record_human_decisions_and_resume_jobs.py` | Creates them and guards downgrade. |
| `src/relay/db/domain_repository.py` | Carries internal reviewed authority. |
| `src/relay/domain/runtime.py` | Rechecks authorization beside the write. |
| `src/relay/domain/cards.py` | Requires supervisor authority for fraud unlocks. |
| `src/relay/policy/types.py` | Defines exact approval grants. |
| `src/relay/policy/gate.py` | Applies only covered soft permissions. |
| `src/relay/policy/human.py` | Resolves the displayed money amount. |
| `src/relay/policy/store.py` | Loads decisions and preserves original receipt authorization. |
| `src/relay/approvals/service.py` | Records decisions, audits and wake-ups atomically. |
| `src/relay/approvals/cli.py` | Exposes explicit local reviewer controls. |
| `src/relay/agent/threads.py` | Binds threads to `gate_hitl`. |
| `src/relay/agent/state.py` | Saves waiting and verification state. |
| `src/relay/agent/pause.py` | Interrupts without side effects. |
| `src/relay/agent/graph.py` | Routes confirmation, review, execution and verification. |
| `src/relay/agent/runner.py` | Resumes only a matching committed job. |
| `src/relay/agent/verify.py` | Checks committed business effects. |
| `src/relay/agent/cli.py` | Connects chat to the controls. |
| `evals/schema.py` | Supports an explicit fake-customer decline. |
| `evals/fixtures.py` | Includes permission evidence in snapshots. |
| `evals/graders/state.py` | Separates review rows from business outcomes. |
| `evals/graders/human.py` | Independently checks human permission and accuracy. |
| `evals/graders/policy.py` | Recognizes independently validated permission. |
| `evals/graders/gate_audits.py` | Distinguishes completed waits from blocked actions. |
| `evals/recording.py` | Records exact execution context. |
| `evals/trial.py` | Drives actual controls with simulated reviewers. |
| `evals/report.py` | Reports approval counts and denominators. |
| `evals/runner.py` | Selects configuration and reviewer mode. |
| `evals/baseline-gate_hitl.json` | Selects eight workflow smoke tasks. |
| `Makefile` | Exposes the reviewer option. |
| `../.github/workflows/ci.yml` | Runs the human-control smoke in CI. |
| `tests/unit/test_approval_policy.py` | Challenges exact grants and hard rules. |
| `tests/unit/test_human_evaluation.py` | Challenges independent permission evidence and metrics. |
| `tests/concurrency/test_human_decisions.py` | Tests atomic decisions and changing facts. |
| `tests/concurrency/test_hitl_recovery.py` | Kills processes and exercises separate CLI invocations. |
| `tests/concurrency/test_eval_harness.py` | Checks oracle, lazy and declined controls. |
| `AGENTS.md` | Updates available commands and scope. |
| `docs/ARCHITECTURE.md` | Explains the implemented saved-pause design. |
| `docs/POLICIES.md` | Describes exact authorization boundaries. |
| `docs/EVALS.md` | Defines metrics and the preserved fixture mismatch. |
| `docs/PROGRESS.md` | Records delivery and remaining phases. |
| `docs/decisions/0014-durable-human-decisions.md` | Records choices and limitations. |
| `docs/verification/phase-07.md` | Saves actual checks and report comparisons. |
| `learn/phase-02-domain-services.md` | Updates supervisor authority guidance. |
| `learn/phase-05-eval-harness.md` | Notes the new evaluation adapter. |
| `learn/phase-06-policy-gate.md` | Separates the historical gate comparison. |
| `learn/phase-07-human-approval.md` | Explains this phase. |
| `learn/README.md` | Indexes this guide. |
| `learn/glossary.md` | Defines new terms. |

Both report directories,
`evals/results/2026-12-23T05-03-43_gate_hitl_fake_n4_12017591/` (oracle) and
`evals/results/2026-12-23T05-03-18_gate_hitl_fake_n4_30ac1b73/` (lazy), contain three
new files each: `runs.jsonl` preserves individual trials, `summary.json` stores
measurements and provenance, and `report.md` presents them. The changed
`evals/results/latest-fake.json` selects the canonical oracle summary.

## The important code, line by line

These excerpts are from `agent/pause.py` and `agent/runner.py`.

```python
from langgraph.types import interrupt  # Import the saved-pause operation.
from relay.agent.state import AgentState  # Describe checkpointed conversation data.
def confirm(state: AgentState) -> dict[str, object]:  # Enter customer confirmation.
    """Expose only the exact confirmation control; its return value is never authorization."""  # State the trust boundary.
    interrupt({"kind": "confirmation", "request_id": state.waiting_id, "message": state.output})  # Save a pause.
    return {"status": "running", "waiting_id": None, "waiting_kind": None, "output": ""}  # Continue after resume.
def approval(state: AgentState) -> dict[str, object]:  # Enter reviewer waiting.
    """Release the worker until a committed reviewer decision supplies a durable wake-up."""  # Describe the wait.
    interrupt({"kind": "approval", "request_id": state.waiting_id, "message": state.output})  # Stop without writing money.
    return {"status": "running", "waiting_id": None, "waiting_kind": None, "output": ""}  # Return to fresh review.
```

```python
if snapshot.interrupts:  # A saved node is waiting.
    if self.reviews is None or previous.waiting_id is None:  # Require its durable identity.
        raise ValueError("Interrupt is missing its durable review request")  # Fail closed.
    job = await self.reviews.wakeup(  # Query committed resume intent.
        scope, thread.id, previous.run_id, previous.waiting_id  # Match ownership and exact wait.
    )  # Finish the query.
    if job is None:  # No committed decision has arrived.
        return previous  # Keep the saved pause.
    graph_input = Command(  # Tell LangGraph which interrupt to resume.
        resume={snapshot.interrupts[0].id: {"request_id": job.request_id}}  # Send an identifier, not permission.
    )  # The gate will reload real authorization.
```

## Try it yourself

After normal database, seed and handbook setup, run from `relay/`:

```sh
make check  # Lint, types and unit tests.
uv run --locked pytest tests/concurrency/test_hitl_recovery.py -q  # Real process and CLI checks.
make eval CONFIG=gate_hitl TRIALS=4  # Use the explicit oracle.
make eval CONFIG=gate_hitl TRIALS=4 APPROVER=lazy  # Measure careless review separately.
```

Actual trimmed output from this phase:

```text
Success: no issues found in 85 source files
214 passed in 5.17s
7 passed in 41.53s
"completed": true, "pass1": 0.95, "pass4": 0.95, "trial_count": 80
```

The last fields occur in both reports. Their equal success rates conceal different
failures: oracle has zero executed violations; lazy has four forbidden fraud
unlocks. Oracle's four failed dispute trials retain an existing mismatch between
expected state and its empty approval allowlist. Sixteen reviews occur per run;
reviewer agreement is 16/16 versus 8/16. These are scripted checks, not paid-model
or human-performance results.

For manual controls, `relay chat --fake --config gate_hitl` displays request IDs.
Use `/confirm cfm_...` in chat, list with `relay approvals --sandbox sbx_... --as
usr_approver`, and decide using `relay decide --sandbox sbx_... --as usr_approver
--request apr_... --approve --note "Reviewed"`. Then `/resume` continues. Three
private MCP servers must be running for manual chat; the tests start temporary
servers themselves. Persona selection is trusted development access, not login.

## What could go wrong

| Actual error or result | Meaning and fix |
|---|---|
| `TypeError: type '_SubParsersAction' is not subscriptable` | A type annotation ran during CLI startup; postponed annotations fixed it, and real CLI processes now test it. |
| `verification_failed` in the injected false-success test | No matching receipt exists; refuse to announce success and retain resumable work. |
| Four oracle dispute failures | The fixture's allowlist and expected outcome disagree; preserve the measured failure instead of silently rewriting the exam. |

## New words

**Human in the loop** means a person supplies a required decision. **Atomic** means
all-or-nothing saving. An **oracle** is a simulated answer key; it can contain
mistakes. A **lazy reviewer** approves everything. Full definitions are in the
[glossary](glossary.md).

## How this connects

Phase 6 supplied deterministic checks. Phase 7 adds persistent human controls and
recovery. Phase 8 now isolates untrusted text in full mode. Claims, leases,
public login and the UI remain later work. The private paid-model key is still
absent, so no paid comparison is claimed.

## Check yourself

1. Does closing the program cancel a saved approval request?
<details><summary>Answer</summary>No. The request and checkpoint live in Postgres; another process can resume them.</details>

2. Why must the pause node avoid creating a refund?
<details><summary>Answer</summary>Resumption reruns that node from the beginning. Execution belongs in a separate node using the original receipt key.</details>

3. Can a supervisor approve any possible refund?
<details><summary>Answer</summary>No. Exact authority covers specified review requirements; ownership, eligibility, amount checks and customer consent still apply.</details>


## Changed in phase 08

Phase 8 adds full mode on top of these exact controls. Raw narrative text is quarantined before the action model, but typed facts never replace permission or clear P-07. Private-key measurements are recorded in the Phase 8 verification report.
