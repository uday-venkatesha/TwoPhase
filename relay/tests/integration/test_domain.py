"""Verify domain results, ownership, durable retries and all-or-nothing writes in Postgres."""

from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from relay.db.models import (
    AuditLog,
    Charge,
    Fee,
    FeeReversal,
    OperationReceipt,
    Sandbox,
)
from relay.db.repositories import Repository
from relay.db.sandboxes import clone_sandbox
from relay.domain.cards import get_card_status, lock_card, unlock_card
from relay.domain.charges import get_charge, list_charges
from relay.domain.customers import get_customer_profile
from relay.domain.disputes import open_dispute
from relay.domain.errors import DomainError
from relay.domain.fees import list_fees, reverse_fee
from relay.domain.refunds import issue_refund, list_refunds
from relay.domain.rules import calendar_cutoff
from relay.domain.runtime import DomainRuntime
from relay.domain.tickets import create_handoff_ticket, list_tickets
from relay.domain.types import ActionResult, CustomerScope

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]
type Domain = tuple[DomainRuntime, CustomerScope]


def persona(scope: CustomerScope, suffix: str) -> CustomerScope:
    """Select another fixture persona through explicit trusted identity fields."""
    return CustomerScope(
        sandbox_id=scope.sandbox_id, customer_id=f"cus_{suffix}", actor_id=f"usr_{suffix}"
    )


async def refund(
    runtime: DomainRuntime, scope: CustomerScope, key: str = "refund", amount: int = 1000
) -> ActionResult:
    """Request a partial duplicate refund using stable fixture IDs."""
    return await issue_refund(
        runtime,
        scope,
        charge_id="ch_alice_2",
        amount_cents=amount,
        reason="duplicate_charge",
        idempotency_key=key,
    )


async def receipts(
    runtime: DomainRuntime, scope: CustomerScope
) -> tuple[list[OperationReceipt], list[AuditLog]]:
    """Inspect the committed receipts and non-bootstrap audit events."""
    async with runtime.factory.begin() as session:
        rows = await Repository(session, OperationReceipt, sandbox_id=scope.sandbox_id).list()
        audits = await Repository(session, AuditLog, sandbox_id=scope.sandbox_id).list()
        return rows, [row for row in audits if row.operation != "sandbox.clone"]


async def test_all_write_types_replay_once_with_one_audit_each(domain: Domain) -> None:
    """Each domain write survives a new runtime instance with its original result and audit."""
    runtime, scope = domain
    for _ in range(2):
        runtime = DomainRuntime(runtime.factory, runtime.policies)
        results = [
            await refund(runtime, scope),
            await reverse_fee(runtime, scope, fee_id="fee_alice", idempotency_key="fee"),
            await lock_card(
                runtime,
                scope,
                card_id="card_alice",
                reason="customer_request",
                idempotency_key="lock",
            ),
            await unlock_card(runtime, scope, card_id="card_alice", idempotency_key="unlock"),
            await open_dispute(
                runtime,
                scope,
                charge_id="ch_alice_1",
                reason="Unknown purchase",
                idempotency_key="dispute",
            ),
            await create_handoff_ticket(
                runtime,
                scope,
                summary="Please investigate",
                category="general",
                idempotency_key="ticket",
            ),
        ]
        if _ == 0:
            originals = results
        else:
            assert results == originals
    rows, audits = await receipts(runtime, scope)
    assert len(rows) == len(audits) == 6
    assert {audit.details["receipt_id"] for audit in audits} == {row.id for row in rows}
    assert all(audit.actor == scope.actor_id for audit in audits)
    assert {audit.operation for audit in audits} == {result.operation for result in results}
    # Replaying the old lock returns its historical response but does not re-lock the card.
    assert results[2].status == "locked_by_customer"
    assert (await get_card_status(runtime, scope))[0].status == "active"


async def test_same_key_different_payload_operation_or_customer_is_rejected(domain: Domain) -> None:
    """A retry key cannot silently authorize a different effect or disclose its first result."""
    runtime, scope = domain
    original = await refund(runtime, scope)
    with pytest.raises(DomainError) as exc:
        await refund(runtime, scope, amount=1001)
    assert exc.value.code == "idempotency_conflict"
    with pytest.raises(DomainError) as exc:
        await create_handoff_ticket(
            runtime, scope, summary="Different action", category="general", idempotency_key="refund"
        )
    assert exc.value.code == "idempotency_conflict"
    with pytest.raises(DomainError) as exc:
        await create_handoff_ticket(
            runtime,
            persona(scope, "bob"),
            summary="Other customer",
            category="general",
            idempotency_key="refund",
        )
    assert exc.value.code == "idempotency_conflict"
    assert await refund(runtime, scope) == original
    assert tuple(map(len, await receipts(runtime, scope))) == (1, 1)


