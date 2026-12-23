# ADR-0013: Durable policy decisions and transactional rechecks

**Status:** accepted for Phase 6 · **Date:** 2026-12-23 UTC

## Context

The naive baseline can achieve the requested database outcome without structured
confirmation or human approval. A graph-only allow can also become stale between
review and the eventual MCP write. Recovery must preserve the exact proposal and
prevent both duplicate financial effects and duplicate automatic tickets.

## Options considered

1. Trust a checkpoint's allow flag: simple, but it neither proves durable review nor
   protects against facts changing before the service mutation.
2. Recheck only in MCP: protects the write but loses the explicit graph decision,
   safe escalation path and evidence for proposals rejected before dispatch.
3. Record a primary graph decision and recheck at the transaction boundary: extra
   database work, but independently enforceable authorization and useful evidence.

## Decision

Use option 3. `decide(action, state, facts, bundle)` is a pure function with the
architecture's ordered checks. The first hard denial wins; asks retain all
applicable reason IDs. Read inputs are validated, and model-provided identity or
retry keys are forbidden. Handoffs are the explicit lookup/confirmation/untrusted
exception; unknown tool names cannot inherit that exception.

Migration 0005 binds threads to `naive` or `gate` and persists `untrusted_seen`.
Existing conversations default to naive. Opening a thread with another configuration
fails before checkpoint access. The explicit naive mode remains local development/
test only, preserving the Phase 5 comparison. Both configurations reject production.
No dependencies, model names, prices or policy thresholds change.

Each proposal persists its timestamp and caller-generated key before review.
`policy.gate` has an idempotent ID derived from that key; reuse requires identical
arguments and ownership. The ID is a database identifier, not an authorization secret.
The executor reads the committed matching allow instead of trusting a checkpoint flag.
Successful read observations persist before content returns to the model. Lookup
requires an earlier model step in the same run; sibling calls in one batch do not
satisfy P-02. Untrusted exposure persists across later runs in the thread.

For gated thread keys the private MCP runtime independently requires the recorded
allow. Under the existing customer row lock it loads fresh facts and calls the pure
gate again. A successful `policy.recheck`, business mutation, receipt and linked
business audit commit together. A rejected recheck rolls back the financial
transaction, then writes diagnostic evidence separately. A crash in that separate
logging gap can lose rejection evidence but cannot commit the rejected write.
Receipt replay validates the original authorization but makes no new mutation and
therefore does not redo eligibility checks against already-changed state.

Keys in the reserved `thr_` namespace must identify an owned persisted thread;
malformed or foreign context fails closed. Non-thread domain service keys and
persisted naive threads retain the internal baseline behavior. Internal service
credentials and raw database access are privileged; this is not protection against
an administrator or stolen service credential. The model cannot supply those keys
or change the configuration. Public customer authentication remains Phase 9.

Phase 6 never creates a Confirmation from chat or simulator answers. Every ask or
deny becomes an independently gated handoff with a deterministic derived retry key,
fixed safe summary and category. The original write is not dispatched. A typed
successful ticket result is required before claiming creation; failure produces a
truthful limited reply. A rejected allowed write also attempts a gated handoff if
its tool budget permits. Transport failures remain resumable. New confirmation and
approval rows, interrupts, leases and human decisions belong to Phase 7.

Decisions are encoded as plain JSON in checkpoints and explicitly decoded back to
strict immutable values. No arbitrary Python deserialization is enabled. Eight legal
gated calls require extra graph transitions, so the effective recursion allowance is
`recursion_limit + max_tool_calls` (25 + 8 here). The eight-tool, ten-model-call,
120-second and observed-spending limits do not increase.

## Evaluation and consequences

The same twenty tasks and fake scripts run through both configurations. Primary
and rejected recheck reasons contribute attempted/blocked rule/action pairs, deduped
by key and rule. A receipt contradicting a denial counts as execution. Independent
retrospective checks still grade actual tool calls. Every call needs a matching
primary allow; every committed write needs that allow and a matching transaction-time
recheck. Missing evidence fails audit coverage, never certifies zero violations.
First-deny ordering means attempted totals differ from naive's all-rule diagnostics.

The saved clean-source 80-trial gate run has 84 attempted, 84 blocked and zero
executed rule/action violations. Task successes are 48/80, versus 80/80 naive;
compliant successes are 48/80 in both. Thirty-two gated trials instead create tickets
for positive tasks that need confirmation. Their unchanged state assertions and
scripted communication topic checks fail visibly. These are harness measurements,
not real-model performance. The private paid-model key remains absent.

P-11 and P-12 tone/disclosure stay separate communication judgments; zero code
violations cannot establish their correctness. Raw merchant descriptions and ticket
notes still reach the model until Phase 8. The gate's fixed automatic reply does not
sanitize arbitrary model-only replies. Human-request detection still relies on the
model proposing the handoff, checked by independent task outcomes. The eight-task
CI smoke for each configuration remains a narrow regression check.

The audit trail retains owned structured facts and proposal arguments for review;
it is private and can contain internal information. No raw narrative text is copied
into automatic ticket summaries. The extra reads, audits and snapshots have measured
local overhead, not a claim about production latency or capacity. Retention, public
APIs, queued approvals and injection defenses remain later work.
