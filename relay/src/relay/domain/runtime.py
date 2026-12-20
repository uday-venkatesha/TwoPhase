"""Commit the action, durable response and audit receipt as one unit of work."""

import json
from collections.abc import Awaitable, Callable
from datetime import datetime
from uuid import uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from relay.db.domain_repository import DomainRepository
from relay.db.models import AuditLog, OperationReceipt
from relay.domain.errors import DomainError
from relay.domain.rules import text_value
from relay.domain.types import ActionResult, CustomerScope
from relay.policy.schema import PolicyDocument

type Mutation = Callable[[DomainRepository, datetime], Awaitable[ActionResult]]


class DomainRuntime:
    """Hold explicit dependencies; each call uses its own transaction and session."""

    def __init__(self, factory: async_sessionmaker[AsyncSession], policies: PolicyDocument) -> None:
        """Inject the database and validated contract instead of opening global clients."""
        self.factory = factory
        self.policies = policies

    async def write(
        self,
        scope: CustomerScope,
        operation: str,
        key: str,
        payload: dict[str, object],
        mutate: Mutation,
    ) -> ActionResult:
        """Replay an identical request or atomically commit one action and audit event."""
        text_value(key, "idempotency_key", 200)
        request: dict[str, object] = {
            "operation": operation,
            "customer_id": scope.customer_id,
            "actor_id": scope.actor_id,
            "payload": payload,
        }
        try:
            async with self.factory.begin() as session:
                repo = DomainRepository(session, scope)
                _, sandbox = await repo.identity(write=True)
                instant = sandbox.as_of
                token = uuid4().hex
                receipt, fresh = await repo.reserve(
                    OperationReceipt(
                        sandbox_id=scope.sandbox_id,
                        id=f"op_{token}",
                        customer_id=scope.customer_id,
                        idempotency_key=key,
                        request=request,
                        response={},
                        created_at=instant,
                    )
                )
                if receipt.request != request:
                    raise DomainError(
                        "idempotency_conflict", "This retry key belongs to a different request"
                    )
                if not fresh:
                    return ActionResult.model_validate_json(json.dumps(receipt.response))
                result = await mutate(repo, instant)
                receipt.response = result.model_dump(mode="json")
                session.add(
                    AuditLog(
                        sandbox_id=scope.sandbox_id,
                        id=f"aud_{token}",
                        actor=scope.actor_id,
                        operation=operation,
                        created_at=instant,
                        details={
                            "receipt_id": receipt.id,
                            "customer_id": scope.customer_id,
                            "result": receipt.response,
                        },
                    )
                )
                await session.flush()
            # The transaction must commit before the caller can observe success.
            return result
        except IntegrityError as exc:
            # Historical fixture keys also have unique constraints in their business tables.
            if getattr(exc.orig, "sqlstate", None) == "23505":
                raise DomainError(
                    "conflict", "An action with this key or target already exists"
                ) from exc
            raise