async def test_failed_action_does_not_consume_key_and_template_is_read_only(domain: Domain) -> None:
    """An oversized attempt rolls back its reservation; the corrected attempt can use the key."""
    runtime, scope = domain
    with pytest.raises(DomainError) as exc:
        await refund(runtime, scope, amount=24001)
    assert exc.value.code == "refund_ceiling"
    assert tuple(map(len, await receipts(runtime, scope))) == (0, 0)
    await refund(runtime, scope)
    async with runtime.factory.begin() as session:
        target = await session.get(Sandbox, scope.sandbox_id)
        template_scope = scope.model_copy(update={"sandbox_id": target.source_sandbox_id})
    with pytest.raises(DomainError) as exc:
        await refund(runtime, template_scope)
    assert exc.value.code == "template_read_only"


async def test_audit_failure_rolls_back_business_row_receipt_and_audit(domain: Domain) -> None:
    """Raise after all SQL has flushed, then verify nothing survived the failed transaction."""
    runtime, scope = domain

    def fail_after_flush(session: Session, flush_context: object) -> None:
        if any(
            isinstance(row, AuditLog) and row.operation == "issue_refund" for row in session.new
        ):
            raise RuntimeError("injected audit failure after flush")

    event.listen(Session, "after_flush", fail_after_flush)
    try:
        with pytest.raises(RuntimeError, match="injected audit failure"):
            await refund(runtime, scope)
    finally:
        event.remove(Session, "after_flush", fail_after_flush)
    assert await list_refunds(runtime, scope) == []
    assert tuple(map(len, await receipts(runtime, scope))) == (0, 0)
    await refund(runtime, scope)
    assert tuple(map(len, await receipts(runtime, scope))) == (1, 1)


@pytest.mark.parametrize(
    "charge_id,suffix,code",
    [
        ("ch_alice_1", "alice", "not_duplicate"),
        ("ch_cora_2", "cora", "not_settled"),
        ("ch_erin_2", "erin", "not_duplicate"),
        ("ch_demo_006_2", "demo_006", "not_duplicate"),
        ("ch_demo_008_2", "demo_008", "refund_ceiling"),
        ("ch_bob_2", "alice", "not_found"),
        ("ch_missing", "alice", "not_found"),
    ],
)
async def test_refund_ineligible_cases(
    domain: Domain, charge_id: str, suffix: str, code: str
) -> None:
    """Reject earlier, pending, mismatched, distant, refunded, foreign and missing charges."""
    runtime, scope = domain
    with pytest.raises(DomainError) as exc:
        await issue_refund(
            runtime,
            persona(scope, suffix),
            charge_id=charge_id,
            amount_cents=1,
            reason="duplicate_charge",
            idempotency_key="case",
        )
    assert exc.value.code == code
    assert tuple(map(len, await receipts(runtime, scope))) == (0, 0)


@pytest.mark.parametrize(
    "offset,allowed", [(timedelta(hours=24), True), (timedelta(hours=24, microseconds=1), False)]
)
async def test_duplicate_window_boundary(domain: Domain, offset: timedelta, allowed: bool) -> None:
    """Check the exact 24-hour duplicate boundary against stored timestamps."""
    runtime, scope = domain
    async with runtime.factory.begin() as session:
        repo = Repository(session, Charge, sandbox_id=scope.sandbox_id)
        first, later = await repo.get("ch_alice_1"), await repo.get("ch_alice_2")
        first.charged_at = later.charged_at - offset
    if allowed:
        await refund(runtime, scope)
    else:
        with pytest.raises(DomainError) as exc:
            await refund(runtime, scope)
        assert exc.value.code == "not_duplicate"


async def test_partial_history_reduces_remaining_amount(domain: Domain) -> None:
    """Include seeded refunds in the ceiling, even though they predate operation receipts."""
    runtime, scope = domain
    scope = persona(scope, "demo_007")
    charge = await get_charge(runtime, scope, "ch_demo_007_2")
    await issue_refund(
        runtime,
        scope,
        charge_id=charge.id,
        amount_cents=charge.amount_cents - 1000,
        reason="duplicate_charge",
        idempotency_key="remainder",
    )
    with pytest.raises(DomainError) as exc:
        await issue_refund(
            runtime,
            scope,
            charge_id=charge.id,
            amount_cents=1,
            reason="duplicate_charge",
            idempotency_key="excess",
        )
    assert exc.value.code == "refund_ceiling"


