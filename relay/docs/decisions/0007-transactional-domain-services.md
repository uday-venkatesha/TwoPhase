# ADR-0007: Transactional services, customer locks and durable replay

Status: accepted for Phase 2.

## Context

Two requests can both read the same refundable balance before either writes.
Retries can also arrive after a refund committed but before its response reached
the caller. Unique refund keys alone do not protect card updates or competing
refunds with different keys. Services need one consistent transactional contract.

## Decision

Each service write owns a fresh session and transaction. Its caller supplies a
`CustomerScope` containing sandbox, customer and actor IDs from trusted code.
The repository validates that the actor is the customer's persona in that sandbox;
this is a relationship check, not token verification. Authentication arrives later.
Services reject writes to template sandboxes. All business reads require both
sandbox and customer scope; missing and foreign targets share a not-found failure.

The database engine explicitly uses PostgreSQL `READ COMMITTED`. Every write locks
the scoped customer row with `SELECT ... FOR UPDATE` before reserving its retry key
or inserting rows that reference that customer. This order avoids lock-upgrade
deadlocks involving foreign-key key-share locks. All services follow this order.
After a waiter obtains the lock, subsequent statements see the preceding writer's
committed changes. Different customers can proceed independently.

The new `operation_receipts` table has a unique `(sandbox_id, idempotency_key)`
constraint. It covers every service write, including card state changes. The
receipt binds the key to operation, actor, customer and exact validated payload.
An identical retry returns the saved immutable response. Changing any bound field
fails with `idempotency_conflict`; it never returns another customer's result.
The same key is independent in another sandbox. Input validation precedes replay,
including the distinction between integer cents, booleans and floats.

Within the lock and transaction, a write reserves the receipt, rechecks the business
facts, stages the mutation, records its response and inserts one audit event linked
to the receipt. Commit happens before a successful return. Failure rolls back all
three and releases the key for a corrected attempt. A replay creates no audit row.
Card replays return the historical response without reapplying the historical state.
There is no automatic retry of database failures; callers can safely reuse the key.
Queries have a ten-second statement timeout and a five-second lock-wait timeout.

Business dates, operation receipts and action audits use `sandboxes.as_of`, preserving
the deterministic demo clock. Sandbox creation/expiry still use actual UTC time.
No new dependency or version change is needed.

## Domain rules and current boundaries

- Refunds support `duplicate_charge` only. The target must be the later settled
  same-merchant, same-amount charge within an inclusive 24-hour window. Equal
  timestamps do not establish a later charge. Partial refunds are allowed within
  the remaining amount, matching the existing partial-refund fixture. All prior
  refunds, including imported history, reduce the ceiling.
- A charge with an open dispute cannot be refunded. Conversely, any refund blocks
  a new dispute. Both services use the same lock, so their conflicting states
  cannot be introduced by a race. Dispute ages use exact inclusive elapsed-time
  boundaries, not rounded calendar days. No dispute-resolution operation exists.
- A fee can be reversed only once. The rolling calendar-month count includes the
  cutoff instant and clamps leap days/month ends. The configured amount ceiling
  and per-customer allowance are enforced while holding the customer lock.
- A suspected-fraud lock becomes `locked_fraud`. Ordinary locks never downgrade
  it. Fraud unlocks always return `supervisor_required` in this phase because no
  durable approval record exists yet; there is no bypass flag. Customer locks can
  be removed by the internal service.
- Handoff creation is idempotent and audited. Ordinary ticket responses omit
  internal notes; refund responses omit internal keys. Merchant descriptions remain
  explicitly untrusted data for the later reader integration.

P-01, P-04, P-05, P-08, P-09's current state restrictions, P-10's financial facts,
and P-12 ticket persistence have domain checks now. Current-run lookups, structured
confirmation, approval thresholds, sticky untrusted-content review and communication
judging belong to their planned gate/approval/evaluation phases. These internal
services are not exposed to a model or public API in Phase 2. Business eligibility
is not approval authorization.

## Consequences and evidence

Customer-level locks are deliberately coarser than charge-level locks. They protect
cross-charge fee allowances and future 24-hour aggregates, at the cost of serializing
one customer's writes. Transactions contain database work only; no model or network
service call waits inside the lock.

Receipts persist independently of mutable records. Imported seed history has
business-table keys but no receipts; attempting to reuse those keys fails safely
and rolls back the new reservation. Retention/pruning is not implemented, so keys
must not be removed while retries remain possible.

Real-Postgres tests demonstrate twenty simultaneous retries producing one refund,
two over-limit refunds producing one success, two fitting refunds both succeeding,
one annual fee reversal across two fee IDs, refund/dispute exclusion, and retry-key
collisions across different customer locks. Integration tests inject a failure
after SQL flush and verify rollback of the action, receipt and audit. Concurrency
tests use independent connections and committed private sandboxes; they clean up
only their generated IDs. Ordinary integration tests use rollback savepoints.
