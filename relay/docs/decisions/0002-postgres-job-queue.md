# ADR-0002: Postgres as the job queue

**Status:** accepted · **Date:** 2026-12-17

## Context

Agent runs take several seconds and must survive restarts. Two moments must never
be half-done: "message saved but no job to process it", and "approval recorded but no
job to resume the run". With a separate broker (Redis, SQS), the database write and
the enqueue are two systems, so a crash between them loses work unless we add an
outbox relay.

## Decision

Use a `jobs` table in Postgres. Enqueue in the same transaction as the business
write. Workers claim with `SELECT … FOR UPDATE SKIP LOCKED`, wake on
`LISTEN/NOTIFY` with a fallback poll, hold a lease, and retry with backoff. Jobs carry
a `lock_key` (the thread ID) so a conversation's messages run in order. Redis is still
used for rate limits and live event fan-out, which don't need to be transactional.

## Consequences

- No lost or duplicated work at the two critical moments, by construction.
- One fewer service to host on free tiers.
- The same `SKIP LOCKED` pattern powers the approval queue, so it's learned once.
- Fine for this scale (tens to hundreds of jobs per second). Beyond that, move to a
  dedicated broker with a transactional outbox. Revisit if queue latency p95
  exceeds 1 s under load.
- The worker needs a direct (unpooled) connection for `LISTEN`.
