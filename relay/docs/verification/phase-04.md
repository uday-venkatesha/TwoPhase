# Phase 4 verification

Verified on 2026-12-21 Pacific / 2026-12-22 UTC. These are engineering checks,
not evaluation or load-test results. Phase 5 has not started.

## Working checkout

Implementation commits: `5c4c81f`, then `b62e7e0` on `phase/04-naive-agent`.
Python 3.12.16, uv 0.14.0, OpenAI 3.74.1, LangGraph 1.3.5,
langgraph-checkpoint-postgres 3.3.0, psycopg-pool 3.3.4 and Langfuse SDK 5.3.0.
Existing tool/dependency pins are unchanged; all transitive packages are locked.

Commands, from `relay/`:

```sh
make migrate
uv run --locked alembic check
make check
make test-all
```

Actual output, trimmed:

```text
No new upgrade operations detected.
All checks passed!
91 files already formatted
Success: no issues found in 59 source files
============================= 123 passed in 3.09s ==============================
============================= 186 passed in 35.03s =============================
```

The total is 123 unit, 51 database integration and 12 concurrency/HTTP tests.
No skipped/xfail cases. The new tests exercise the actual OpenAI SDK with mock
HTTP, not paid calls; retries, token/cache accounting, malformed responses,
cancellation, unknown usage, attempt traces and loop limits are covered.

The real Langfuse SDK exports through an in-memory OpenTelemetry collector in the
unit suite. Parent spans, deterministic trace IDs, model names, usage, cost and
error-message omission are asserted. Generated stack credentials are mode 0600
and remain unchanged on repeated setup. Configured provider/tracing secrets are
redacted from logs.

## CLI and crash recovery

`test_actual_cli_can_be_killed_and_reopened` starts the actual interactive CLI,
sends Alice's first message, waits for its checkpointed answer, and sends SIGKILL.
A new CLI process reopens the same thread with the confirmation. Actual output
from that test, trimmed; random identifiers omitted:

```text
Local naive baseline; fictional data only. /resume continues interrupted work; /quit exits.
You: Relay: I found two $240 Corner Cafe charges. Would you like me to refund the duplicate?
Your $240 duplicate-charge refund was recorded. Refunds usually arrive in 3–5 business days.
```

The one-shot summary reported `status: complete`, input/output tokens `0`, and
`cost_usd: "0"`. Those zeroes are **scripted fake usage**, not measured real-model
efficiency. Independent database reads assert one 24,000-cent refund and one audit.

A separate fault test kills a child process after the refund has committed but
before the execute-node checkpoint. Concurrent access is refused while its thread
lock is held. Reopening with new text is refused while work is pending. Resuming
through real MCP HTTP reuses the saved key and preserves exactly the same refund
and audit. Thread/sandbox cleanup also asserts checkpoint rows cascade away.

[Saved local trace](phase-04-trace.jsonl): 33 actual observations from both turns
of the clean-checkout CLI test, including seven generation attempts, five tool
calls and every graph node. Fake model name/usage is explicitly labeled. Fields
were checked against the payload-free schema before committing the file. These
are local trace records, not a Langfuse UI screenshot.

## Clean checkout and migration round trip

Cloned committed `b62e7e0` into `/private/tmp/relay-phase04-clean-20261221`.
Installed a fresh virtual environment, generated a fresh MCP credential and
downloaded the pinned embedding model into a fresh cache. The uv package cache
was reused. Independent Compose project `relayphase04clean` used ports 55436 and
56383 with a new disposable Postgres volume; the normal services were untouched.

Ran setup, services, all migrations, seed, handbook setup, `alembic downgrade 0003`,
`alembic upgrade head`, drift comparison, `make check`, `make test-all`, and the
installed `relay chat --help` entrypoint.

```text
Postgres 16.16: ready (pgvector 1.0.0 available, UTC)
Redis 7.4.12: PONG
Running upgrade 0003 -> 0004, persist agent thread ownership and checkpoints.
Running downgrade 0004 -> 0003, persist agent thread ownership and checkpoints.
Running upgrade 0003 -> 0004, persist agent thread ownership and checkpoints.
No new upgrade operations detected.
All checks passed!
91 files already formatted
Success: no issues found in 59 source files
============================= 123 passed in 3.33s ==============================
============================= 186 passed in 30.34s =============================
```

Exit code 0. The trap stopped the temporary containers and removed their test
volume afterward. Migration tests ran only against that disposable copy.

## Optional Langfuse stack and CI

`make observability-setup` created the private ignored credential file;
`docker compose ... config --quiet` validated the six-service profile. Web/worker
4.101.0, ClickHouse 26.3.62.3, Postgres 17.12, Redis 7.4.12 and MinIO all use
immutable manifest digests. Only web 53000 and object storage 59000 expose loopback
ports. Application Postgres remains version 16.16 and has separate storage.

The local Docker allocation is 4 GiB, host RAM 8 GiB and available disk about
6.4 GiB at inspection, so the full tracing stack was not started on this Mac.
The separate Linux CI job starts it, uses headless initialization and requires
real SDK export plus observations-API readback; merely returning HTTP 200 from
the web server does not pass that check.

[Implementation CI](https://github.com/uday-venkatesha/TwoPhase/actions/runs/50996046366)
for `b62e7e0`: application checks passed; observability failed its container health
probes. Both live Node servers inherited Docker's container hostname, while the
probes requested loopback. The profile now explicitly binds the servers to
`0.0.0.0` inside their containers; published host ports remain loopback-only.
Sanitized failure diagnostics were added and verified locally. This first run is
not counted as passing. The [corrected push run](https://github.com/uday-venkatesha/TwoPhase/actions/runs/50997632254)
and [PR run](https://github.com/uday-venkatesha/TwoPhase/actions/runs/50997643915) at
`66a6b19` both passed their application and observability jobs. Actual live-server
readback output:

```json
{"status": "ok", "trace_id": "10f482bf31e7bc1aabc66ce6c31e2965", "observations": 5, "model": "FakeLLM", "provider_cost_usd": "0"}
```
The smoke spans are explicitly synthetic and incur zero provider cost. Final
check status is recorded in the PR after completion.

The secret scanner flagged the repeated Compose error-message text, then its
embedded connection-string placeholder, as generic passwords. No generated
credential was tracked. Required-variable syntax was simplified to `${NAME:?}`;
the complete `LF_DATABASE_URL` is now generated in the private environment file
from the same Postgres password. Its consistency and nonrotation are tested. Only
this agent's unmerged phase history was rewritten, preserving local backups and
using exact force-with-lease checks. Scanning remains enabled without exclusions.
The final PR checks reverify the changed credential setup and complete stack.

## Outstanding acceptance

- Real-model Alice conversation: blocked by absent `OPENAI_API_KEY`. The CLI fails
  before contacting MCP or creating a thread. API transport tests do not replace
  this acceptance item; no paid run or quality metric is claimed.
- Required trace screenshot: browser access still reports `No browser is available`.
  No screenshot is fabricated from JSON or substituted with a unit test.
- Prior Phase 3 Inspector screenshot: carried forward explicitly when the user
  requested Phase 4 and PR #4 was merged. Earlier automatic approval review rejected
  the isolated Chrome/Playwright capture with its Inspector credential; no fallback
  was retried. CLI Inspector evidence remains in the Phase 3 record.

The phase stays pending these acceptance items. The guide and PR distinguish
working infrastructure from missing paid/visual checks.
