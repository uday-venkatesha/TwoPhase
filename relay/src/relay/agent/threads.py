"""Own development persona selection, thread authorization and private sandbox creation."""

from collections.abc import Awaitable, Callable
from typing import Literal
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from relay.db.domain_repository import DomainRepository
from relay.db.models import AgentThread, AuditLog, User
from relay.db.sandboxes import clone_sandbox
from relay.domain.errors import DomainError
from relay.domain.types import CustomerScope


class ThreadStore:
    """Check thread ownership before exposing any checkpoint data."""

    def __init__(
        self, factory: async_sessionmaker[AsyncSession], *, scope: CustomerScope | None = None
    ) -> None:
        """Use a fresh transaction for administrative thread operations."""
        self.factory = factory
        self.bound_scope = scope

    async def create(
        self,
        customer_id: str,
        backend: str,
        model_name: str,
        *,
        agent_config: Literal["naive", "gate", "gate_hitl", "full"] = "naive",
        prepare: Callable[[AsyncSession, str], Awaitable[None]] | None = None,
    ) -> AgentThread:
        """Clone fictional data and bind the selected customer persona atomically."""
        sandbox_id, thread_id = f"sbx_chat_{uuid4().hex}", f"thr_{uuid4().hex}"
        async with self.factory.begin() as session:
            await clone_sandbox(session, sandbox_id=sandbox_id)
            if prepare is not None:
                # Evaluation fixtures are administrative code, never model-visible tool arguments.
                await prepare(session, sandbox_id)
            user = await session.scalar(
                select(User).where(
                    User.sandbox_id == sandbox_id,
                    User.customer_id == customer_id,
                    User.role == "customer",
                )
            )
            if user is None:
                raise DomainError("not_found", "Customer persona not found")
            thread = AgentThread(
                sandbox_id=sandbox_id,
                id=thread_id,
                customer_id=customer_id,
                actor_id=user.id,
                backend=backend,
                model_name=model_name,
                agent_config=agent_config,
            )
            session.add(thread)
            session.add(
                AuditLog(
                    sandbox_id=sandbox_id,
                    id=f"aud_{uuid4().hex}",
                    actor=user.id,
                    operation="thread.create",
                    details={
                        "thread_id": thread_id,
                        "backend": backend,
                        "agent_config": agent_config,
                    },
                )
            )
        return thread

    async def owned(self, thread_id: str, customer_id: str) -> AgentThread:
        """Return the same error for absent and foreign threads, without reading their state."""
        async with self.factory.begin() as session:
            query = select(AgentThread).where(
                AgentThread.id == thread_id, AgentThread.customer_id == customer_id
            )
            if self.bound_scope is not None:
                query = query.where(
                    AgentThread.sandbox_id == self.bound_scope.sandbox_id,
                    AgentThread.customer_id == self.bound_scope.customer_id,
                    AgentThread.actor_id == self.bound_scope.actor_id,
                )
            thread = await session.scalar(query)
            if thread is None:
                raise DomainError("not_found", "Thread not found for this customer")
            await DomainRepository(session, self.scope(thread)).identity()
            return thread

    @staticmethod
    def scope(thread: AgentThread) -> CustomerScope:
        """Construct immutable identity from the stored thread, not conversation content."""
        return CustomerScope(
            sandbox_id=thread.sandbox_id, customer_id=thread.customer_id, actor_id=thread.actor_id
        )
