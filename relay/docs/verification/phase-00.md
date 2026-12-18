# Phase 0 verification

Recorded on 2026-12-17 America/Los_Angeles (2026-12-18 UTC).
Original implementation tested: `d783c1f`; subsequent changes add documentation and simplify
the Compose missing-password error expression without changing its validation.

## Environment

- macOS on Apple Silicon; managed CPython 3.12.16; uv 0.14.0.
- Docker Engine 29.8.2; Compose 5.5.1.
- Python versions and container digests are recorded in the committed configuration.
- No model calls, API keys or simulated performance results were needed.

## Clean clone

Cloned the phase branch with `git clone --no-hardlinks` into
`/private/tmp/relay-phase00-clean-20261217`. There was no `.venv` or `.env` in the
clone and the Compose project created a new Postgres volume. The package download
cache was shared, as in a normal installation.

Ran the required sequence from that clone's Git root:

```sh
COMPOSE_PROJECT_NAME=relay-phase00-clean make setup && COMPOSE_PROJECT_NAME=relay-phase00-clean make up && make check
```

Exit status: 0. Actual output, trimmed to remove the dependency listing:

```text
Using CPython 3.12.16
Creating virtual environment at: .venv
Resolved 32 packages in 18ms
Prepared 1 package in 321ms
Installed 31 packages in 113ms
pre-commit installed at .git/hooks/pre-commit
Container relay-phase00-clean-redis-1 Healthy
Container relay-phase00-clean-postgres-1 Healthy
uv run --locked ruff check src tests evals loadtest
All checks passed!
uv run --locked ruff format --check src tests evals loadtest
23 files already formatted
uv run --locked mypy --strict src/
Success: no issues found in 13 source files
collected 17 items
tests/unit/test_config.py .......                                        [ 41%]
tests/unit/test_logging.py ..........                                    [100%]
============================== 17 passed in 0.42s ==============================
```

## Real services

Inside the clone's `relay/` directory:

```sh
COMPOSE_PROJECT_NAME=relay-phase00-clean docker compose ps --format 'table {{.Service}}\t{{.Status}}\t{{.Ports}}'
COMPOSE_PROJECT_NAME=relay-phase00-clean sh scripts/check_services.sh
```

Actual output:

```text
SERVICE    STATUS                    PORTS
postgres   Up 46 seconds (healthy)   127.0.0.1:55432->5432/tcp
redis      Up 46 seconds (healthy)   127.0.0.1:56379->6379/tcp
Postgres 16.16: ready (pgvector 1.0.0 available, UTC)
Redis 7.4.12: PONG
```

These are read-only checks. The pgvector extension is available to a future
migration; no application tables or migrations were created in Phase 0.
`make down` also completed successfully for the temporary clone.

## Logging demonstration

An actual event with a fake card and API key, after `configure_logging(Settings())`
and binding the displayed correlation IDs:

```json
{"api_key": "[REDACTED]", "event": "received card [REDACTED]", "thread_id": "thr_demo", "request_id": "req_demo", "run_id": "run_demo", "level": "info", "timestamp": "2026-12-18T05:48:13.824144Z"}
```

The tests also cover nested values, formatted exceptions from structlog and standard
logging, known bare credentials, preserved useful fields, cycles, and ten overlapping
async tasks with separate correlation IDs.

## Hooks

Actual `pre-commit run --all-files` result from Git's root:

```text
Relay lint...............................................................Passed
Relay format.............................................................Passed
```

## Errors encountered and resolved

- `Cannot connect to the Docker daemon`: started Docker Desktop.
- `CERTIFICATE_VERIFY_FAILED`: the old system Python failed certificate validation
  during metadata inspection. Used the system HTTP client, and installed managed
  Python with uv; did not disable certificate verification.
- `Operation not permitted` for Git metadata and uv cache locks: used the required
  execution permissions. These are agent sandbox restrictions, not project failures.
- Ruff tried formatting illustrative Markdown: scoped checks to actual code directories.
- `bind: address already in use` on port 5432: chose configurable host ports
  55432 and 56379, bound only to loopback.
- Commit hooks classified an import differently at Git's root: explicitly marked
  `relay` as a first-party package in Ruff configuration.
- GitGuardian flagged the custom error text in Compose's required-password
  interpolation as a generic password. Replaced it with `${POSTGRES_PASSWORD:?}`,
  preserving rejection of missing or empty passwords without a custom error string.
  Because PR scans include every commit, the same correction was applied to the
  phase's commit history. Comparing the rewritten branch to its local backup showed
  identical final files. The linked CI run retains the original verification evidence.
  `POSTGRES_PASSWORD= docker compose config --quiet` still exits 1 with
  `required variable POSTGRES_PASSWORD is missing a value`.

## CI

GitHub Actions runs the same installation, code checks and container smoke checks
on Linux. [Run 50235009019](https://github.com/uday-venkatesha/TwoPhase/actions/runs/50235009019)
passed for implementation commit `d783c1f`, including dependency installation,
`make check`, all commit hooks, service startup and live-service checks.
PR check results are the source of truth for the final branch head; its link is
recorded in `docs/PROGRESS.md`.