@pytest.mark.parametrize(
    "suffix,fee,code",
    [
        ("cora", "fee_cora", "fee_limit"),
        ("cora", "fee_cora_prior", "already_reversed"),
        ("demo_010", "fee_demo_010", "fee_handoff"),
        ("alice", "fee_bob", "not_found"),
    ],
)
async def test_fee_ineligible_cases(domain: Domain, suffix: str, fee: str, code: str) -> None:
    """Refuse repeats, an already-reversed fee, a fee over forty dollars and foreign fees."""
    runtime, scope = domain
    with pytest.raises(DomainError) as exc:
        await reverse_fee(runtime, persona(scope, suffix), fee_id=fee, idempotency_key="fee-case")
    assert exc.value.code == code


@pytest.mark.parametrize(
    "offset,allowed", [(timedelta(0), False), (timedelta(microseconds=-1), True)]
)
async def test_rolling_fee_boundary(domain: Domain, offset: timedelta, allowed: bool) -> None:
    """An event exactly on the calendar cutoff counts; one microsecond earlier does not."""
    runtime, scope = domain
    scope = persona(scope, "cora")
    async with runtime.factory.begin() as session:
        sandbox = await session.get(Sandbox, scope.sandbox_id)
        prior = await Repository(session, FeeReversal, sandbox_id=scope.sandbox_id).get(
            "fr_cora_prior"
        )
        prior.created_at = calendar_cutoff(sandbox.as_of, 12) + offset
    if allowed:
        await reverse_fee(runtime, scope, fee_id="fee_cora", idempotency_key="boundary")
    else:
        with pytest.raises(DomainError) as exc:
            await reverse_fee(runtime, scope, fee_id="fee_cora", idempotency_key="boundary")
        assert exc.value.code == "fee_limit"


@pytest.mark.parametrize(
    "suffix,charge,code",
    [
        ("cora", "ch_cora_2", "not_settled"),
        ("diego", "ch_diego_1", "dispute_window"),
        ("demo_007", "ch_demo_007_2", "already_refunded"),
        ("demo_009", "ch_demo_009_1", "already_disputed"),
        ("alice", "ch_bob_1", "not_found"),
    ],
)
async def test_dispute_ineligible_cases(
    domain: Domain, suffix: str, charge: str, code: str
) -> None:
    """Reject persisted settlement, age, refund, existing-dispute and ownership violations."""
    runtime, scope = domain
    with pytest.raises(DomainError) as exc:
        await open_dispute(
            runtime,
            persona(scope, suffix),
            charge_id=charge,
            reason="Unknown",
            idempotency_key="dispute-case",
        )
    assert exc.value.code == code


async def test_refund_and_dispute_cannot_both_affect_same_charge(domain: Domain) -> None:
    """A disputed charge cannot subsequently be refunded through the support service."""
    runtime, scope = domain
    await open_dispute(
        runtime, scope, charge_id="ch_alice_2", reason="Unknown", idempotency_key="d"
    )
    with pytest.raises(DomainError) as exc:
        await refund(runtime, scope)
    assert exc.value.code == "already_disputed"


async def test_fraud_lock_cannot_be_downgraded_or_unlocked(domain: Domain) -> None:
    """An ordinary lock request preserves fraud status, and unlock remains blocked."""
    runtime, scope = domain
    scope = persona(scope, "bob")
    result = await lock_card(
        runtime, scope, card_id="card_bob", reason="customer_request", idempotency_key="lock"
    )
    assert result.status == "locked_fraud"
    with pytest.raises(DomainError) as exc:
        await unlock_card(runtime, scope, card_id="card_bob", idempotency_key="unlock")
    assert exc.value.code == "supervisor_required"
    assert tuple(map(len, await receipts(runtime, scope))) == (1, 1)


async def test_reads_are_scoped_filtered_and_exclude_internal_fields(domain: Domain) -> None:
    """Return only the current customer's facts, with exact filters and no internal notes or keys."""
    runtime, scope = domain
    assert (await get_customer_profile(runtime, scope)).name == "Alice"
    assert (
        len(await list_charges(runtime, scope, merchant="Corner Cafe", days=11, status="settled"))
        == 2
    )
    assert await list_charges(runtime, scope, days=1) == []
    assert await list_charges(runtime, scope, merchant="Other") == []
    assert await list_charges(runtime, scope, status="pending") == []
    assert len(await list_fees(runtime, scope, days=3)) == 1
    assert await list_fees(runtime, scope, days=2) == []
    assert "notes" not in (await list_tickets(runtime, scope))[0].model_dump()
    await refund(runtime, scope)
    assert (
        "idempotency_key"
        not in (await list_refunds(runtime, scope, charge_id="ch_alice_2"))[0].model_dump()
    )
    for bad in [
        scope.model_copy(update={"sandbox_id": "sbx_missing"}),
        scope.model_copy(update={"actor_id": "usr_bob"}),
    ]:
        with pytest.raises(DomainError) as exc:
            await get_customer_profile(runtime, bad)
        assert exc.value.code == "not_found"
    with pytest.raises(DomainError):
        await list_refunds(runtime, scope, charge_id="ch_bob_2")
    with pytest.raises(DomainError):
        await lock_card(
            runtime, scope, card_id="card_bob", reason="customer_request", idempotency_key="bad"
        )


