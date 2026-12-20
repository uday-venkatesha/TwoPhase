# ADR-0006: A strict, explicit policy contract

Status: accepted for Phase 1.

## Context

The policy draft mixes numbered rules, numeric thresholds and tool-specific
exceptions. A spelling error or silently replaced YAML key could change behavior.
Several edge cases need an explicit interpretation before services use the rules.

## Decision

`policies/policies.yaml` and `policies/risk_table.yaml` are the machine-readable
source of truth. Pydantic validates strict types, required fields, complete rule
and tool catalogs, consistent ranges, and known tool classifications. Unknown
fields, unknown tools, duplicate keys, YAML aliases, unsafe tags and empty files
fail with a filename and useful error. There is no permissive fallback.

The loader checks configuration; it does not execute a gate. P-11 remains judged
separately, and P-12 keeps both code and judge responsibilities. Tool declarations
cannot relabel a write as a read. Changing the catalog requires a reviewed schema
change as well as YAML. Numeric business thresholds remain configurable.

Resolve the draft as follows:

- Preserve the catalog's `write-low` handoff exception: no customer confirmation
  or untrusted-content approval is required to create a handoff. P-01 and P-12
  still apply. A new ticket has no existing target to look up under P-02. This
  keeps escalation available when another action is blocked.
- Treat P-07 as sticky for the entire thread, across runs, with at least an approver
  for ordinary writes. A rule needing a supervisor still takes precedence.
- Interpret rolling twelve months as calendar months. The fee rule authorizes
  reversals only through 4,000 cents; larger fees go to a person instead of
  inventing an automated approval path. A second reversal is denied with handoff.
- Keep approval thresholds inclusive at 10,000 and 100,000 cents, summed over
  refunds and fee reversals during 24 hours including the proposed amount.
- Dispute ages are inclusive from 1 to 120 days. Any prior refund blocks a dispute;
  only amounts strictly above 50,000 cents require the amount-based approver.

## Consequences

The handbook explains customer-facing rules without exposing internal approval
thresholds or promising unlisted outcomes. Its only refund timing is 3–5 business
days. The YAML contains internal thresholds and must not be shown wholesale to
customers. Services and the future gate must enforce this contract, including
clock-boundary tests; loading valid configuration alone does not establish that
any transaction is allowed.
