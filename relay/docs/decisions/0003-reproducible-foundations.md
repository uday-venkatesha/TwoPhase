# ADR-0003: Reproducible foundations in the existing project directory

**Status:** accepted · **Date:** 2026-12-17

## Context

Git's root is `TwoPhase/`, while the existing project and its instructions are in
`relay/`. Phase 0 needs the same installation and checks on a developer's Mac and
in Linux CI. The observed system Python is a release candidate, 3.12.0rc1.

## Options considered

1. Move all existing files to Git's root: simpler paths, but unnecessary movement.
2. Keep `relay/` and put repository-wide hooks and workflows at Git's root:
   preserves existing paths and requires one forwarding Makefile.
3. Use unconstrained dependencies and system Python: fewer pins to maintain but
   different installations can silently behave differently.

## Decision

Keep the project in `relay/`. The root Makefile forwards four supported commands.
Hooks and GitHub Actions live at Git's root and explicitly target `relay/`.
Ruff identifies `relay` as first-party explicitly so both working directories agree.

Use uv 0.14.0, managed Python 3.12.16, exact direct dependency pins and a committed
`uv.lock`. Installation uses `uv sync --locked`, which rejects stale lockfiles.
Pin Hatchling separately in the build requirements. Container images use
multi-platform digests; CI actions use full commit hashes. `pyproject.toml`,
`uv.lock`, `docker-compose.yml` and `ci.yml` are the executable version records.

Keep services bound to loopback. Default host ports are 55432 and 56379 because
port 5432 was occupied during setup. `POSTGRES_PORT` and `REDIS_PORT` allow changes;
the connection URLs must be adjusted to match. Postgres persists in a named volume;
Redis has persistence disabled because its planned role is transient data.

## Consequences

A clean clone installs the same Python dependencies, and ordinary `make down`
preserves Postgres data. Upgrades become deliberate changes with checks.
The installed image supplies pgvector, but enabling the extension and creating
application tables belong to Phase 1 migrations. These local defaults are not a
production deployment configuration.
