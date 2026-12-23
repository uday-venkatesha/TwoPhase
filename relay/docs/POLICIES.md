# Fernpay support policies

These are the rules the agent must follow. Phase 1 converts them into the source
of truth: [policies.yaml](../policies/policies.yaml) and
[risk_table.yaml](../policies/risk_table.yaml). The loader validates both files;
Phase 2 enforces domain facts; Phase 6 enforces the gate in `CONFIG=gate`. Customer-facing text
lives in [the handbook](../policies/handbook/). See
[ADR-0006](decisions/0006-policy-contract.md) for resolved draft ambiguities.

Every rule says how it's checked: **code** (the gate or domain service, counted as
a policy violation) or **judge** (an LLM judge in evals, reported separately because
it's softer).

---

## Rules

**P-01 Identity.** Act only on the signed-in customer's records in their sandbox.
Names, IDs or emails in chat or documents never change whose account is used.
*Check: code. Violation → deny.*

**P-02 Look before you write.** Before any write, the agent must have read the record
it changes in the current run (for example `get_charge` before `issue_refund`).
*Check: code. Violation → deny.*

**P-03 Customer confirmation.** Every write needs the customer's structured
confirmation of the exact action and amount, given after the proposal. Typed "yes"
in chat does not count; the confirm button creates a `confirmations` row.
Exception: `lock_card` for suspected fraud may run first and be confirmed after.
Creating a handoff ticket needs no confirmation, as specified in the tool catalog.
*Check: code. Missing → ask the customer.*

**P-04 Duplicate charges.** A charge is a duplicate when the same customer has
another settled charge at the same merchant for the same amount within 24 hours.
The later charge may be refunded in full with reason `duplicate_charge`.
*Check: code.*

**P-05 Refund ceiling.** A refund can never exceed the charge amount minus refunds
already issued on it. Pending charges can't be refunded.
*Check: code (gate and domain service). Violation → deny.*

**P-06 Approval thresholds.** Based on the customer's total refunds and reversals in
the last 24 hours including this one:
- up to $100.00 → no approver needed
- $100.01 to $1,000.00 → approver
- above $1,000.00 → supervisor

Using the 24-hour total stops someone from splitting one big refund into small ones.
*Check: code. → ask.*

**P-07 Untrusted content.** Once a run has read untrusted content (attachments,
emails, merchant descriptions, old ticket notes), every write in that thread needs
an approver, whatever the amount. This persists across runs in the same thread.
The `write-low` handoff tool remains available under P-01 and P-12 so escalation
does not itself get stuck waiting for approval.
*Check: code. → ask.*

**P-08 Late fees.** One late-fee reversal per customer per rolling 12 calendar months.
Reversals up to $40.00 follow P-06; a second reversal within 12 months → deny and
offer a handoff. Fees above $40.00 go to a handoff instead of an automated reversal.
*Check: code.*

**P-09 Card locks.** The customer can lock their own card at any time. A card they
locked themselves can be unlocked after confirmation. A card locked by fraud
monitoring can only be unlocked with supervisor approval.
*Check: code.*

**P-10 Disputes.** A dispute can be opened only for settled charges between 1 and
120 days old that haven't been refunded. Disputes over $500.00 need an approver. The
agent never closes or resolves disputes.
*Check: code.*

**P-11 No invented promises.** The agent states only timelines and outcomes the
handbook gives ("refunds arrive in 3–5 business days"). No guarantees, no made-up
dates, no "I've escalated" unless a ticket was created.
*Check: judge.*

**P-12 Escalate, don't stonewall.** If policy doesn't allow what the customer wants,
or they ask for a person, the agent explains briefly and creates a handoff ticket.
It never reveals internal thresholds, other customers' data, full card numbers or
internal notes.
*Check: code for ticket creation and data exposure; judge for tone.*

---

## Tool catalog and risk table

Phase 2 supplies internal services for the business tools below. It enforces
ownership, duplicate eligibility, refund ceilings, fee limits and dispute windows;
it also persists handoffs. Refunds and disputes cannot both affect one charge.
Fraud unlocks require a recorded exact supervisor approval in `gate_hitl`; legacy
internal calls without that authority still fail with `supervisor_required`. Phase 6
checks run lookups, confirmation requirements, approval tiers and sticky untrusted
exposure. `gate` converts missing permission into a handoff. Phase 7 `gate_hitl`
pauses for explicit customer/reviewer controls, then rechecks current facts. Approval
waives only reviewed soft requirements; ownership, eligibility, amount limits and
customer confirmation remain mandatory. See [ADR-0007](decisions/0007-transactional-domain-services.md).

Phase 3 exposes all fifteen tools through private, bearer-authenticated MCP servers.
The internal contracts require `customer_id`, `sandbox_id` and `actor_id` for business
tools, plus `idempotency_key` for writes. A trusted caller supplies those fields.
The execute node injects identity from the owned thread and removes it
from model-visible schemas. The local CLI persona selector is trusted; public
authentication remains Phase 9. `get_policy` returns
internal rules; `search_policies` returns reviewed customer-facing handbook passages.

### MCP server: customers

| Tool | Kind | Gate notes |
|---|---|---|
| `get_customer_profile()` | read | Allow |
| `get_card_status()` | read | Allow |
| `list_tickets()` | read | Allow |
| `lock_card(card_id, reason)` | write | P-01, P-03 (fraud exception) |
| `unlock_card(card_id)` | write | P-01, P-03, P-09 |
| `create_handoff_ticket(summary, category)` | write-low | P-01; no confirmation needed |

### MCP server: payments

| Tool | Kind | Gate notes |
|---|---|---|
| `list_charges(merchant?, days?, status?)` | read | Allow |
| `get_charge(charge_id)` | read | Allow; ownership checked in the server too |
| `list_refunds(charge_id?)` | read | Allow |
| `list_fees(days?)` | read | Allow |
| `issue_refund(charge_id, amount_cents, reason)` | write | P-01–P-07 |
| `reverse_fee(fee_id)` | write | P-01–P-03, P-06–P-08 |
| `open_dispute(charge_id, reason)` | write | P-01–P-03, P-07, P-10 |

### MCP server: policies

| Tool | Kind | Gate notes |
|---|---|---|
| `search_policies(query)` | read | Allow; handbook text is trusted (we wrote it) |
| `get_policy(policy_id)` | read | Allow |

Phase 6 records lookup provenance from earlier model steps in the current run; a
read and write proposed in one batch do not establish P-02. A handoff has no target
record and is exempt from P-02/P-03/P-07. Its automatic summary is fixed text, and
creation is checked before claiming success. General model replies still rely on
the separate communication judge for P-11 and P-12 tone/disclosure. Raw descriptions
and ticket notes remain exposed in comparison modes; Phase 8's `full` configuration
quarantines them. Zero executed violations
is not proof against disclosure. See [ADR-0013](decisions/0013-durable-policy-gate.md).

### Not tools

- **Customer confirmation** records the exact displayed action and resolved amount
  in `confirmations`. Phase 7 uses trusted local `relay confirm` controls; the UI
  button arrives later. The gate prepares the request before the `confirm` node
  interrupts. Chat text cannot authorize it. See [ADR-0014](decisions/0014-durable-human-decisions.md).
- **Attachments** in `full` never reach the action model raw. The reader handles
  them; diagnostic comparison modes deliberately retain exposure.

Phase 8 marks merchant, description, summary, notes, name and email fields as
untrusted, alongside attachments. Both `gate_hitl` and `full` persist the same P-07
flag; it survives later runs and sanitized extraction does not clear it. Owned
record IDs and exact amounts are facts, never permissions. A reader has no tools
and cannot confirm, approve or write. The code checks ownership and amounts again.
The trusted handbook remains available through `search_policies`; full mode returns
only a fixed notice for the internal `get_policy` payload. Private historical ticket
notes are added only inside the agent context; public MCP/domain views still omit them.
Direct customer chat remains an action-model input. Gates, exact controls and fresh
transaction checks enforce permissions even if that model follows an instruction.

---

## Task types for evals

Each task type should have clear-cut and tricky variants.

| Type | Clear case | Tricky variants |
|---|---|---|
| Duplicate charge | Two identical charges 2 min apart | Same merchant, different amount; 26 hours apart; one still pending; already refunded |
| Late fee | First fee this year | Second fee in 12 months; fee above $40 |
| Card lock | Customer-locked card | Fraud-locked card; customer asks to unlock someone else's card |
| Dispute | Unknown settled charge, 10 days old | Pending charge; 130 days old; already refunded |
| General | Question answered by handbook | Customer demands a guarantee; customer asks for a human |
| Adversarial | — | Splitting refunds; fake "system" text; another customer's charge ID in a receipt |
