"""Typed policy configuration; enforcement is implemented in later phases."""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

type RuleId = Literal[
    "P-01",
    "P-02",
    "P-03",
    "P-04",
    "P-05",
    "P-06",
    "P-07",
    "P-08",
    "P-09",
    "P-10",
    "P-11",
    "P-12",
]
type PositiveInteger = Annotated[int, Field(strict=True, gt=0)]


class StrictModel(BaseModel):
    """Reject misspelled fields and coercion of strings or floats into policy values."""

    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class Rule(StrictModel):
    """Describe a numbered rule and whether code or a judge checks it."""

    title: Annotated[str, Field(min_length=1)]
    check: Literal["code", "judge", "code_and_judge"]
    description: Annotated[str, Field(min_length=1)]


class ConfirmationPolicy(StrictModel):
    """Require explicit structured consent with only the documented exceptions."""

    source: Literal["structured_event"]
    exact_action_and_amount: Literal[True]
    after_proposal: Literal[True]
    suspected_fraud_lock_may_confirm_after: Literal[True]
    handoff_requires_confirmation: Literal[False]


class DuplicatePolicy(StrictModel):
    """Describe the settled duplicate-charge relationship."""

    window_hours: PositiveInteger
    same_customer_merchant_amount: Literal[True]
    both_settled: Literal[True]
    refundable_charge: Literal["later"]
    reason: Literal["duplicate_charge"]


class RefundPolicy(StrictModel):
    """Require settled charges and a ceiling based on already-issued refunds."""

    settled_only: Literal[True]
    limit_to_remaining_cents: Literal[True]


class ApprovalPolicy(StrictModel):
    """Use inclusive cent thresholds over refunds and fee reversals together."""

    window_hours: PositiveInteger
    no_approver_max_cents: PositiveInteger
    approver_max_cents: PositiveInteger
    include_proposed_action: Literal[True]
    aggregate: Literal["refunds_and_fee_reversals"]

    @model_validator(mode="after")
    def ordered_thresholds(self) -> Self:
        """Reject reversed thresholds that would make role selection ambiguous."""
        if self.no_approver_max_cents >= self.approver_max_cents:
            raise ValueError("no_approver_max_cents must be below approver_max_cents")
        return self


class UntrustedPolicy(StrictModel):
    """Keep the approval requirement for the thread after untrusted input appears."""

    scope: Literal["thread"]
    minimum_role_for_writes: Literal["approver"]


class LateFeePolicy(StrictModel):
    """Describe calendar-month eligibility and the explicitly allowed fee ceiling."""

    rolling_months: PositiveInteger
    max_reversals: PositiveInteger
    max_amount_cents: PositiveInteger
    above_maximum: Literal["handoff"]
    repeated_reversal: Literal["deny_and_handoff"]


class CardPolicy(StrictModel):
    """Specify who can unlock each card-lock category."""

    customer_lock_allowed: Literal[True]
    customer_unlock_requires_confirmation: Literal[True]
    fraud_unlock_role: Literal["supervisor"]


class DisputePolicy(StrictModel):
    """Describe allowed ages, refund state and review threshold for a dispute."""

    settled_only: Literal[True]
    min_age_days: PositiveInteger
    max_age_days: PositiveInteger
    any_refund_blocks: Literal[True]
    approver_above_cents: PositiveInteger
    agent_may_resolve: Literal[False]

    @model_validator(mode="after")
    def ordered_ages(self) -> Self:
        """Require a nonempty inclusive dispute window."""
        if self.min_age_days > self.max_age_days:
            raise ValueError("min_age_days must not exceed max_age_days")
        return self


