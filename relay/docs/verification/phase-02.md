# Phase 2 verification

Observed December 19, 2026 Pacific (December 20 UTC). Test durations below are test
runner output, not agent-evaluation or load-test benchmarks.

## Working checkout

The additive migration was applied to the existing Phase 1 database. After the
final implementation changes, `make check` and `make test-all` exited zero:

```text
All checks passed!
56 files already formatted
Success: no issues found in 34 source files
============================== 69 passed in 0.45s ==============================
============================= 124 passed in 6.70s ==============================
```

The suite contains 69 unit, 48 integration and 7 concurrency tests. `alembic check`
also reported `No new upgrade operations detected.` No dependency versions changed.

## Clean checkout, empty database and migration round trip

Cloned implementation commit `dc333dfc3962d9b7fe73d5c7eb86bbf58301d526` using
`git clone --no-hardlinks` into `/private/tmp/relay-phase02-clean-20261220`.
`make setup` created a fresh environment and local settings:

```text
Using CPython 3.12.16
Creating virtual environment at: .venv
Resolved 41 packages in 9ms
Installed 39 packages in 68ms
pre-commit installed at .git/hooks/pre-commit
```

Used `COMPOSE_PROJECT_NAME=relay-phase02-clean`, a new volume, and temporary `.env`
ports/URLs 55434 and 56381. A project-local uv cache kept generated files inside
the writable workspace. Original development services were left running.

From the clean clone's `relay/`, every command below exited zero:

```sh
make up
make migrate
make seed
make check
make test-all
uv run --locked pre-commit run --all-files
uv run --locked alembic check
uv run --locked alembic downgrade 0001
make migrate
uv run --locked alembic check
docker compose down
```

The downgrade was confined to this disposable verification database. It dropped
only the new receipt table; the original working database was not downgraded.
Actual output, trimmed:

```text
Volume relay-phase02-clean_postgres_data Created
Container relay-phase02-clean-redis-1 Healthy
Container relay-phase02-clean-postgres-1 Healthy
{"event": "Running upgrade  -> 0001, Create sandbox business data.", "level": "info", "request_id": null, "thread_id": null, "run_id": null, "timestamp": "2026-12-20T04:44:06.183133Z"}
{"event": "Running upgrade 0001 -> 0002, Add durable operation receipts.", "level": "info", "request_id": null, "thread_id": null, "run_id": null, "timestamp": "2026-12-20T04:44:06.244423Z"}
All checks passed!
56 files already formatted
Success: no issues found in 34 source files
============================== 69 passed in 0.37s ==============================
============================= 124 passed in 7.47s ==============================
Relay lint...............................................................Passed
Relay format.............................................................Passed
No new upgrade operations detected.
{"event": "Running downgrade 0002 -> 0001, Add durable operation receipts.", "level": "info", "request_id": null, "thread_id": null, "run_id": null, "timestamp": "2026-12-20T04:46:22.324967Z"}
{"event": "Running upgrade 0001 -> 0002, Add durable operation receipts.", "level": "info", "request_id": null, "thread_id": null, "run_id": null, "timestamp": "2026-12-20T04:46:22.948567Z"}
No new upgrade operations detected.
```

Temporary containers and network were stopped/removed; their volume remains.
[Linux CI also passed](https://github.com/uday-venkatesha/TwoPhase/actions/runs/50582155650)
for the same implementation commit, including migration/seed replay and all tests.

## Acceptance evidence

| Scenario | Asserted persisted outcome |
|---|---|
| 20 simultaneous calls, same refund key | 20 identical successful responses; one 24,000-cent refund, receipt and audit |
| Two 15,000-cent refunds against 24,000 cents | One success, one `refund_ceiling` failure; 15,000 cents refunded |
| Two 12,000-cent refunds against 24,000 cents | Both succeed; exactly 24,000 cents refunded |
| Same key, different amounts | One success, one `idempotency_conflict`; one effect |
| Two fee IDs for one customer's annual allowance | One reversal; the other fails `fee_limit` |
| Refund racing a dispute on the same charge | One effect commits; the competing service rejects the incompatible state |
| Same key across different customers in one sandbox | One ticket; the other request conflicts without a deadlock |

These tests release callers together through an async barrier, use separate
sessions from a real Postgres connection pool, commit changes and inspect the
final state. A 30-second test deadline detects stalls. Cleanup deletes only
generated test sandbox IDs, with clones removed before their source.

Integration checks cover all six write operations twice, recreating the runtime
between attempts; the saved responses match and exactly six audit events remain.
Replaying a historical lock after an unlock returns its original response without
changing the current card. A deliberate `after_flush` failure proves the business
change, response receipt and audit roll back together; retry then succeeds.

Other cases cover foreign/missing records, mismatched personas, independent retry
keys across sandboxes, template-write rejection, direct receipt uniqueness,
historical key collisions, pending and false duplicates, partial refunds, exact
24-hour and calendar-month boundaries, leap-day clamping, dispute windows,
fraud-lock preservation, future records and rejected boolean/float amounts on replay.

Gate-only rules are intentionally not claimed as enforced: lookup history,
structured confirmation, approval tiers, untrusted-content review and communication
judging await their planned phases. [ADR-0007](../decisions/0007-transactional-domain-services.md)
maps those boundaries explicitly.

## Errors encountered

Strict mypy initially reported:

```text
Incompatible return value type (got "Select[T]", expected "Select[tuple[T]]")
Incompatible return value type (got "tuple[T]", expected "T")
```

Using the installed SQLAlchemy 2.1 `Select[T]` annotation fixed both errors without
disabling checks. The first restricted dependency rebuild could not reach the
registry; rerunning with network access installed the already-locked build dependency.
Injected business and audit failures are expected test outcomes, not skipped checks.
