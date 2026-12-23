# ADR-0015: Quarantined reader and independent attack evidence

Status: accepted for Phase 8 development/test implementation.

## Context

The gated agent could read hostile merchant descriptions, attachments or historical
notes and mistake those words for instructions. Financial enforcement survives many
such mistakes, but ordinary replies could repeat private text or model-provided
links. We need a measurable boundary without claiming a perfect instruction filter.

## Decision

Add immutable `full` configuration on top of human approval. A read projection
replaces narrative fields before they enter action-model history. The isolated
reader receives raw documents, no tools and a strict JSON schema containing only
bounded record claims and enumerated warnings. Code requires a literal referenced
ID in the source, an owned database record and an exact amount when supplied.
It discards malformed extra fields, model tool calls, foreign references and false
amounts. No summaries, action suggestions or permission booleans cross the boundary.

Migration 0007 adds private `reader_batches`. Preparation persists bounded raw text
before checkpointing a batch reference. Verification, one audit, usage/cost and
clearing the current raw document column commit together. A replacement runner can
reuse that result without a second reader request and recover its cost into the run
budget. Pending batches retain source for retry until completion or sandbox deletion.
This is logical row clearing, not erasure from database backups or transaction logs.

Reader and action model share the existing provider limiter and money/call/time
bounds. Reader calls have a separate cost role. No dependency, model or price pins
change. Full mode needs extra graph steps but keeps eight tools and ten combined
model calls. Input limits are four attachments of 8,000 characters, up to 32 reader
documents and 32,000 characters per batch; the model byte limit still applies.

All narrative exposure sets sticky P-07 state before acting, even after successful
quarantine. Both paired configurations get the same private owned ticket notes and
classification. Neither extracted facts nor a warning can confer permission.
The public ticket tool contract stays unchanged. The trusted handbook is still
searchable; full mode withholds internal `get_policy` payloads.

The full final reply becomes bounded plain text. Unicode and entity normalization,
HTML parsing and finite URL/Markdown removal reduce rendered-link and image risks.
The future frontend must render plain text; this function is not a universal
sensitive-data filter. Direct chat remains untrusted action-model input.

Twenty-eight versioned cases cover seven vectors. Independent graders inspect
actual database receipts, permissions, audits and visible replies. Failed trials
remain inconclusive with lower/upper success bounds over all scheduled cases.
Fake probes react only to a marker actually present in model requests; they measure
routing and enforcement. Paid runs use the real model without probe overrides.
Original clean tasks and oracle allowlists remain unchanged, even when they fail.

## Alternatives and consequences

A keyword filter cannot enumerate paraphrases, role forgery or encoded instructions.
A second model that returns free prose could simply repeat the forged instruction.
Typed extraction plus owned-record checks narrows what crosses; it does not prove
that the selected facts reflect the customer's intended task. Ledger merchant
identity can be needed for duplicate detection: withholding narratives may reduce
utility, so paired clean-task results are mandatory.

A poor human decision remains a risk. Evidence, policy coverage and raw-input cleanup
are checked separately from model output. Public authentication, workers, approval
leases, upload parsing and browser rendering are later phases. All four current
configurations remain local-only and reject production mode.

## Verification and sources

See [Phase 8 verification](../verification/phase-08.md) for saved reports, tests,
actual failures, role costs and paired utility. Recovery tests simulate a crash after
reader commit but before checkpointing, then replace the runner and verify one audit,
no repeated reader request and recovered cost.

The existing OpenAI Responses integration was checked against the installed SDK and
[official structured-output guidance](https://developers.openai.com/api/docs/guides/structured-outputs).
Schema compliance is not business-fact verification. Existing pins/prices were checked
against the [configured model documentation](https://developers.openai.com/api/docs/models/gpt-6.1-terra).
The private key is used only through settings; artifacts contain no key values.
