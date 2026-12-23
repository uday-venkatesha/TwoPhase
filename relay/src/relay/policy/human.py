"""Resolve the amount a person reviews independently of model-supplied permission claims."""

from relay.policy.types import GateFacts, ProposedAction


def review_amount(action: ProposedAction, facts: GateFacts) -> int | None:
    """Bind fee reversals and disputes to the current amount even when their tool takes only an ID."""
    if action.tool == "issue_refund":
        amount = action.arguments.get("amount_cents")
        return amount if type(amount) is int else None
    if action.tool == "reverse_fee":
        return next(
            (row.amount_cents for row in facts.fees if row.id == action.arguments.get("fee_id")),
            None,
        )
    if action.tool == "open_dispute":
        return next(
            (
                row.amount_cents
                for row in facts.charges
                if row.id == action.arguments.get("charge_id")
            ),
            None,
        )
    return None
