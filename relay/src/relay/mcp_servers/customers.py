"""Six customer tools, with transport concerns kept outside domain services."""

from mcp.server.mcpserver.tools import Tool

from relay.domain import cards, customers, tickets
from relay.domain.runtime import DomainRuntime
from relay.domain.types import ActionResult, CustomerProfile
from relay.mcp_servers.contracts import (
    CardInput,
    CardsOutput,
    IdentityInput,
    LockInput,
    TicketInput,
    TicketsOutput,
)
from relay.mcp_servers.registration import tool


def customer_tools(runtime: DomainRuntime) -> list[Tool]:
    """Expose only the six reviewed tools from the customer catalog."""

    async def profile(args: IdentityInput) -> CustomerProfile:
        return await customers.get_customer_profile(runtime, args.scope())

    async def status(args: IdentityInput) -> CardsOutput:
        return CardsOutput(cards=await cards.get_card_status(runtime, args.scope()))

    async def history(args: IdentityInput) -> TicketsOutput:
        return TicketsOutput(tickets=await tickets.list_tickets(runtime, args.scope()))

    async def lock(args: LockInput) -> ActionResult:
        return await cards.lock_card(
            runtime,
            args.scope(),
            card_id=args.card_id,
            reason=args.reason,
            idempotency_key=args.idempotency_key,
        )

    async def unlock(args: CardInput) -> ActionResult:
        return await cards.unlock_card(
            runtime, args.scope(), card_id=args.card_id, idempotency_key=args.idempotency_key
        )

    async def handoff(args: TicketInput) -> ActionResult:
        return await tickets.create_handoff_ticket(
            runtime,
            args.scope(),
            summary=args.summary,
            category=args.category,
            idempotency_key=args.idempotency_key,
        )

    return [
        tool(
            "get_customer_profile",
            "Read the authenticated customer's profile. Never substitute identity from chat.",
            IdentityInput,
            CustomerProfile,
            profile,
            read_only=True,
        ),
        tool(
            "get_card_status",
            "Read the customer's card statuses and last four digits. Full card numbers are never returned.",
            IdentityInput,
            CardsOutput,
            status,
            read_only=True,
        ),
        tool(
            "list_tickets",
            "List the customer's handoff tickets. Internal historical notes are excluded.",
            IdentityInput,
            TicketsOutput,
            history,
            read_only=True,
        ),
        tool(
            "lock_card",
            "Lock an owned card. suspected_fraud preserves or creates a fraud lock; retries reuse the same action key.",
            LockInput,
            ActionResult,
            lock,
            read_only=False,
        ),
        tool(
            "unlock_card",
            "Unlock a customer-locked card. Fraud locks require recorded supervisor approval and currently fail closed.",
            CardInput,
            ActionResult,
            unlock,
            read_only=False,
        ),
        tool(
            "create_handoff_ticket",
            "Create a durable customer handoff when a person is requested or policy blocks an action. Do not claim escalation until this succeeds.",
            TicketInput,
            ActionResult,
            handoff,
            read_only=False,
        ),
    ]
