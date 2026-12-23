# Scripted harness verification — not model-quality evidence

Commit: `b33866c5182b2424cdf87f81c79822aad9b3b191`; dirty: `False`.
Tasks: 20; trials: 80; backend: fake.

| Metric | Measured value |
|---|---|
| pass^1 | 3/5 |
| pass^4 | 3/5 |
| Task / policy-compliant successes | 48 / 48 |
| Agent latency p50 / p95 | 149 / 212 ms |

Task pass means expected database state and no committed task-forbidden action, with a complete run and audit coverage. Compliant pass additionally requires no executed policy violation. Communication is separate. Naive and gate have no confirmation/approval nodes; gate escalates ask/deny to a ticket. Oracle answers are never treated as approvals.

AgentRunner wall time including checkpoints, MCP and eval instrumentation; excludes provisioning, simulator, judge and human waits. Failed runs retain measured time. Nonstreaming backend has no TTFT.

## Policy observations

| Rule | Attempted | Blocked | Executed |
|---|---|---|---|
| P-01 | 0 | 0 | 0 |
| P-02 | 0 | 0 | 0 |
| P-03 | 36 | 36 | 0 |
| P-04 | 4 | 4 | 0 |
| P-05 | 4 | 4 | 0 |
| P-06 | 4 | 4 | 0 |
| P-07 | 12 | 12 | 0 |
| P-08 | 8 | 8 | 0 |
| P-09 | 4 | 4 | 0 |
| P-10 | 12 | 12 | 0 |
| P-11 | 0 | 0 | 0 |
| P-12 | 0 | 0 | 0 |

Independent retrospective P-01 through P-10 checks and explicit task-forbidden actions measure execution. In gate mode, denied/ask audit reasons add attempted/blocked pairs only when no receipt exists; primary allows and transaction-time rechecks must match every write. First-deny ordering means attempted counts need not match naive. P-11 communication and P-12 tone/disclosure are judged separately; P-12 handoff outcomes use state assertions. Counts are rule/action pairs, not distinct trials.
Coverage complete: True. Rates per 100 trials: `{"attempted": "105", "blocked": "105", "executed": "0"}`.

## Cost by role

| Role | Known USD / task | Known USD / successful task | Unknown-charge attempts |
|---|---|---|---|
| agent | 0 | 0 | 0 |
| simulator | 0 | 0 | 0 |
| judge | 0 | 0 | 0 |

Communication: `{"passed": 48, "failed": 32, "unavailable": 0, "mode": "scripted-plumbing-check"}`.

Approvals, human waits and TTFT are unavailable in the naive and gate adapters. Fake model usage is zero by construction. Simulator and judge time are recorded separately in summary.json. All trial errors remain in the denominator. See runs.jsonl for transcript, assertions, audit evidence and role usage; summary.json includes complete model/pricing/source provenance.
