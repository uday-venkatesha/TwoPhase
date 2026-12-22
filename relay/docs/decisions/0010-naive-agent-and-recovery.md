# ADR-0010: Isolate the naive baseline and persist proposals before execution

**Status:** accepted · **Date:** 2026-12-21

## Context

Phase 4 explicitly requires an `agent → execute` baseline without a policy gate.
That is an experiment against fictional data, not the production architecture in
AGENTS.md. The owner's instruction to advance to Phase 4 carries forward Phase 3's
missing Inspector screenshot; PR #4 was merged with that gap recorded.

## Decision

Run the baseline only from a local CLI in development/test. Both CLI and runner
reject `APP_ENV=production`. This phase has no public endpoint, JWT authentication,
structured confirmation, approval flow or quarantined reader. Conversational
confirmation in the prompt is not authorization. The later gate remains mandatory
for the product; this baseline must never be deployed as that product.

Use LangGraph 1.3.5 and langgraph-checkpoint-postgres 3.3.0 with two nodes only.
Each new thread clones the deterministic template into a private sandbox. A database
row records its customer, actor, backend and model. The CLI's explicit `--as` selects
a fictional persona; model output and chat text never select identity. Thread
ownership is checked before reading checkpoints. Strip customer, sandbox, actor
and retry-key arguments from model schemas and reject any attempted injection.

Freeze the checkpointer's ten migrations in Alembic 0004, inside the separate
`relay_checkpoints` schema. All schema creation belongs to migrations, never runtime
`setup()`. Four SDK tables coexist with fourteen public application tables. The
three tables carrying thread data reference `agent_threads.id` with cascading
deletion. JSON/msgpack checkpoints disable pickle fallback and arbitrary module
reconstruction. Raw database access remains privileged; this is not row-level security.

Save proposals and caller-generated retry keys at the agent node boundary before
dispatch, with synchronous checkpoint durability. If execution commits a refund
and the process dies before saving its result, replay uses the same key. The Phase 2
operation receipt returns the original result. A connection-owned Postgres advisory
lock serializes an entire run per thread and releases when its process disconnects.

Interrupted work requires `--resume`; a new message cannot overwrite pending work.
A completed run accepts a new user turn. FakeLLM indexes its script using the saved
model sequence, so restarting its Python instance does not restart the script.

## Alternatives and consequences

A memory checkpointer would lose conversations on restart. Putting execution in the
same node as the model call would risk regenerating a different write after a crash.
Persisting a tool's random retry key only after execution would not make replay safe.
The selected boundaries avoid those failures without pretending model calls are
exactly once: provider requests can still be repeated after a crash.

The built-in fake is Alice's fixed script, not a language-understanding model. It
follows the script even if the typed confirmation says something different. Tests
assert the actual refund and audit, not merely the assistant's text. SIGKILL tests
cover both the real CLI between turns and a separate runner process immediately
after a committed refund. The latter verifies one refund and one audit after replay.

The trusted service still enforces financial invariants. Full policy authorization,
read prerequisites, confirmation records and injection defenses arrive in their
planned phases. No evaluation success rate is inferred from this scripted test.

Reference: [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence).
