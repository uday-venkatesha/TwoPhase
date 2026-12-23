"""Decide allow, ask or deny using plain facts; perform no I/O and never consult model text."""

import json
from datetime import timedelta

from pydantic import ValidationError

from relay.domain.rules import calendar_cutoff
from relay.mcp_servers.contracts import (
    CardInput,
    ChargeInput,
    ChargesInput,
    DisputeInput,
    FeesInput,
    IdentityInput,
    Input,
    LockInput,
    PolicyInput,
    RefundInput,
    RefundsInput,
    ReversalInput,
    SearchInput,
    TicketInput,
)
from relay.policy.schema import PolicyBundle, RuleId
from relay.policy.types import (
    CardFact,
    ChargeFact,
    FeeFact,
    GateDecision,
    GateFacts,
    GateState,
    OwnedFact,
    ProposedAction,
    RuleHit,
)

INPUTS: dict[str, type[Input]] = {
    "get_customer_profile": IdentityInput,
    "get_card_status": IdentityInput,
    "list_tickets": IdentityInput,
    "lock_card": LockInput,
    "unlock_card": CardInput,
    "create_handoff_ticket": TicketInput,
    "list_charges": ChargesInput,
    "get_charge": ChargeInput,
    "list_refunds": RefundsInput,
    "list_fees": FeesInput,
    "issue_refund": RefundInput,
    "reverse_fee": ReversalInput,
    "open_dispute": DisputeInput,
    "search_policies": SearchInput,
    "get_policy": PolicyInput,
}
CONTEXT_FIELDS = frozenset({"sandbox_id", "customer_id", "actor_id", "idempotency_key"})


def owns(state: GateState, row: OwnedFact) -> bool:
    """Require both sandbox and customer identity; matching a local record ID is insufficient."""
    return (row.sandbox_id, row.customer_id) == (state.scope.sandbox_id, state.scope.customer_id)


def valid_arguments(action: ProposedAction, state: GateState) -> bool:
    """Validate against the actual strict MCP contract, injecting context from trusted state."""
    contract = INPUTS[action.tool]
    arguments = dict(action.arguments)
    if issubclass(contract, IdentityInput):
        arguments.update(state.scope.model_dump())
    if "idempotency_key" in contract.model_fields:
        arguments["idempotency_key"] = action.key
    try:
        contract.model_validate(arguments, strict=True)
    except ValidationError:
        return False
    return True


def is_confirmed(action: ProposedAction, state: GateState) -> bool:
    """Bind consent to exact identity, proposal, arguments and a later structured event."""
    confirmation = state.confirmation
    return bool(
        confirmation is not None
        and confirmation.source == "structured_event"
        and (confirmation.sandbox_id, confirmation.customer_id)
        == (state.scope.sandbox_id, state.scope.customer_id)
        and confirmation.proposal_key == action.key
        and confirmation.tool == action.tool
        and confirmation.confirmed_at > action.proposed_at
        and json.dumps(confirmation.arguments, sort_keys=True)
        == json.dumps(action.arguments, sort_keys=True)
    )


def approval_covers(action: ProposedAction, state: GateState, rule: RuleId, role: str) -> bool:
    """Accept only the exact action and reviewed rule with adequate recorded reviewer authority."""
    grant = state.approval
    return bool(
        grant is not None
        and (grant.sandbox_id, grant.customer_id)
        == (state.scope.sandbox_id, state.scope.customer_id)
        and grant.proposal_key == action.key
        and grant.tool == action.tool
        and json.dumps(grant.arguments, sort_keys=True)
        == json.dumps(action.arguments, sort_keys=True)
        and grant.approved_at > action.proposed_at
        and rule in grant.reviewed_rules
        and (grant.role == "supervisor" or role == "approver")
    )


