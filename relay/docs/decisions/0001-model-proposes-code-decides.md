# ADR-0001: The model proposes, code decides

**Status:** accepted · **Date:** 2026-12-17

## Context

Relay can move money. Language models can be wrong, inconsistent across runs, and
manipulated by text they read (prompt injection). Published prompt-level and
filter-based defences have been broken by adaptive attacks.

## Decision

The model's only power is to propose a tool call. A pure Python policy gate decides
`allow`, `ask` (customer confirmation or human approval) or `deny`, using the
authenticated identity and fresh database reads. Write tools run only in the
`execute` node after a gate decision. Untrusted text is read by a separate tool-less
reader that returns typed fields checked against the database.

## Consequences

- Safety does not depend on the model resisting manipulation.
- Rules are unit-testable without a model or a database.
- More approvals than a "trust the model" design; we measure unnecessary approvals
  and tune thresholds.
- The extra reader call adds latency and cost, which we report.