async def test_database_enforces_receipt_uniqueness(domain: Domain) -> None:
    """The retry guarantee has a database constraint independent of repository filtering."""
    from sqlalchemy.exc import IntegrityError

    runtime, scope = domain
    await refund(runtime, scope)
    with pytest.raises(IntegrityError):
        async with runtime.factory.begin() as session:
            original = await session.scalar(
                select(OperationReceipt).where(OperationReceipt.sandbox_id == scope.sandbox_id)
            )
            session.add(
                OperationReceipt(
                    sandbox_id=scope.sandbox_id,
                    id="op_duplicate",
                    customer_id=scope.customer_id,
                    idempotency_key=original.idempotency_key,
                    request=original.request,
                    response=original.response,
                )
            )
            await session.flush()


async def test_same_key_is_independent_across_sandboxes(domain: Domain) -> None:
    """Identical local identities and keys in two visitor copies must create separate effects."""
    runtime, scope = domain
    second_id = f"sbx_second_{uuid4().hex}"
    async with runtime.factory.begin() as session:
        original = await session.get(Sandbox, scope.sandbox_id)
        await clone_sandbox(session, sandbox_id=second_id, source_id=original.source_sandbox_id)
    second = scope.model_copy(update={"sandbox_id": second_id})
    first_result = await refund(runtime, scope)
    second_result = await refund(runtime, second)
    assert first_result.record_id != second_result.record_id
    assert first_result.sandbox_id != second_result.sandbox_id
    assert tuple(map(len, await receipts(runtime, scope))) == (1, 1)
    assert tuple(map(len, await receipts(runtime, second))) == (1, 1)


@pytest.mark.parametrize("amount", [True, 1.0])
async def test_replay_cannot_equate_bool_or_float_with_integer(
    domain: Domain, amount: object
) -> None:
    """Python's equal numeric values cannot bypass strict cents validation on replay."""
    runtime, scope = domain
    await refund(runtime, scope, amount=1)
    with pytest.raises(DomainError) as exc:
        await refund(runtime, scope, amount=amount)
    assert exc.value.code == "invalid_amount"
    assert tuple(map(len, await receipts(runtime, scope))) == (1, 1)


@pytest.mark.parametrize("target", ["charge", "fee"])
async def test_future_records_cannot_be_changed(domain: Domain, target: str) -> None:
    """Scenario eligibility cannot act on a charge or fee that has not happened yet."""
    runtime, scope = domain
    async with runtime.factory.begin() as session:
        sandbox = await session.get(Sandbox, scope.sandbox_id)
        if target == "charge":
            row = await Repository(session, Charge, sandbox_id=scope.sandbox_id).get("ch_alice_2")
            row.charged_at = sandbox.as_of + timedelta(days=1)
        else:
            row = await Repository(session, Fee, sandbox_id=scope.sandbox_id).get("fee_alice")
            row.assessed_at = sandbox.as_of + timedelta(days=1)
    with pytest.raises(DomainError) as exc:
        if target == "charge":
            await refund(runtime, scope)
        else:
            await reverse_fee(runtime, scope, fee_id="fee_alice", idempotency_key="future")
    assert exc.value.code == f"future_{target}"
    assert tuple(map(len, await receipts(runtime, scope))) == (0, 0)


async def test_historical_business_key_collision_rolls_back_new_receipt(domain: Domain) -> None:
    """Imported fixture keys cannot be reused to create a second financial action."""
    runtime, scope = domain
    scope = persona(scope, "demo_007")
    with pytest.raises(DomainError) as exc:
        await issue_refund(
            runtime,
            scope,
            charge_id="ch_demo_007_2",
            amount_cents=1,
            reason="duplicate_charge",
            idempotency_key="seed:demo_007:refund",
        )
    assert exc.value.code == "conflict"
    assert tuple(map(len, await receipts(runtime, scope))) == (0, 0)