def decide(
    action: ProposedAction, state: GateState, facts: GateFacts, bundle: PolicyBundle
) -> GateDecision:
    """Follow the documented check order; a hard denial wins over all accumulated review needs."""
    policy, risks = bundle.policies, bundle.risk_table.tools
    checked: list[RuleId] = []
    asks: list[RuleHit] = []
    role: str | None = None

    def deny(rule: RuleId, code: str) -> GateDecision:
        return GateDecision(
            verdict="deny",
            reasons=(RuleHit(rule_id=rule, code=code),),
            checked=tuple(dict.fromkeys([*checked, rule])),
        )

    if action.tool not in risks or action.tool not in INPUTS:
        return deny("P-01", "unknown_tool")
    if CONTEXT_FIELDS.intersection(action.arguments):
        return deny("P-01", "context_argument_forbidden")
    risk = risks[action.tool]
    checked.append("P-01")
    if risk.kind == "read":
        return (
            GateDecision(verdict="allow", checked=tuple(checked))
            if valid_arguments(action, state)
            else deny("P-01", "invalid_arguments")
        )
    if risk.kind == "write-low":
        if not valid_arguments(action, state):
            return deny("P-12", "invalid_handoff")
        return GateDecision(verdict="allow", checked=("P-01", "P-12"))

    records: tuple[OwnedFact, ...]
    if action.tool in ("issue_refund", "open_dispute"):
        records, field = facts.charges, "charge_id"
    elif action.tool == "reverse_fee":
        records, field = facts.fees, "fee_id"
    else:
        records, field = facts.cards, "card_id"
    target = next(
        (row for row in records if row.id == action.arguments.get(field) and owns(state, row)), None
    )
    if target is None:
        return deny("P-01", "target_not_owned")
    checked.append("P-02")
    if target.id not in state.looked_up:
        return deny("P-02", "lookup_required")

    refunds = tuple(row for row in facts.refunds if owns(state, row))
    reversals = tuple(row for row in facts.reversals if owns(state, row))
    refunded = sum(row.amount_cents for row in refunds if row.target_id == target.id)
    disputed = any(row.charge_id == target.id and owns(state, row) for row in facts.disputes)
    amount = 0
    if action.tool == "issue_refund":
        checked.append("P-05")
        assert isinstance(target, ChargeFact)
        requested = action.arguments.get("amount_cents")
        if (
            type(requested) is not int
            or not 0 < requested <= 2**63 - 1
            or target.status != "settled"
            or requested > target.amount_cents - refunded
        ):
            return deny("P-05", "refund_ceiling_or_status")
        amount = requested
        checked.append("P-04")
        if (
            not valid_arguments(action, state)
            or disputed
            or target.charged_at > facts.as_of
            or not any(
                owns(state, row)
                and row.status == "settled"
                and row.merchant == target.merchant
                and row.amount_cents == target.amount_cents
                and timedelta(0)
                < target.charged_at - row.charged_at
                <= timedelta(hours=policy.duplicate.window_hours)
                for row in facts.charges
            )
        ):
            return deny("P-04", "not_refundable_duplicate")
    elif action.tool == "reverse_fee":
        checked.append("P-08")
        assert isinstance(target, FeeFact)
        amount = target.amount_cents
        recent = sum(
            calendar_cutoff(facts.as_of, policy.late_fees.rolling_months)
            <= row.created_at
            <= facts.as_of
            for row in reversals
        )
        if (
            not valid_arguments(action, state)
            or target.assessed_at > facts.as_of
            or amount > policy.late_fees.max_amount_cents
            or recent >= policy.late_fees.max_reversals
            or any(row.target_id == target.id for row in reversals)
        ):
            return deny("P-08", "fee_requires_handoff")
    elif action.tool in ("lock_card", "unlock_card"):
        checked.append("P-09")
        assert isinstance(target, CardFact)
        if not valid_arguments(action, state):
            return deny("P-09", "invalid_card_action")
        if action.tool == "unlock_card" and target.status == "locked_fraud":
            asks.append(RuleHit(rule_id="P-09", code="fraud_unlock_supervisor"))
            role = "supervisor"
    elif action.tool == "open_dispute":
        checked.append("P-10")
        assert isinstance(target, ChargeFact)
        age = facts.as_of - target.charged_at
        if (
            not valid_arguments(action, state)
            or target.status != "settled"
            or not timedelta(days=policy.disputes.min_age_days)
            <= age
            <= timedelta(days=policy.disputes.max_age_days)
            or refunded
            or disputed
        ):
            return deny("P-10", "dispute_ineligible")
        if target.amount_cents > policy.disputes.approver_above_cents:
            asks.append(RuleHit(rule_id="P-10", code="dispute_review"))
            role = "approver"

    checked.append("P-03")
    confirmation_needed = not (
        action.tool == "lock_card" and action.arguments.get("reason") == "suspected_fraud"
    ) and not is_confirmed(action, state)
    if confirmation_needed:
        asks.append(RuleHit(rule_id="P-03", code="structured_confirmation_required"))
    if action.tool in ("issue_refund", "reverse_fee"):
        checked.append("P-06")
        total = amount + sum(
            row.amount_cents
            for row in (*refunds, *reversals)
            if facts.as_of - timedelta(hours=policy.approvals.window_hours)
            <= row.created_at
            <= facts.as_of
        )
        if total > policy.approvals.no_approver_max_cents:
            role = "supervisor" if total > policy.approvals.approver_max_cents else "approver"
            asks.append(RuleHit(rule_id="P-06", code="rolling_total_review"))
    checked.append("P-07")
    if state.untrusted_seen:
        role = role or "approver"
        asks.append(RuleHit(rule_id="P-07", code="untrusted_content_review"))
    asks = [
        hit
        for hit in asks
        if hit.rule_id == "P-03"
        or not approval_covers(
            action,
            state,
            hit.rule_id,
            "supervisor"
            if hit.rule_id == "P-09" or (hit.rule_id == "P-06" and role == "supervisor")
            else "approver",
        )
    ]
    if asks:
        return GateDecision(
            verdict="ask",
            reasons=tuple(asks),
            needs="confirmation"
            if confirmation_needed
            else "supervisor"
            if any(
                hit.rule_id == "P-09" or (hit.rule_id == "P-06" and role == "supervisor")
                for hit in asks
            )
            else "approver",
            checked=tuple(checked),
        )
    return GateDecision(verdict="allow", checked=tuple(checked))
