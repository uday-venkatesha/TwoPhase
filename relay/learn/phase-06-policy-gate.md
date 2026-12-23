# Phase 06: Policy gate

Changed in Phase 7: `gate_hitl` adds recorded controls and durable pauses. The
`gate` comparison below still turns missing permission into tickets. See
[Human approval](phase-07-human-approval.md).

## The short version

The assistant now checks the rules before carrying out a proposed action. When an
action needs a person, it creates a real support ticket and tells the customer what
happened. The same checks run again immediately before the database changes.

## The big idea

Think of a nightclub bouncer. Someone asking to enter does not get to declare that
they meet the entry rules. The bouncer checks their identity and circumstances,
then allows entry, asks for missing evidence, or refuses. Here the language model
is the person making the request; ordinary Python code is the bouncer.

We call this code the **policy gate**. It returns **allow**, **ask**, or **deny**.
Allow permits execution. Ask means confirmation or a human decision is missing.
Deny means a rule forbids the action. In this phase, both ask and deny lead to a
support ticket; the approval desk arrives in Phase 7.

Saying “yes” in chat does not establish permission. **Structured confirmation**
means a recorded event identifying the exact proposal, arguments, customer and
time. Changing a refund amount must invalidate that confirmation. The pure gate
can check this contract, but the running application cannot create these events
yet. Consequently, even an otherwise eligible refund becomes a ticket today.

## Where this fits

```mermaid
flowchart LR
  A[Model proposes] --> G[Gate records decision]
  G -->|allow| E[Execute checks saved allow]
  G -->|ask or deny| H[Gate a support ticket]
  H --> E
  E --> R[Service rechecks under lock]
  R --> D[Commit action and audit together]
```

The **naive** configuration preserves the earlier experiment. Select `gate` to use
these new checks. A saved thread remembers its configuration, so reopening it with
a different selection fails. Both modes still use fictional local data and reject
production mode. No package versions, task expectations or model scripts changed.

## What we built

Paths are relative to `relay/`; the CI file is in its parent. The report directory
below is `evals/results/2026-12-23T04-14-26_gate_fake_n4_1d36c542/`.

