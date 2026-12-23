# Phase 02: Domain services

Changed in Phase 7: `gate_hitl` can supply exact recorded supervisor authority for a
fraud unlock; legacy calls still fail. Receipts and transactional checks remain.
See [Human approval](phase-07-human-approval.md).

## The short version

We built the bank's actions: refunds, fee reversals, card changes, disputes and
handoffs to a person. Repeating a request returns its original result without
performing the action twice. When requests arrive together, the bank checks them
in a safe order and saves a receipt for each successful action.

## The big idea

A **domain service** is code that understands the business, such as what makes a
charge refundable. Imagine two bank tellers looking at the same account balance.
Each sees enough money and approves a withdrawal; together they spend too much.
This is a **race condition**: the result depends on how overlapping steps happen
to be scheduled. Checking the balance is insufficient unless the check and change
are protected together.

A **row lock** is a shared key to the customer's drawer. One teller holds it while
checking and recording an action; the other waits, then checks the updated facts.
Every write locks the customer before inserting related rows. We lock the customer,
rather than only a charge, because the annual fee allowance spans multiple fees.
Different customers can still make progress independently.

The database uses **READ COMMITTED**, an isolation level where each statement sees
changes committed before it starts. After waiting for the customer lock, the next
balance query sees the earlier refund. A **deadlock** happens when two transactions
each wait for a lock held by the other; consistent lock order helps prevent that.
We also bound statement and lock waits so stalled database work cannot wait forever.

A **transaction** is an all-or-nothing envelope. Our envelope contains the bank
change, its saved response and an **audit event**, a receipt identifying who did
what. A **commit** seals the envelope; a **rollback** discards it. If recording the
audit fails, the refund must disappear too. Sending SQL with `flush()` does not
seal the envelope; the transaction still must commit before success is returned.

Retries solve a different problem. Think of pressing a lift button repeatedly:
you want the same journey, not twenty journeys. An **idempotency key** labels one
request. We store the label, exact request and response in `operation_receipts`.
The same key and request return the saved result. The same key with a changed
amount is a conflict, not a new authorization. A database unique constraint makes
the key exclusive even when requests come from separate connections.

Saving the response matters for card changes. A lock request may succeed, followed
by an unlock. Retrying the old lock must return its old receipt without locking
the card again. Receipts are durable database rows, not a temporary Python cache.

## Where this fits

```mermaid
flowchart LR
    Future[Future private tools] --> Services[Built: domain services]
    Services --> Scope[Check identity and lock customer]
    Scope --> Replay[Replay receipt or check business facts]
    Replay --> Transaction[Commit action + response + audit]
    Transaction --> PG[(Postgres)]
```

The services check a customer's relationship to their persona; they do not verify
login tokens yet. They run only through trusted internal Python code in this phase.
The later policy gate handles conversation lookups, confirmation and approval
requirements. A financially eligible action is not automatically authorized for
an agent to execute.

## What we built

Paths are relative to `relay/`. No dependency versions changed.

| File | What it does |
|---|---|
| `src/relay/db/models.py` | Adds durable operation receipts with a scoped unique retry key. |
| `src/relay/db/session.py` | Selects READ COMMITTED explicitly. |
| `src/relay/db/domain_repository.py` | Applies customer scope, locks, bounded waits and financial queries. |
| `alembic/versions/0002_add_durable_operation_receipts.py` | Adds or removes only the receipt table. |
| `src/relay/domain/types.py` | Defines trusted identity and detached response values. |
| `src/relay/domain/errors.py` | Supplies stable failure codes without database details. |
| `src/relay/domain/rules.py` | Checks money, dates, fee limits and card transitions. |
| `src/relay/domain/runtime.py` | Commits mutations, replay responses and audit events together. |
| `src/relay/domain/customers.py` | Reads the current customer's profile. |
| `src/relay/domain/charges.py` | Reads and filters owned charges. |
| `src/relay/domain/refunds.py` | Enforces duplicate eligibility and the remaining refund ceiling. |
| `src/relay/domain/fees.py` | Reads fees and enforces reversal eligibility. |
| `src/relay/domain/cards.py` | Reads card status and performs allowed state changes. |
| `src/relay/domain/disputes.py` | Opens eligible disputes without providing a resolution operation. |
| `src/relay/domain/tickets.py` | Creates durable handoffs and excludes internal notes from ordinary reads. |
| `tests/unit/test_domain_rules.py` | Checks rule boundaries and rejected values without Postgres. |
| `tests/integration/conftest.py`, `tests/integration/test_domain.py` | Exercise service behavior and rollback in private copies. |
| `tests/concurrency/conftest.py`, `tests/concurrency/test_domain_concurrency.py` | Run competing transactions through separate connections. |
| `pyproject.toml` | Registers the concurrency test marker. |
| `AGENTS.md`, `README.md` | Update commands and contributor guidance. |
| `docs/ARCHITECTURE.md`, `docs/POLICIES.md`, `docs/PROGRESS.md` | Record implemented behavior and future boundaries. |
| `docs/decisions/0007-transactional-domain-services.md` | Explain transaction ownership, locks and replay semantics. |
| `docs/verification/phase-02.md` | Save actual command output and acceptance results. |
| `learn/README.md`, `learn/glossary.md` | Index this guide and define new terms. |
| `learn/phase-00-foundations.md`, `learn/phase-01-data-and-policies.md` | Keep earlier explanations accurate. |
| `learn/phase-02-domain-services.md` | Explain this phase with examples and checks. |

