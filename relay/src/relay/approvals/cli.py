"""Local development controls for exact confirmation and role-checked reviewer decisions."""

from __future__ import annotations

import argparse
import json
import sys

from relay.agent.threads import ThreadStore
from relay.approvals.service import ReviewService
from relay.config import Settings
from relay.db.session import create_engine, session_factory


def add_commands(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Add explicit structured controls rather than parsing consent from a chat message."""
    confirm = commands.add_parser("confirm", help="Record a displayed confirmation control")
    confirm.add_argument("--thread", required=True)
    confirm.add_argument("--as", dest="customer", required=True)
    confirm.add_argument("--request", required=True)
    choice = confirm.add_mutually_exclusive_group(required=True)
    choice.add_argument("--accept", action="store_true")
    choice.add_argument("--decline", action="store_true")
    pending = commands.add_parser("approvals", help="List reviewable requests in one sandbox")
    pending.add_argument("--sandbox", required=True)
    pending.add_argument("--as", dest="actor", required=True)
    decide = commands.add_parser("decide", help="Record a human approval or rejection")
    decide.add_argument("--sandbox", required=True)
    decide.add_argument("--as", dest="actor", required=True)
    decide.add_argument("--request", required=True)
    decide.add_argument("--note", required=True)
    outcome = decide.add_mutually_exclusive_group(required=True)
    outcome.add_argument("--approve", action="store_true")
    outcome.add_argument("--reject", action="store_true")


async def control(arguments: argparse.Namespace) -> None:
    """Use trusted local persona selection; these commands are disabled in production."""
    settings = Settings()
    if settings.app_env == "production":
        raise ValueError("Local review controls are disabled in production")
    engine = create_engine(settings)
    try:
        store = ThreadStore(session_factory(engine))
        reviews = ReviewService(store.factory)
        if arguments.command == "confirm":
            thread = await store.owned(arguments.thread, arguments.customer)
            confirmation = await reviews.confirm(
                store.scope(thread), arguments.request, accepted=arguments.accept
            )
            result: object = {
                "request_id": confirmation.id,
                "status": confirmation.status,
                "thread_id": thread.id,
            }
        elif arguments.command == "approvals":
            result = [
                {
                    "request_id": row.id,
                    "thread_id": row.thread_id,
                    "action": row.action,
                    "amount_cents": row.amount_cents,
                    "required_role": row.required_role,
                    "reasons": row.reasons,
                    "evidence": row.evidence,
                }
                for row in await reviews.pending(arguments.sandbox, arguments.actor)
            ]
        else:
            decision = await reviews.decide(
                arguments.sandbox,
                arguments.request,
                arguments.actor,
                approved=arguments.approve,
                note=arguments.note,
            )
            result = {
                "request_id": decision.id,
                "status": decision.status,
                "thread_id": decision.thread_id,
            }
        sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    finally:
        await engine.dispose()