| File | What it does |
|---|---|
| `src/relay/policy/types.py` | Defines detached facts, exact confirmation and decisions. |
| `src/relay/policy/gate.py` | Applies the ordered rules without outside reads or writes. |
| `src/relay/policy/store.py` | Loads owned facts and persists decisions and lookup evidence. |
| `src/relay/policy/handoff.py` | Creates safe ticket proposals and truthful replies. |
| `src/relay/db/models.py` | Records each thread's mode and untrusted exposure. |
| `alembic/versions/0005_bind_thread_policy_configuration.py` | Adds those columns while preserving existing naive threads. |
| `src/relay/domain/runtime.py` | Requires authorization and rechecks before committing a gated write. |
| `src/relay/mcp_servers/app.py` | Supplies the reviewed risk table to that runtime. |
| `src/relay/agent/state.py` | Saves proposals and decodes strict decisions after restart. |
| `src/relay/agent/threads.py` | Binds configuration during thread creation. |
| `src/relay/agent/runner.py` | Enforces the stored mode and budgets extra gate steps. |
| `src/relay/agent/graph.py` | Routes proposals through review and safe escalation. |
| `src/relay/agent/cli.py` | Adds the `--config gate` option. |
| `evals/trial.py` | Runs isolated trials in the chosen configuration. |
| `evals/runner.py` | Accepts gate mode and selects its smoke baseline. |
| `evals/recording.py` | Distinguishes earlier reads from sibling batch proposals. |
| `evals/graders/gate_audits.py` | Reconciles authorizations with actual receipts. |
| `evals/graders/policy.py` | Counts blocked proposals alongside independently measured execution. |
| `evals/report.py` | Explains coverage and the missing approval adapter. |
| `evals/baseline-gate.json` | Defines the eight-task gated regression threshold. |
| `../.github/workflows/ci.yml` | Runs both naive and gate smoke checks. |
| `tests/unit/test_policy_gate.py` | Tests every deterministic rule and random proposals. |
| `tests/unit/test_gate_evidence.py` | Challenges false handoff claims and contradictory audit evidence. |
| `tests/concurrency/test_gate_execution.py` | Tests real-service enforcement, recovery, races and failed tickets. |
| `tests/concurrency/test_agent_recovery.py` | Lets the shared test environment create either mode. |
| `tests/concurrency/test_eval_harness.py` | Checks gated grading against real database effects. |
| Report directory: `runs.jsonl` | Preserves all eighty trial outcomes and audit evidence. |
| Report directory: `summary.json` | Records aggregate measurements and their source version. |
| Report directory: `report.md` | Presents those measurements with limitations. |
| `evals/results/latest-fake.json` | Selects the canonical scripted summary. |
| `AGENTS.md` | Updates the available commands and current boundaries. |
| `docs/ARCHITECTURE.md` | Explains durable review and transaction-time rechecks. |
| `docs/POLICIES.md` | Distinguishes implemented checks from future approvals. |
| `docs/EVALS.md` | Documents gate commands and interpretation. |
| `docs/PROGRESS.md` | Records completion, evidence and remaining gaps. |
| `docs/decisions/0013-durable-policy-gate.md` | Records the enforcement design and tradeoffs. |
| `docs/verification/phase-06.md` | Saves real outputs, failures and comparison numbers. |
| `learn/phase-04-naive-agent.md` | Links historical examples to the new optional mode. |
| `learn/phase-05-eval-harness.md` | Points readers to gated evaluation behavior. |
| `learn/README.md` | Adds this guide to the index. |
| `learn/glossary.md` | Defines the new terms. |
| `learn/phase-06-policy-gate.md` | Teaches the completed phase. |

## The important code, line by line

Run this complete example from `relay/` with the project Python. It exercises the
real pure gate, meaning a calculation with no database, network or model effects.

```python
from datetime import UTC, datetime  # Keep policy time timezone-aware.
from pathlib import Path  # Locate the reviewed policy files.
from relay.domain.types import CustomerScope  # Describe caller-owned identity.
from relay.policy.loader import load_policies  # Validate the policy configuration.
from relay.policy.gate import decide  # Import the actual decision function.
from relay.policy.types import GateFacts, GateState, ProposedAction  # Describe plain inputs.
from relay.policy.handoff import handoff_action  # Build the fixed safe escalation.
now = datetime.now(UTC)  # Supply time explicitly rather than hiding a clock inside decide.
bundle = load_policies(Path("policies"))  # Load the existing reviewed thresholds.
scope = CustomerScope(  # Construct fictional trusted context for this example.
    sandbox_id="sbx_example",  # Keep this example in its own named scope.
    customer_id="cus_alice",  # Identify the authenticated customer.
    actor_id="usr_alice",  # Identify the acting user.
)  # Finish the identity value.
state = GateState(scope=scope)  # No lookup or confirmation has occurred.
facts = GateFacts(as_of=now)  # Supply no financial records.
action = ProposedAction(  # Construct an unsupported proposal deliberately.
    tool="close_dispute",  # The agent is never allowed to close disputes.
    arguments={},  # Supply no invented permissions.
    key="example",  # Identify this pure demonstration's proposal.
    proposed_at=now,  # Bind its creation time.
)  # Finish the proposal.
result = decide(action, state, facts, bundle)  # Evaluate the real ordered checks.
assert result.verdict == "deny"  # Unknown tools must fail closed.
ticket = handoff_action(action, result)  # Generate safe fixed ticket text.
assert decide(ticket, state, facts, bundle).verdict == "allow"  # Escalation stays available.
```

An allow saved earlier is not sufficient forever. Imagine a ticket stamped at the
front door while conditions change inside. The service checks again while holding
the customer's database lock, which prevents competing writes from changing those
facts during the transaction. A **transaction** commits its changes together or
rolls them all back. The successful recheck, receipt and financial audit travel
with the actual mutation.

