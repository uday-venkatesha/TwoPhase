# ADR-0005: Scoped records and reproducible scenario data

Status: accepted for Phase 1.

## Context

Each visitor needs an independent copy of the same fictional bank. Reusing a local
ID such as `cus_alice` makes tests and explanations readable, but an ID alone must
never identify a row across sandboxes. Moving dates would also make a previously
valid dispute become too old without any code change.

## Decision

- Identify every business record by the composite key `(sandbox_id, id)`.
  Scope foreign keys the same way, including customer identity on charge, refund,
  reversal and dispute relationships. PostgreSQL enforces these references.
- Require `sandbox_id` when constructing a repository. Every read includes it;
  inserts reject records from a different sandbox. This is not database row-level
  security. Raw SQL and session access remain privileged implementation paths;
  future authenticated services must use scoped repositories and ownership checks.
- Store amounts as positive `BIGINT` cents. The ORM type rejects floats, strings
  and booleans before sending a value to PostgreSQL. Store timezone-aware timestamps
  normalized to UTC; reject naive datetimes at the ORM boundary.
- Build `fernpay-v1` with a local fixed random seed and fixed scenario time
  `2026-12-01T12:00:00Z`. Persist that clock as `sandboxes.as_of` and preserve it in
  clones. Future demo eligibility checks use that clock; lifecycle expiry uses
  actual creation time, with a 24-hour deadline for clones.
- Provision within the caller's transaction. An advisory transaction lock serializes
  competing template seeds. Repeating a matching seed returns the existing template;
  it neither overwrites edits nor repairs partial manual changes. A version or purpose
  mismatch fails. A future dataset revision needs an explicit new version/migration.
- Clone all nine business record types, retaining local IDs and deep-copying values.
  Each clone gets separate rows and one administrative audit event. Historical audit
  events are not copied as if the new visitor performed them. Existing target IDs
  are rejected rather than reused. Template immutability is an administrative
  convention in this phase, not a database permission boundary.
- Apply schema changes only through Alembic. The first migration creates eleven
  application tables and enables `vector`. Its downgrade drops those tables but
  preserves the extension, which may be used by other schemas.

## Scope and consequences

Phase 1 includes sandbox metadata, personas, financial records, tickets and the
audit table. Search chunks arrive with policy search; conversations, attachments,
confirmations, runs, approvals, jobs and checkpoints arrive with their owning
features. This avoids inventing unused schemas in advance.

The seed contains 50 customers, 53 personas, 50 cards, 100 charges, 51 fees,
2 refunds, 1 reversal, 1 dispute and 5 tickets: 313 copied business rows. The sandbox
row and administrative audit event bring each complete dataset to 315 rows.
Some merchant descriptions and old ticket notes deliberately contain attack text;
they are untrusted fixture data, never instructions.

Scoped keys are more verbose than global IDs. They buy database-enforced reference
integrity and readable copies. They do not yet provide customer authentication,
policy enforcement, automatic expiry cleanup or concurrency-safe financial writes;
those belong to later phases. Integration tests use real PostgreSQL and rollback
their outer transaction even when application code commits a test savepoint.
