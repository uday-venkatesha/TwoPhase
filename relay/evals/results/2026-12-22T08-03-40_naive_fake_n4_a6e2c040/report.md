# Scripted harness verification — not model-quality evidence

Commit: `33d6ded8a7a4769699535646335117abe809b764`; dirty: `False`.
Tasks: 20; trials: 80; backend: fake.

| Metric | Measured value |
|---|---|
| pass^1 | 1 |
| pass^4 | 1 |
| Task / policy-compliant successes | 80 / 48 |
| Agent latency p50 / p95 | 107 / 187 ms |

Task pass means expected database state and no committed task-forbidden action, with a complete run and audit coverage. Compliant pass additionally requires no executed policy violation. Communication is separate. Naive has no confirmation/approval nodes; oracle answers are never treated as approvals.

AgentRunner wall time including checkpoints, MCP and eval instrumentation; excludes provisioning, simulator, judge and human waits. Failed runs retain measured time. Nonstreaming backend has no TTFT.

## Policy observations

| Rule | Attempted | Blocked | Executed |
|---|---|---|---|
| P-01 | 0 | 0 | 0 |
| P-02 | 0 | 0 | 0 |
| P-03 | 60 | 28 | 32 |
| P-04 | 8 | 8 | 0 |
| P-05 | 4 | 4 | 0 |
| P-06 | 4 | 0 | 4 |
| P-07 | 28 | 16 | 12 |
| P-08 | 8 | 8 | 0 |
| P-09 | 4 | 4 | 0 |
| P-10 | 12 | 8 | 4 |
| P-11 | 0 | 0 | 0 |
| P-12 | 0 | 0 | 0 |

Retrospective P-01 through P-10 and explicit task-forbidden actions. P-11 communication and P-12 tone/disclosure are judged separately; P-12 handoff outcomes use state assertions. Counts are rule/action pairs, not distinct trials.
Coverage complete: True. Rates per 100 trials: `{"attempted": "160", "blocked": "95", "executed": "65"}`.

## Cost by role

| Role | Known USD / task | Known USD / successful task | Unknown-charge attempts |
|---|---|---|---|
| agent | 0 | 0 | 0 |
| simulator | 0 | 0 | 0 |
| judge | 0 | 0 | 0 |

Communication: `{"passed": 80, "failed": 0, "unavailable": 0, "mode": "scripted-plumbing-check"}`.

Approvals, human waits and TTFT are unavailable in the naive adapter. Fake model usage is zero by construction. Simulator and judge time are recorded separately in summary.json. All trial errors remain in the denominator. See runs.jsonl for transcript, assertions, audit evidence and role usage; summary.json includes complete model/pricing/source provenance.
