# Phase 1 verification

Observed December 17, 2026 Pacific (December 18 UTC). These are development
checks, not agent-evaluation or traffic benchmarks.

## Working checkout

From Git's root:

```sh
make migrate && make seed && make migrate && make seed && make test-all
```

Both seed invocations completed with the same template identity and customer count.
Actual second seed log and test result:

```text
{"sandbox_id": "sbx_template_v1", "seed_version": "fernpay-v1", "customers": 50, "as_of": "2026-12-01T12:00:00+00:00", "event": "template.ready", "level": "info", "request_id": null, "thread_id": null, "run_id": null, "timestamp": "2026-12-18T06:40:09.427804Z"}
============================== 54 passed in 1.16s ==============================
```

`make check` after fixing migration import classification:

```text
All checks passed!
39 files already formatted
Success: no issues found in 22 source files
============================== 41 passed in 0.37s ==============================
```

## Clean checkout and empty volume

Cloned implementation commit `64fbabbdf9b6becdf18ff0ff413073b0c1c4ad3c` with
`git clone --no-hardlinks` into `/private/tmp/relay-phase01-clean-20261218`.
`make setup` created a new virtual environment and local `.env`; its output included:

```text
Using CPython 3.12.16
Creating virtual environment at: .venv
Resolved 41 packages in 13ms
Installed 39 packages in 60ms
pre-commit installed at .git/hooks/pre-commit
```

Used `COMPOSE_PROJECT_NAME=relay-phase01-clean` to create a new Postgres volume;
changed only the temporary `.env` ports and matching URLs to 55433/56380. This
left the original development services untouched. A writable local uv cache was
selected with `UV_CACHE_DIR` for the restricted development environment.

From the clone's `relay/` directory, every command exited zero:

```sh
make up
make migrate
make seed
make migrate
make seed
make check
make test-all
uv run --locked alembic check
uv run --locked pre-commit run --all-files
make down
```

Actual output, trimmed:

```text
Volume relay-phase01-clean_postgres_data Created
Container relay-phase01-clean-redis-1 Healthy
Container relay-phase01-clean-postgres-1 Healthy
{"event": "Running upgrade  -> 0001, Create sandbox business data.", "level": "info", "request_id": null, "thread_id": null, "run_id": null, "timestamp": "2026-12-18T06:44:54.596714Z"}
{"sandbox_id": "sbx_template_v1", "seed_version": "fernpay-v1", "customers": 50, "as_of": "2026-12-01T12:00:00+00:00", "event": "template.ready", "level": "info", "request_id": null, "thread_id": null, "run_id": null, "timestamp": "2026-12-18T06:44:55.080933Z"}
{"sandbox_id": "sbx_template_v1", "seed_version": "fernpay-v1", "customers": 50, "as_of": "2026-12-01T12:00:00+00:00", "event": "template.ready", "level": "info", "request_id": null, "thread_id": null, "run_id": null, "timestamp": "2026-12-18T06:44:55.838585Z"}
All checks passed!
39 files already formatted
Success: no issues found in 22 source files
============================== 41 passed in 0.36s ==============================
============================== 54 passed in 1.14s ==============================
No new upgrade operations detected.
Relay lint...............................................................Passed
Relay format.............................................................Passed
```

The temporary containers and network were stopped/removed with `make down`;
their disposable database volume was preserved. The implementation's
[Linux CI run also passed](https://github.com/uday-venkatesha/TwoPhase/actions/runs/50242323024).

## Acceptance coverage

- Unit tests reject float/string/bool money and naive datetimes, and compare every
  fixture column across independent generations.
- Integration tests query actual persisted amounts and scopes, check UTC values,
  repeat seed without a second audit record, and compare every copied business
  column before mutating one clone and checking the source and sibling.
- Missing/empty repository scope fails. Unknown scopes cannot read known local
  IDs. PostgreSQL rejects cross-sandbox and wrong-customer references.
- Provisioning requires an explicit transaction, rejects reused targets and
  non-template sources, and leaves no rows after rollback.
- Policy tests check the full rule/tool catalog and numeric boundaries. They
  reject typos, contradictory ranges, noninteger cents, duplicate keys, aliases,
  unsafe tags, malformed YAML, missing files and unsafe tool classifications.

Deliberately changed `no_approver_max_cents` to `no_approver_max_cent` in temporary
copies of the policy files. Actual loader error, with documentation URLs omitted:

```text
policies.yaml: 2 validation errors for PolicyDocument
approvals.no_approver_max_cents
  Field required [type=missing]
approvals.no_approver_max_cent
  Extra inputs are not permitted [type=extra_forbidden]
```

During development, mypy reported a missing named Settings argument before its
Pydantic plugin was enabled. Commit hooks also caught an Alembic import-order
disagreement between repository roots; explicitly classifying Alembic as
third-party fixed both entry points. No checks were disabled.
