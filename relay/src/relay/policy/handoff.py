"""Build safe automatic escalation without forwarding untrusted proposal text to a person."""

from relay.llm.types import JsonObject
from relay.policy.types import GateDecision, ProposedAction


def handoff_action(action: ProposedAction, decision: GateDecision) -> ProposedAction:
    """Use a deterministic retry key and a fixed summary; keep raw evidence in the private audit."""
    categories = {
        "issue_refund": "refund_review",
        "reverse_fee": "fee_review",
        "open_dispute": "dispute_review",
        "lock_card": "card_review",
        "unlock_card": "card_review",
    }
    category = (
        "fraud_review"
        if any(
            hit.rule_id == "P-09" and hit.code == "fraud_unlock_supervisor"
            for hit in decision.reasons
        )
        else categories.get(action.tool, "policy_review")
    )
    return ProposedAction(
        tool="create_handoff_ticket",
        arguments={
            "summary": "The requested action could not be completed automatically. A support specialist should review this request and its audited evidence.",
            "category": category,
        },
        key=action.key + ":handoff",
        proposed_at=action.proposed_at,
    )


def ticket_created(result: JsonObject) -> bool:
    """Require the typed tool's actual creation result before claiming escalation."""
    record_id = result.get("record_id")
    return (
        "error" not in result
        and result.get("operation") == "create_handoff_ticket"
        and isinstance(record_id, str)
        and record_id.startswith("tkt_")
        and result.get("status") == "open"
    )


def handoff_message(decision: GateDecision, created: bool) -> str:
    """Keep internal rule identifiers and thresholds out of customer-visible explanations."""
    if not created:
        return (
            "I could not complete that action or create a support ticket. Please contact support."
        )
    if any(
        hit.rule_id == "P-09" and hit.code == "fraud_unlock_supervisor" for hit in decision.reasons
    ):
        return "A supervisor must review the fraud lock. I created a support ticket."
    return "I cannot complete that action automatically. I created a support ticket for review."
