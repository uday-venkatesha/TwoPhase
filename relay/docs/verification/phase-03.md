# Phase 3 verification

Observed December 20, 2026 Pacific. Test timings are runner output, not agent or
load-test benchmarks. Implementation is verified; the required Inspector screenshot
is still blocked, so Phase 3 is not marked complete.

## Working checkout

Implementation commit: `6a2cd9d`. `make check`, the complete suite, hooks and schema
comparison exited zero. Actual output, trimmed:

```text
All checks passed!
74 files already formatted
Success: no issues found in 47 source files
============================== 99 passed in 1.57s ==============================
158 passed in 8.57s
Relay lint...............................................................Passed
Relay format.............................................................Passed
No new upgrade operations detected.
```

There are 99 unit, 51 integration and 8 concurrency/HTTP tests. The new real-socket
test starts three Uvicorn applications with independent database engines and calls
every tool using the official MCP client. It checks:

- Six customer, seven payment and two policy tools; descriptions and both schemas.
- Protocol `2026-07-28`, no initialize request, no `Mcp-Session-Id` header.
- Missing/wrong tokens rejected on GET and POST; unit tests also cover duplicate
  and malformed credentials across GET, POST, OPTIONS and DELETE.
- Valid tool results checked by the client's default output-schema validation.
- Identical refund response on repeated calls and through a new client connection;
  one persisted refund and one refund audit, with no receipt for invalid money.
- Rejection of float, boolean and numeric-string amounts, foreign targets,
  mismatched actors, missing sandboxes, extra fields and invalid policy IDs.
- Host rejection `421`, foreign Origin `403`, oversized body `413`.
- Real model search for `late fee` ranks `late-fees.md` first.

Additional Postgres tests deliberately disagree on lexical/vector ranks and verify
the fused scores; reject foreign corpus entries and stale revisions; and prove
that failed indexing leaves both passages and audit count unchanged.

## Clean checkout and migration round trip

Cloned `6a2cd9d` with `git clone --no-hardlinks` to
`/private/tmp/relay-phase03-clean-20261220`. The clone had a fresh `.venv`, project-local
uv cache and embedding cache. Used Compose project `relay-phase03-clean`, a new
volume, PostgreSQL port 55435 and Redis port 56382. The original services remained
running. All commands below succeeded, with the corrected final Alembic command
run from the clone's `relay/`:

```sh
make setup
make up
make migrate
make seed
make search-setup
make check
make test-all
uv run --locked pre-commit run --all-files
uv run --locked alembic check
uv run --locked alembic downgrade 0002
make migrate
make index-policies
uv run --locked alembic check
make down
```

Actual output, trimmed:

```text
Using CPython 3.12.16
Creating virtual environment at: .venv
Resolved 86 packages in 3ms
Installed 81 packages in 112ms
pre-commit installed at .git/hooks/pre-commit
Volume relay-phase03-clean_postgres_data Created
Container relay-phase03-clean-redis-1 Healthy
Container relay-phase03-clean-postgres-1 Healthy
Fetching 6 files: 100%|██████████| 6/6 [00:05<00:00,  1.17it/s]
{"chunks": 5, "revision": "d13954661f83248295ba75c1ed411eef3b7b936e", "event": "handbook.indexed", "level": "info", "request_id": null, "thread_id": null, "run_id": null, "timestamp": "2026-12-20T21:53:02.362476Z"}
All checks passed!
74 files already formatted
Success: no issues found in 47 source files
============================== 99 passed in 1.66s ==============================
============================= 158 passed in 7.88s ==============================
Relay lint...............................................................Passed
Relay format.............................................................Passed
No new upgrade operations detected.
{"event": "Running downgrade 0003 -> 0002, index reviewed handbook for hybrid search.", "level": "info", "request_id": null, "thread_id": null, "run_id": null, "timestamp": "2026-12-20T21:54:07.587060Z"}
{"event": "Running upgrade 0002 -> 0003, index reviewed handbook for hybrid search.", "level": "info", "request_id": null, "thread_id": null, "run_id": null, "timestamp": "2026-12-20T21:54:08.009026Z"}
No new upgrade operations detected.
```

The initial verification shell used both `--directory relay` and `--project relay`,
producing `error: Project directory relay does not exist` after tests and hooks had
passed. Running `uv run --locked alembic check` from `relay/` corrected that command.
Only the disposable verification database was downgraded; its containers were stopped.

## Inspector interoperability and visual blocker

Node 24.22.1 was installed in the ignored local cache without replacing system Node.
Its archive SHA-256 matched the official release manifest:
`89c682593d76cd44233fa53b1563264e7de9cbb189cad169135c5b4fadfbc0a7`.
Bundled npm is 11.19.1. `npm ci` installed 122 packages and reported zero audit
findings at the time of installation. The documented `npm ci --ignore-scripts` also
succeeded: 122 packages installed, 123 audited, zero findings. The published
Inspector clients are already built.

Inspector 2.20.0's web server started on loopback. Its CLI successfully ran
`tools/list --strict` against all three servers and `tools/call` for real handbook
search. A credential-free result summary is saved in
[`phase-03-inspector-cli.json`](phase-03-inspector-cli.json):

```text
customers: 6 tools
payments: 7 tools
policies: 2 tools
search query: late fee
is_error: false
sources: late-fees.md, disputes.md, refunds.md, account-and-support.md, cards.md
```

The Browser plugin returned `No browser is available`; its discovery list was empty.
After reading its troubleshooting instructions, a separate local Chrome/Playwright
capture was attempted but automatic approval review rejected the action. The stated
reason was bypassing the unavailable Browser through a different browser path and
using an Inspector API credential from its local log. The fallback did not execute.
The temporary Inspector web process was stopped. No screenshot was produced or
represented as passing. This acceptance criterion remains open in the draft PR.

## Pins and CI

New direct Python pins: MCP 2.4.0, Uvicorn 0.58.0, Starlette 1.11.2, httpx2 2.18.1,
FastEmbed 0.10.0, pgvector 0.5.1 and huggingface-hub 2.8.0. The existing Python,
uv, database, Redis and development-tool pins remain unchanged. The embedding
revision and required files are in `config/embeddings.yaml`; serving reads only
the installed local snapshot.

[Implementation CI passed](https://github.com/uday-venkatesha/TwoPhase/actions/runs/50684746126)
for `6a2cd9d`, including Linux setup, migration/seed, explicit search preparation,
the complete tests and hooks. PR checks validate the final documentation head too.
