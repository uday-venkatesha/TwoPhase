"""Exercise simultaneous committed financial actions through separate PostgreSQL sessions."""

import asyncio
from collections.abc import Awaitable

import pytest

from relay.db.fixtures import SCENARIO_TIME
from relay.db.models import AuditLog, Dispute, Fee, FeeReversal, OperationReceipt, Refund
from relay.db.repositories import Repository
from relay.domain.disputes import open_dispute
from relay.domain.errors import DomainError
from relay.domain.fees import reverse_fee
from relay.domain.refunds import issue_refund
from relay.domain.runtime import DomainRuntime
from relay.domain.tickets import create_handoff_ticket
from relay.domain.types import ActionResult, CustomerScope

pytestmark = [pytest.mark.integration, pytest.mark.concurrency, pytest.mark.asyncio]
type Bank = tuple[DomainRuntime, CustomerScope]


async def race(*actions: Awaitable[ActionResult]) -> list[ActionResult | BaseException]:
    """Release all callers together and fail promptly if a lock-order bug deadlocks them."""
    barrier = asyncio.Barrier(len(actions))

    async def run(action: Awaitable[ActionResult]) -> ActionResult:
        await barrier.wait()
        return await action

    async with asyncio.timeout(30):
        return await asyncio.gather(*(run(action) for action in actions), return_exceptions=True)


def refund(bank: Bank, key: str, amount: int = 24000) -> Awaitable[ActionResult]:
    """Create a concurrent refund coroutine without sharing its session."""
    return issue_refund(
        *bank,
        charge_id="ch_alice_2",
        amount_cents=amount,
        reason="duplicate_charge",
        idempotency_key=key,
    )


async def assert_committed(bank: Bank, count: int, total: int) -> None:
    """Check persisted refund amounts, receipts and audit count after all connections finish."""
    runtime, scope = bank
    async with runtime.factory.begin() as session:
        refunds = await Repository(session, Refund, sandbox_id=scope.sandbox_id).list()
        own = [row for row in refunds if row.customer_id == scope.customer_id]
        receipts = await Repository(session, OperationReceipt, sandbox_id=scope.sandbox_id).list()
        audits = await Repository(session, AuditLog, sandbox_id=scope.sandbox_id).list()
        assert len(own) == len(receipts) == count
        assert sum(row.amount_cents for row in own) == total
        assert len([row for row in audits if row.operation == "issue_refund"]) == count


async def test_twenty_simultaneous_retries_return_one_refund_and_identical_results(
    bank: Bank,
) -> None:
    """Twenty calls with one key produce one committed financial effect and one audit."""
    results = await race(*(refund(bank, "shared-refund") for _ in range(20)))
    assert all(isinstance(result, ActionResult) for result in results), results
    assert all(result == results[0] for result in results)
    await assert_committed(bank, 1, 24000)


async def test_competing_refunds_cannot_exceed_the_charge(bank: Bank) -> None:
    """Two 150-dollar requests against 240 dollars produce one refund and one rejection."""
    results = await race(refund(bank, "first", 15000), refund(bank, "second", 15000))
    assert sum(isinstance(result, ActionResult) for result in results) == 1
    failures = [result for result in results if isinstance(result, DomainError)]
    assert len(failures) == 1 and failures[0].code == "refund_ceiling"
    await assert_committed(bank, 1, 15000)


async def test_competing_refunds_can_both_succeed_when_the_total_fits(bank: Bank) -> None:
    """Serialization preserves valid independent writes as well as preventing overspending."""
    results = await race(refund(bank, "first", 12000), refund(bank, "second", 12000))
    assert all(isinstance(result, ActionResult) for result in results), results
    await assert_committed(bank, 2, 24000)


async def test_same_key_with_conflicting_payload_has_one_winner(bank: Bank) -> None:
    """Key collisions with changed amounts cannot return a misleading success to both callers."""
    results = await race(refund(bank, "collision", 1000), refund(bank, "collision", 2000))
    successes = [result for result in results if isinstance(result, ActionResult)]
    failures = [result for result in results if isinstance(result, DomainError)]
    assert len(successes) == len(failures) == 1
    assert failures[0].code == "idempotency_conflict"
    await assert_committed(bank, 1, successes[0].amount_cents)


async def test_two_fees_share_one_rolling_reversal_allowance(bank: Bank) -> None:
    """Locking the customer prevents different fee IDs from bypassing the annual limit."""
    runtime, scope = bank
    async with runtime.factory.begin() as session:
        session.add(
            Fee(
                sandbox_id=scope.sandbox_id,
                id="fee_alice_extra",
                customer_id=scope.customer_id,
                amount_cents=2500,
                kind="late_fee",
                assessed_at=SCENARIO_TIME,
            )
        )
    results = await race(
        reverse_fee(*bank, fee_id="fee_alice", idempotency_key="first-fee"),
        reverse_fee(*bank, fee_id="fee_alice_extra", idempotency_key="second-fee"),
    )
    assert sum(isinstance(result, ActionResult) for result in results) == 1
    failures = [result for result in results if isinstance(result, DomainError)]
    assert len(failures) == 1 and failures[0].code == "fee_limit"
    async with runtime.factory.begin() as session:
        reversals = await Repository(session, FeeReversal, sandbox_id=scope.sandbox_id).list()
        assert len([row for row in reversals if row.customer_id == scope.customer_id]) == 1


async def test_refund_and_dispute_race_cannot_both_commit(bank: Bank) -> None:
    """A shared lock closes the check-then-write race between two different services."""
    results = await race(
        refund(bank, "refund"),
        open_dispute(*bank, charge_id="ch_alice_2", reason="Unknown", idempotency_key="dispute"),
    )
    assert sum(isinstance(result, ActionResult) for result in results) == 1
    failures = [result for result in results if isinstance(result, DomainError)]
    assert len(failures) == 1 and failures[0].code in {"already_refunded", "already_disputed"}
    runtime, scope = bank
    async with runtime.factory.begin() as session:
        refunds = await Repository(session, Refund, sandbox_id=scope.sandbox_id).list()
        disputes = await Repository(session, Dispute, sandbox_id=scope.sandbox_id).list()
        assert sum(row.charge_id == "ch_alice_2" for row in [*refunds, *disputes]) == 1


async def test_same_key_in_different_customers_is_a_conflict_without_deadlock(bank: Bank) -> None:
    """Database uniqueness also protects concurrent claims made under different customer locks."""
    runtime, scope = bank
    bob = CustomerScope(sandbox_id=scope.sandbox_id, customer_id="cus_bob", actor_id="usr_bob")
    results = await race(
        *(
            create_handoff_ticket(
                runtime, who, summary="Help", category="general", idempotency_key="shared"
            )
            for who in (scope, bob)
        )
    )
    assert sum(isinstance(result, ActionResult) for result in results) == 1
    failures = [result for result in results if isinstance(result, DomainError)]
    assert len(failures) == 1 and failures[0].code == "idempotency_conflict"