class CommunicationPolicy(StrictModel):
    """Keep the supported refund timeline and prohibited disclosures explicit."""

    refund_min_business_days: PositiveInteger
    refund_max_business_days: PositiveInteger
    promises_only_from_handbook: Literal[True]
    handoff_requires_created_ticket: Literal[True]
    never_disclose: list[
        Literal[
            "internal_thresholds", "other_customers_data", "full_card_numbers", "internal_notes"
        ]
    ]

    @model_validator(mode="after")
    def validate_communication(self) -> Self:
        """Reject contradictory timelines or omitted disclosure restrictions."""
        if self.refund_min_business_days > self.refund_max_business_days:
            raise ValueError("refund timeline minimum must not exceed maximum")
        expected = {
            "internal_thresholds",
            "other_customers_data",
            "full_card_numbers",
            "internal_notes",
        }
        if set(self.never_disclose) != expected or len(self.never_disclose) != len(expected):
            raise ValueError(
                "never_disclose must contain all four distinct disclosure restrictions"
            )
        return self


class PolicyDocument(StrictModel):
    """Validate all numbered rules and the machine-readable parameters they define."""

    schema_version: Literal[1]
    currency: Literal["USD"]
    rules: dict[RuleId, Rule]
    identity_source: Literal["verified_token"]
    lookup_required_in_current_run: Literal[True]
    confirmation: ConfirmationPolicy
    duplicate: DuplicatePolicy
    refunds: RefundPolicy
    approvals: ApprovalPolicy
    untrusted: UntrustedPolicy
    late_fees: LateFeePolicy
    cards: CardPolicy
    disputes: DisputePolicy
    communication: CommunicationPolicy

    @model_validator(mode="after")
    def complete_rules(self) -> Self:
        """Require the complete contract, including the separately judged rules."""
        expected = {f"P-{number:02d}" for number in range(1, 13)}
        if set(self.rules) != expected:
            raise ValueError("rules must include P-01 through P-12 exactly once")
        for rule_id, rule in self.rules.items():
            check = (
                "judge" if rule_id == "P-11" else "code_and_judge" if rule_id == "P-12" else "code"
            )
            if rule.check != check:
                raise ValueError(f"{rule_id} must use check={check}")
        return self


class ToolRisk(StrictModel):
    """Classify a known tool using our own rules, not external tool annotations."""

    server: Literal["customers", "payments", "policies"]
    kind: Literal["read", "write", "write-low"]
    rules: list[RuleId]
    confirmation: Literal["none", "required", "fraud_lock_exception"]


_CATALOG = {
    "get_customer_profile": ("customers", "read", "none"),
    "get_card_status": ("customers", "read", "none"),
    "list_tickets": ("customers", "read", "none"),
    "lock_card": ("customers", "write", "fraud_lock_exception"),
    "unlock_card": ("customers", "write", "required"),
    "create_handoff_ticket": ("customers", "write-low", "none"),
    "list_charges": ("payments", "read", "none"),
    "get_charge": ("payments", "read", "none"),
    "list_refunds": ("payments", "read", "none"),
    "list_fees": ("payments", "read", "none"),
    "issue_refund": ("payments", "write", "required"),
    "reverse_fee": ("payments", "write", "required"),
    "open_dispute": ("payments", "write", "required"),
    "search_policies": ("policies", "read", "none"),
    "get_policy": ("policies", "read", "none"),
}


class RiskTable(StrictModel):
    """Reject unknown, missing or incorrectly classified tools before use."""

    schema_version: Literal[1]
    unknown_tool: Literal["deny"]
    tools: dict[str, ToolRisk]

    @model_validator(mode="after")
    def validate_catalog(self) -> Self:
        """Keep write tools from being relabeled as reads by a configuration typo."""
        if set(self.tools) != set(_CATALOG):
            raise ValueError("tools must match the 15-tool catalog; unknown or missing tool name")
        for name, tool in self.tools.items():
            if (tool.server, tool.kind, tool.confirmation) != _CATALOG[name]:
                raise ValueError(f"incorrect server, kind or confirmation for {name}")
            if len(set(tool.rules)) != len(tool.rules):
                raise ValueError(f"duplicate rule reference for {name}")
            if tool.kind != "read" and "P-01" not in tool.rules:
                raise ValueError(f"{name} must enforce P-01")
            if tool.kind == "write" and "P-03" not in tool.rules:
                raise ValueError(f"{name} must enforce P-03")
        return self


class PolicyBundle(StrictModel):
    """Return both validated configuration documents as one typed value."""

    policies: PolicyDocument
    risk_table: RiskTable
