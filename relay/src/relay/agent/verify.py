"""Verify actual committed effects independently of the model's or tool response's claims."""

from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from relay.agent.tools import HIDDEN_FIELDS
from relay.db.domain_repository import DomainRepository
from relay.db.models import AuditLog, Card, Dispute, FeeReversal, OperationReceipt, Refund, Ticket
from relay.domain.errors import DomainError
from relay.domain.types import CustomerScope
from relay.llm.types import JsonObject
from relay.policy.store import same_json
from relay.policy.types import ProposedAction


async def verify_write(
    factory: async_sessionmaker[AsyncSession],
    scope: CustomerScope,
    action: ProposedAction,
    result: JsonObject,
) -> None:
    """Require the exact receipt, linked policy proofs and owned business row before reporting success."""
    async with factory.begin() as session:
        repo = DomainRepository(session, scope)
        await repo.identity(write=True)
        receipt = await session.scalar(
            select(OperationReceipt).where(
                OperationReceipt.sandbox_id == scope.sandbox_id,
                OperationReceipt.customer_id == scope.customer_id,
                OperationReceipt.idempotency_key == action.key,
            )
        )
        if (
            receipt is None
            or receipt.request.get("operation") != action.tool
            or not same_json(receipt.request.get("payload"), action.arguments)
            or not same_json(
                {key: value for key, value in receipt.response.items() if key not in HIDDEN_FIELDS},
                result,
            )
        ):
            raise DomainError("verification_failed", "The requested result could not be verified")
        audits = list(
            await session.scalars(
                select(AuditLog).where(
                    AuditLog.sandbox_id == scope.sandbox_id,
                    AuditLog.operation == action.tool,
                    AuditLog.details["receipt_id"].astext == receipt.id,
                )
            )
        )
        if (
            len(audits) != 1
            or not audits[0].details.get("gate_audit_id")
            or not audits[0].details.get("gate_recheck_audit_id")
        ):
            raise DomainError("verification_failed", "The requested result could not be verified")
        for field, operation in (
            ("gate_audit_id", "policy.gate"),
            ("gate_recheck_audit_id", "policy.recheck"),
        ):
            proof = await session.get(AuditLog, (scope.sandbox_id, str(audits[0].details[field])))
            if (
                proof is None
                or proof.operation != operation
                or proof.actor != scope.actor_id
                or not same_json(proof.details.get("action"), action.model_dump(mode="json"))
            ):
                raise DomainError(
                    "verification_failed", "The requested result could not be verified"
                )
            verdict = proof.details.get("decision")
            if not isinstance(verdict, dict) or verdict.get("verdict") != "allow":
                raise DomainError(
                    "verification_failed", "The requested result could not be verified"
                )
        record_id = str(receipt.response.get("record_id"))
        if action.tool == "issue_refund":
            refund = await repo.get(Refund, record_id)
            valid = refund.charge_id == action.arguments.get(
                "charge_id"
            ) and refund.amount_cents == action.arguments.get("amount_cents")
        elif action.tool == "reverse_fee":
            reversal = await repo.get(FeeReversal, record_id)
            valid = reversal.fee_id == action.arguments.get(
                "fee_id"
            ) and reversal.amount_cents == receipt.response.get("amount_cents")
        elif action.tool == "open_dispute":
            dispute = await repo.get(Dispute, record_id)
            valid = dispute.charge_id == action.arguments.get(
                "charge_id"
            ) and dispute.status == receipt.response.get("status")
        elif action.tool in ("lock_card", "unlock_card"):
            card = await repo.get(Card, record_id)
            valid = card.id == action.arguments.get(
                "card_id"
            ) and card.status == receipt.response.get("status")
        elif action.tool == "create_handoff_ticket":
            ticket = await repo.get(Ticket, record_id)
            valid = ticket.category == action.arguments.get("category") and ticket.status == "open"
        else:
            valid = False
        if not valid:
            raise DomainError("verification_failed", "The requested result could not be verified")
        audit_id = f"aud_verify_{uuid5(NAMESPACE_URL, 'relay:verify:' + action.key).hex}"
        if await session.get(AuditLog, (scope.sandbox_id, audit_id)) is None:
            session.add(
                AuditLog(
                    sandbox_id=scope.sandbox_id,
                    id=audit_id,
                    actor=scope.actor_id,
                    operation="policy.verified",
                    details={
                        "retry_key": action.key,
                        "receipt_id": receipt.id,
                        "record_id": record_id,
                    },
                )
            )
