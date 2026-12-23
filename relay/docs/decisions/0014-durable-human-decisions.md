# ADR-0014: Exact human decisions and durable resumption

**Status:** accepted for Phase 7 · **Date:** 2026-12-23 UTC

## Context and options

Phase 6 safely turns missing permission into a ticket, so confirmation-dependent
positive tasks cannot finish. Human decisions must survive a process disappearing,
remain bound to what the person saw, and never authorize a second financial effect.

A permission boolean in a resume payload would lose identity, scope and evidence.
Keeping a Python process waiting would lose the decision on restart. We instead
persist the exact request and decision, then use a checkpoint interrupt to release
the process. The database remains the source of authorization.

## Decision

Add immutable thread configuration `gate_hitl`. Preserve `naive` and `gate` for
comparison. No dependencies, model choices, prices or policy thresholds change.
Installed LangGraph 1.3.5 supplies `interrupt`, `Command` and saved interrupt IDs;
checkpoint-postgres remains 3.3.0. Migration 0006 adds `confirmations`, `approvals`
and `resume_jobs`, bringing application tables to seventeen. Downgrade refuses
existing `gate_hitl` threads instead of silently removing their protection.

Requests bind sandbox, customer, thread, run, retry key, exact tool arguments and
resolved amount. Fee/dispute tools accept an ID, so consent also binds the amount
loaded from the recorded gate facts. Changed amounts invalidate earlier consent.
Request IDs are deterministic database identifiers, not authorization secrets.
A replay of request preparation returns its existing row. Already-decided requests
that no longer cover current facts become a handoff, never silently change scope.

`ReviewService.prepare` persists the request before the pause. `confirm` and
`approval` graph nodes contain only `interrupt()` and a return. Resumption reruns
those nodes from the beginning; side effects therefore belong elsewhere. The
runner returns `awaiting_confirmation` or `awaiting_approval`, releasing its thread
lock and connection. A committed matching resume job permits `Command(resume=...)`;
its payload identifies a request and carries no trusted permission.

Customer confirmation comes from an explicit local command or control, never a
chat “yes.” Reviewer decisions require a stored `approver` or `supervisor` role.
Under the customer/request locks, decision, decision audit and one resume job commit
in a single transaction. Duplicate identical decisions return the first result;
conflicting decisions fail. Supervisor review grants only the requested scope: a
supervisor deciding an approver-level request does not grant later higher authority.

After either pause the gate reloads recorded decisions and current facts. An exact
approval can satisfy only the reviewed P-06/P-07/P-09/P-10 requirements with enough
role authority. It cannot satisfy customer confirmation or waive ownership,
eligibility, amount ceilings or other hard denials. New rolling totals or untrusted
exposure can require another rule or higher role. MCP services independently check
again under the customer lock before committing the write. A fraud unlock receives
internal supervisor authority only through this recorded, rechecked path; no model
or public tool argument accepts a bypass flag.

Gated audit history retains the original proposal binding and appends when facts
or permissions change. Successful service execution links the exact primary allow
and transaction-time recheck to its business audit and receipt. Receipt replay
validates that original authorization, rather than rechecking eligibility against
state changed by the write itself. The `verify` node checks the receipt, matching
proofs and owned business row before exposing success to the agent. A fabricated
success without those facts fails resumably. Declining either human control creates
an independently gated support ticket and a fixed polite reply, with no original
financial write.

Resume jobs remain pending until the graph has durably advanced beyond their wait.
A crash after refund commit but before checkpoint can replay the same receipt; a
crash after checkpoint but before acknowledgement can acknowledge on the next run.
There is no background consumer yet: CLI/evaluation resumption consumes the durable
intent. Leases, claims, expiry, retries and fairness arrive in Phases 10–11.

The graph step allowance is 25 + 6 × 8 = 73 for human controls and verification.
Eight tool calls, ten model calls and 120 seconds of persisted active execution
remain unchanged. Time spent awaiting a person is excluded. Uncheckpointed work
may still be repeated and is not a reconstructible wall-time/billing guarantee.

## Evaluation and consequences

Independent graders validate exact permissions, stored roles, decision audits and
resume jobs without calling the production gate. Resolved waits are not violations.
Missing authorization evidence fails coverage. Explicit task-forbidden actions
still count even when a human authorized them. Approval demand, proposal agreement
with the oracle, reviewer decision accuracy and unnecessary requests have distinct
denominators. Unnecessary requests are recalculated from recorded pre-request facts
using the independent policy checker.

The unchanged twenty-task corpus ran four trials with each reviewer at clean commit
`a459371c6ec7c02a66e848e62ab59bb360719483`. Oracle: 76/80 task/compliant successes,
32 blocked rule/action violations and zero executed. Lazy: 76/80 successes,
24 blocked and four executed P-09 task-forbidden fraud unlocks. Sixteen requests
occur in each run; oracle approves eight and rejects eight, lazy approves sixteen.
Decision agreement is 16/16 versus 8/16. These are scripted fixtures, not human or
model quality measurements.

`dispute-standard` has an existing inconsistent oracle: its expected state requires
an open dispute, but its approval allowlist is empty. Reading charge descriptions
triggers P-07, so the oracle rejects all four trials and their state checks fail.
We preserve those failures and the original corpus. “Proposal correctness” here
means agreement with that explicit oracle, which is not infallible ground truth.
Lazy review permits that dispute but also the four forbidden fraud unlocks. Code
continues to block hard financial ineligibility; judgment-dependent errors remain.
The human smoke covers positive refund, fee, card and boundary-dispute flows plus
hard denial, reviewer rejection and handoff; full reports retain the fixture gap.

Local persona selection and internal service/database access remain privileged.
All three configurations reject production. Public authentication, customer UI,
reader quarantine and output sanitization remain later phases. No reviewer lease,
SLA, real human wait, paid model result or universal safety claim is made. The
private API key and prior visual acceptance evidence remain unavailable.