## The important code, line by line

From [runtime.py](../src/relay/domain/runtime.py), an already-recorded operation
is checked before any business change:

```python
if receipt.request != request:  # Reject a changed operation, actor, customer or payload.
    raise DomainError(  # Return a stable business failure.
        "idempotency_conflict", "This retry key belongs to a different request"  # Explain the mismatch.
    )  # Finish the failure value.
if not fresh:  # The database already has a committed receipt for this request.
    return ActionResult.model_validate_json(json.dumps(receipt.response))  # Return its saved response.
result = await mutate(repo, instant)  # Recheck facts and stage the new bank action.
receipt.response = result.model_dump(mode="json")  # Save the exact response in the same transaction.
```

The later lines add the audit event and flush. The surrounding transaction commits
all changes before returning success. From
[rules.py](../src/relay/domain/rules.py), the remaining-balance check:

```python
def refund_ceiling(status: str, amount: int, charged: int, refunded: int) -> None:  # Accept fresh facts.
    """Reject pending charges and proposals exceeding their remaining balance."""  # State the rule.
    positive_cents(amount)  # Reject fractions, booleans, nonpositive values and overflow.
    require(status == "settled", "not_settled", "Only settled charges can be refunded")  # Check settlement.
    require(amount <= charged - refunded, "refund_ceiling", "Refund exceeds the remaining amount")  # Cap cents.
```

From the [concurrency test](../tests/concurrency/test_domain_concurrency.py):

```python
async def test_twenty_simultaneous_retries_return_one_refund_and_identical_results(bank: Bank) -> None:  # Name the guarantee.
    """Twenty calls with one key produce one committed financial effect and one audit."""  # Explain the outcome.
    results = await race(*(refund(bank, "shared-refund") for _ in range(20)))  # Release twenty callers together.
    assert all(isinstance(result, ActionResult) for result in results), results  # Every caller succeeds.
    assert all(result == results[0] for result in results)  # All receive the same saved result.
    await assert_committed(bank, 1, 24000)  # Inspect one refund, receipt and audit totaling $240.
```

## Try it yourself

From Git's root, with Docker running:

```sh
make setup  # Install existing locked dependencies.
make up  # Start local Postgres and Redis.
make migrate  # Apply the receipt-table migration.
make seed  # Ensure the deterministic template exists.
make check  # Run lint, format, types and fast tests.
make search-setup  # Added in Phase 3: prepare the local handbook search.
make test-all  # Include database and concurrent-transaction tests.
```

Historical Phase 2 output; current counts are in the Phase 4 guide:

```text
All checks passed!
56 files already formatted
Success: no issues found in 34 source files
============================== 69 passed in 0.45s ==============================
============================= 124 passed in 6.70s ==============================
```

For only the concurrency cases, from `relay/` run
`uv run --locked pytest tests/concurrency -v`. These tests create temporary private
sandboxes, use independent connections, commit actual transactions, inspect the
result and remove their own scopes. Ordinary integration tests use rollback
savepoints; sharing that connection would not demonstrate competing transactions.

The seven race cases cover identical retries, conflicting retry payloads, refunds
that exceed the balance, refunds that fit, competing annual fee reversals,
refund-versus-dispute exclusion, and key collisions between different customers.
See the [verification record](../docs/verification/phase-02.md) for clean-setup evidence.

## What could go wrong

These failures occurred during implementation or deliberate test cases:

| You see | It means | Fix or expected handling |
|---|---|---|
| `got "Select[T]", expected "Select[tuple[T]]"` | The installed SQLAlchemy typing differs from the older annotation. | Use the installed 2.1 annotation; strict mypy now passes. |
| `injected audit failure after flush` | The test deliberately failed after SQL writes. | Roll back the action, receipt and audit; retry can then succeed. |
| `Refund exceeds the remaining amount` | A competing refund consumed part of the balance. | Refuse the excess; do not retry with a different key to bypass the check. |
| `This retry key belongs to a different request` | A caller changed the action under an existing label. | Preserve the original request when retrying. |

## New words

The [glossary](glossary.md) now includes domain service, race condition, row lock,
deadlock, isolation level, READ COMMITTED, rollback, idempotency key and operation
receipt. An **immutable snapshot** is a returned value that ordinary code cannot
modify; it stays separate from the mutable database record.

## How this connects

Phase 1 supplied data and a rulebook. Phase 2 applies business checks atomically.
Fraud unlocks remain blocked until recorded supervisor approval exists; no boolean
argument bypasses that restriction. **Changed in phase 03:** private MCP tools now
wrap these services. There is still no public API, agent, product UI or approval workflow.

## Check yourself

1. Why does a unique retry key alone not prevent two different refunds from overspending?
<details><summary>Answer</summary>Different keys are both unique. The customer lock makes the second transaction check the balance after the first commits.</details>

2. Why save a response rather than reread the current card state on retry?
<details><summary>Answer</summary>Another action may have changed the card. A retry must report its original action without repeating it or claiming the later action.</details>

3. What remains after the injected audit failure?
<details><summary>Answer</summary>No refund, operation receipt or audit from that attempt remains; they share one transaction and roll back together.</details>
