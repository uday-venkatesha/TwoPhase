# ADR-0004: Add optional local Langfuse when tracing starts

**Status:** accepted · **Date:** 2026-12-17

## Context

Phase 0 lists an optional self-hosted Langfuse profile. Nothing in Phase 0 produces
model traces. The current [official Compose setup](https://langfuse.com/self-hosting/deployment/docker-compose)
has seven services and recommends 16 GiB of memory. This adds substantial local
setup before the agent exists.

## Options considered

1. Add and test the full optional stack now: earlier availability, additional setup.
2. Defer that optional profile until Phase 4 introduces model calls and tracing:
   keeps foundation checks small while preserving the intended architecture.

## Decision

Use option 2, recommended in the Phase 0 plan and accepted with the owner's OK.
Phase 0 starts only Postgres and Redis. Phase 4 will recheck Langfuse releases,
pin the complete supported stack and test trace ingestion then.

## Consequences

Phase 0 needs no model provider or Langfuse credentials. `PROFILE=observability`
is not a supported Phase 0 switch. Logging is available now; tracing is not.
The phase plan and current-command documentation record this deferral explicitly.