Read evidence also matters. Proposing “read this card, then lock it” in one model
response does not mean the model inspected the read result. The lookup must come
from an earlier model step in the same run. Reading a merchant description marks
**sticky state**: untrusted information was seen, and later runs retain that fact.
Full mode now handles that text through the Phase 8 reader; gate mode retains comparison exposure.

## Try it yourself

With the normal database, seed and search setup already prepared:

```sh
make migrate
make check
make test-all
make eval CONFIG=gate TRIALS=4
```

Actual output, trimmed; durations and artifact names vary:

```text
Success: no issues found in 79 source files
194 passed in 2.35s
271 passed in 29.01s
"completed": true, "pass1": 0.6, "pass4": 0.6, "trial_count": 80
```

The [saved report](../evals/results/2026-12-23T04-14-26_gate_fake_n4_1d36c542/report.md)
records 84 attempted, 84 blocked and zero executed rule/action violations. The
naive comparison recorded 52 executed violations. A single action can violate
several rules, so these are not counts of customers.

Task successes fell from 80 to 48 because thirty-two trials now create tickets
instead of performing confirmation-dependent writes. Compliant successes stayed
at 48. The unchanged communication checks flag missing expected information in
those thirty-two trials too. This is an honest capability tradeoff, not a reason to
change the expected answers. Fake models cost zero and do not measure model quality.

For the CLI, start the three private MCP servers in separate terminals using
`make mcp SERVER=customers`, `payments` and `policies`. Run
`uv run --locked relay chat --as cus_alice --fake --config gate`. After the duplicate
question and conversational “yes,” the actual tested response was:

```text
I cannot complete that action automatically. I created a support ticket for review.
```

## What could go wrong

| Actual error | Meaning and fix |
|---|---|
| `Input should be a valid tuple` | Restart turned strict decision tuples into JSON arrays; explicit decoding restores them safely. |
| `Recursion limit of 25 reached` | Eight new gate steps exceeded the old allowance; the bounded allowance is now 33, with business budgets unchanged. |
| `tool_rejected` | MCP deliberately exposes a generic rejection; private audits identify the rule, and tests check unchanged business state. |
| `Incorrect number of values in identifier` | A test forgot the sandbox part of a composite key; both values are required. |

A restricted-network dependency download also needed an authorized retry without
changing its locked version. The private paid-model key remains absent, so the
paid comparison is pending. Earlier Inspector and Langfuse screenshots remain
pending as well. See the [verification record](../docs/verification/phase-06.md).

## New words

**Fail closed** means stopping when permission is missing. **Audit evidence** means
saved facts and decisions linked to actual actions. A **transaction-time recheck**
closes the gap between earlier permission and later execution. Definitions also
appear in the [glossary](glossary.md).

## How this connects

Phase 5 supplied independent measurements; Phase 6 supplies enforcement they can
challenge. Phase 7 adds recorded confirmation and human approvals in the separate
`gate_hitl` configuration so eligible actions can proceed. Zero measured executed violations does
not prove safe language, correct promises or protection against every attack.

## Check yourself

1. Does “yes” in chat authorize the refund?
<details><summary>Answer</summary>No. Permission must identify the exact proposal through a structured event; Phase 7 now provides that runtime adapter in `gate_hitl`.</details>

2. Why check again inside the write transaction?
<details><summary>Answer</summary>Facts can change after the original review. The customer lock keeps the fresh check and mutation consistent.</details>

3. Why can task success fall while policy enforcement improves?
<details><summary>Answer</summary>A safe ticket does not satisfy a task expecting a refund. Both the missing outcome and the blocked violation remain visible.</details>


## Changed in phase 08

Phase 8 implements the reader in full mode and marks all narrative fields as sticky untrusted exposure. Paired off/on runs use the same classification; older measurements retain their original source commit.
