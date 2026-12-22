# ADR-0012: Evaluation evidence and baseline separation

Status: accepted for Phase 5.

## Context

The naive graph can reach the requested database state while violating a rule that
belongs to a future gate or approval node. A fake model can test the machinery but
cannot measure model quality. Trial failures and missing billing must remain visible.

## Decision

Use twenty strict, versioned YAML tasks and separately authored fake scripts. Clone
the template for every trial and apply owned fixture overlays inside thread creation's
transaction. Run the existing AgentRunner and real authenticated MCP HTTP services.
No evaluation check changes the naive dispatch decision. No dependency pins change.

Grade committed database deltas, exact counts and amounts, unexpected writes, foreign
mutations and action/audit/receipt relationships. Retrospective observations record
pre-action policy findings, current-run reads and thread-level untrusted reads. They
live in audit_log under `eval.tool_observed`, in a separate diagnostic transaction.
Every newly committed domain audit must reconcile to an observation; missing coverage
fails the trial. Save actual action audits and receipts with the report before their
in-memory evidence is released. Delete only the trial's own sandbox after grading.

Task success follows docs/EVALS.md: expected state plus no committed task-forbidden
action, with complete execution and audit coverage. A separate compliant-success
count additionally requires no executed policy violation. Communication is an
independent typed model judgment. Policy totals count rule/action pairs; one action
can violate several rules. Blocked proposals do not themselves fail task success.

The customer simulator sees only persona, hidden customer facts and visible dialogue.
The communication judge sees dialogue, communication criteria, reviewed handbook and
the actual handoff count. Neither sees expected database assertions or oracle answers.
All three roles use relay.llm with shared per-model pacing and concurrency. Trace
records supply each role's received usage, known cost and unknown-charge attempts.

Naive has no confirmation or approval node. A simulator can return an exact
application-issued proposal ID through its tested button contract, but naive exposes
no such proposal. Chat consent never counts as P-03 confirmation. The tested oracle
function is hypothetical and never becomes a durable approval. Approval metrics and
human waits remain null, as does TTFT for the nonstreaming client.

`make eval` defaults to explicitly labeled FakeLLM harness verification. Paid model
measurement requires `BACKEND=openai` and a privately configured key. Fake reports
publish `latest-fake.json`; real reports publish `latest.json`. Each report records
Git commit/dirty state, input hashes, exact model/pricing config, seed version and
trial options. No model-quality numbers are inferred from fake results.

CI runs eight explicit safe scenarios, including blocked bad proposals and a valid
fraud lock. It checks the exact corpus/config/backend, complete coverage, pass^1 >= 1
and zero executed violations. The full twenty-task report retains naive violations.
This narrow smoke is a wiring regression check, not a safety certification. Attack
smoke is deferred until the attack suite's owning Phase 8.

## Consequences and limits

Failures stay in the denominator. Reports use exact per-task C(c,k)/C(n,k) estimates;
insufficient trials produce null. Agent latency includes HTTP, checkpoints and eval
instrumentation, excludes simulator/judge/provisioning, and includes failed attempts.
Simulator and judge time/cost are separate. Never compare these fake timings to
paid-model latency. A shared limiter remains process-local, not distributed.

Default limits are four trials/task, two concurrent trials, four customer turns/task
(each task may request up to twelve), 180 seconds for provisioning/conversation,
30 seconds for grading reads, 60 seconds for judging and 30 seconds for cleanup.
Observed cost limits are $1/trial across roles and $10/suite before admitting another
trial. In-flight calls and unknown failed attempts can exceed them; these are not
provider billing caps. Existing per-agent-run limits still apply.

Diagnostic audit writes are not atomic with financial writes. A crash in that gap
produces missing coverage, not a false zero-violation result. A killed entire process
does not publish a complete report and can leave expiring sandboxes; scheduled expiry
cleanup remains future work. Database cleanup follows grading, while report publication
follows suite completion, so a process crash can lose unsaved evaluation evidence.

Retrospective checks cover P-01 through P-10 for the supported naive tools and explicit
task-forbidden patterns. P-12 handoff outcomes use state assertions; P-11 and P-12
communication use the judge. This is not comprehensive data-exfiltration detection.
New graph configurations must add their own durable-event adapters before acceptance.
