# Phase 00: Foundations

## The short version

We built the project’s starting structure and checks. It can now install its tools,
read settings, hide sensitive values in logs, and start two local data services.
The customer-support agent itself comes in later phases.

## The big idea

A **repository**, or repo, is a folder whose history Git records. Think of it as
a recipe book with earlier editions: a **commit** saves a named edition, and a
**branch** lets us prepare a new edition before accepting it into `main`. A
**pull request**, or PR, asks the owner to review those changes.

Our kitchen needs consistent ingredients. A **dependency** is another package
our code uses; a **pin** names its exact version. `uv` is the tool that installs
Python and dependencies. The **lockfile**, `uv.lock`, records the complete resolved
shopping list, including packages needed by other packages. `--locked` refuses
to silently change that list.

A **virtual environment** is a private cupboard for one project’s Python packages.
Here it is `relay/.venv/`. Another project can use different versions without
mixing ingredients. The system Python was an old release candidate, so uv installed
the stable Python named in `.python-version`.

Docker provides separate service environments called **containers**. Picture
labelled lunchboxes: each holds the software it needs. An **image** is the recipe
for a lunchbox; a **digest** identifies its exact contents. Compose starts related
containers together. Our two services are Postgres, the durable database,
and Redis, the future home of short-lived coordination data.

A linter is a spelling checker for code. Ruff checks common mistakes and formatting;
mypy checks whether values agree with their declared **types**. Tests are small
rehearsals that check behavior. **CI**, continuous integration, runs these checks
on GitHub whenever code is pushed or a PR changes. It is like another cook following
the recipe in a clean kitchen: local success alone is not enough.

## Where this fits

```mermaid
flowchart LR
    Config[Settings: built] --> Later[Future API and agent]
    Later --> Logs[JSON logging: built]
    Later --> PG[Postgres: running]
    Later --> Redis[Redis: running]
    Checks[Local checks and CI: built] -. verify .-> Config
    Checks -. verify .-> Logs
```

This diagram describes Phase 0. **Changed in Phase 4:** a local CLI now calls
models and private tools, saves conversations, and exports traces. The customer
API and frontend remain planned. [ADR-0011](../docs/decisions/0011-model-boundary-and-tracing.md)
explains the optional tracing stack; ordinary setup still starts only Postgres
and Redis.

## What we built

Paths below start inside `relay/` unless marked `../` for Git’s root. Empty
`__init__.py` files make Python packages; `.gitkeep` files keep empty directories
in Git. The table records files introduced in Phase 0.

| File | What it does |
|---|---|
| `../Makefile` | Forwards supported commands into `relay/`. |
| `../.gitignore` | Excludes local secrets, environments and generated files. |
| `../.pre-commit-config.yaml` | Runs lint and format checks before commits. |
| `../.github/workflows/ci.yml` | Runs code and service checks on GitHub. |
| `.python-version` | Selects Python 3.12.16. |
| `pyproject.toml` | Declares the package, direct pins and check configuration. |
| `uv.lock` | Records the resolved dependency versions and hashes. |
| `.env.example` | Documents settings with disposable local credentials. |
| `Makefile` | Implements setup, up, down and check. |
| `docker-compose.yml` | Defines the two pinned services, storage and health checks. |
| `scripts/check_services.sh` | Verifies live service versions and responses. |
| `src/relay/__init__.py` | Defines the main package. |
| `src/relay/config.py` | Loads and validates settings. |
| `src/relay/observability/__init__.py` | Defines the observability package. |
| `src/relay/observability/logging.py` | Configures correlated, redacted JSON output. |
| `src/relay/db/__init__.py` | Reserves database code. |
| `src/relay/domain/__init__.py` | Reserves business services. |
| `src/relay/policy/__init__.py` | Reserves policy decisions. |
| `src/relay/mcp_servers/__init__.py` | Reserves private tool servers. |
| `src/relay/agent/__init__.py` | Reserves the agent graph. |
| `src/relay/approvals/__init__.py` | Reserves human approvals. |
| `src/relay/jobs/__init__.py` | Reserves durable work queues. |
| `src/relay/llm/__init__.py` | Reserves model clients and fakes. |
| `src/relay/api/__init__.py` | Reserves the web API. |
| `tests/__init__.py` | Defines the test package. |
| `tests/unit/__init__.py` | Groups fast isolated tests. |
| `tests/unit/test_config.py` | Tests settings and validation failures. |
| `tests/unit/test_logging.py` | Tests emitted logs and concurrent context. |
| `tests/integration/__init__.py` | Reserves real-service tests. |
| `tests/concurrency/__init__.py` | Reserves later concurrency tests. |
| `alembic/versions/.gitkeep` | Reserves database migrations. |
| `config/.gitkeep` | Reserves future model and pricing files. |
| `policies/handbook/.gitkeep` | Reserves policy handbook pages. |
| `evals/__init__.py` | Defines the future evaluation package. |
| `evals/simulator/__init__.py` | Reserves simulated customers. |
| `evals/graders/__init__.py` | Reserves outcome graders. |
| `evals/tasks/.gitkeep` | Reserves evaluation tasks. |
| `evals/attacks/.gitkeep` | Reserves attack cases. |
| `evals/reports/.gitkeep` | Reserves evaluation reports. |
| `evals/results/.gitkeep` | Reserves measured results. |
| `loadtest/__init__.py` | Defines future load-testing tools. |
| `loadtest/results/.gitkeep` | Reserves traffic-test results. |
| `frontend/.gitkeep` | Reserves the future web application. |
| `AGENTS.md` | Documents current commands and nested paths. |
| `README.md` | Adds foundation setup instructions. |
| `docs/ARCHITECTURE.md` | Distinguishes current services from planned infrastructure. |
| `docs/PHASES.md` | Records the approved Langfuse deferral. |
| `docs/PROGRESS.md` | Records completion, gaps and the next phase. |
| `docs/decisions/0003-reproducible-foundations.md` | Explains directory and pinning choices. |
| `docs/decisions/0004-defer-local-langfuse.md` | Explains when local tracing will arrive. |
| `docs/verification/phase-00.md` | Saves observed acceptance output. |
| `learn/README.md` | Links this guide in the learning index. |
| `learn/glossary.md` | Defines new terms. |
| `learn/phase-00-foundations.md` | Explains this phase. |

## The important code, line by line

Settings are like a labelled control panel. An **environment variable** supplies a
setting from outside Python; `.env` is a local convenience file. Environment values
take precedence, so deployment can override a developer’s defaults. These excerpts
come from [config.py](../src/relay/config.py):

```python
model_config = SettingsConfigDict(  # Configure how this settings class reads values.
    env_file=".env",  # Read the local settings file when it exists.
    env_file_encoding="utf-8",  # Interpret text consistently across machines.
    extra="ignore",  # Allow Compose-only entries in the same file.
    hide_input_in_errors=True,  # Avoid echoing rejected values in displayed errors.
)  # Finish the settings options.
app_env: Literal["development", "test", "production"] = "development"  # Limit labels.
log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"  # Limit severity.
database_url: SecretStr  # Require a database address with a hidden normal representation.
redis_url: SecretStr  # Require a Redis address with the same protection.
```

Validation is a ticket inspector: a misspelled level or wrong URL scheme is refused
before a client uses it. `SecretStr` hides ordinary displays; deliberate access with
`get_secret_value()` is still possible. It is not encryption.

Logs are an activity diary. **JSON** gives each entry named fields, while
**correlation IDs** attach the same request, conversation and run labels to related
entries. The final logging steps are deliberately ordered:

```python
processors=[  # Apply these steps to every entry reaching our configured handler.
    structlog.stdlib.ProcessorFormatter.remove_processors_meta,  # Remove internal bookkeeping.
    _Redactor(tuple(secrets)),  # Remove sensitive values, including formatted exception text.
    structlog.processors.JSONRenderer(),  # Encode the cleaned entry as JSON last.
],  # Finish the final output pipeline.
```

An **exception** is a reported failure; its traceback describes where it happened.
Redaction runs after traceback formatting so secrets in failure messages receive
the same treatment. Separate asynchronous tasks use context-local labels, like
separate order tickets: one customer’s labels must not appear on another’s logs.

## Try it yourself

**Changed in phase 03:** setup generates a private service token; run `make search-setup` before the full database tests.

Prerequisites are Git, Make, uv 0.14.0 and running Docker with Compose. Install uv
using its [versioned installer instructions](https://docs.astral.sh/uv/getting-started/installation/),
or update an existing standalone installation with `uv self update 0.14.0`.
Run this from Git’s root:

```sh
make setup  # Install locked dependencies, create .env if absent, and install hooks.
make up  # Start the databases and wait for health checks.
make check  # Run lint, formatting, strict types and tests.
```

Historical Phase 0 output; current counts appear in the Phase 4 guide:

```text
Using CPython 3.12.16
Creating virtual environment at: .venv
Installed 31 packages in 113ms
pre-commit installed at .git/hooks/pre-commit
All checks passed!
23 files already formatted
Success: no issues found in 13 source files
============================== 17 passed in 0.42s ==============================
```

For service checks, enter `relay/`:

```sh
docker compose ps  # Both services should say healthy.
sh scripts/check_services.sh  # Check real responses without creating business tables.
make down  # Stop services while keeping the Postgres volume.
```

The service script emitted exactly:

```text
Postgres 16.16: ready (pgvector 1.0.0 available, UTC)
Redis 7.4.12: PONG
```

**pgvector** is an installed database extension for later similarity search; it is
enabled by the Phase 1 migration, a recorded database change. A **volume** keeps
Postgres files after its container stops.
Redis intentionally has no persistence because it will hold transient coordination.

This runnable logging example uses only fake sensitive values:

```sh
uv run --locked python - <<'PY'  # Run Python inside the project environment.
import structlog  # Import the logging library.
from relay.config import Settings  # Import the settings reader.
from relay.observability.logging import configure_logging  # Import our setup function.
configure_logging(Settings())  # Configure JSON output from the local settings.
structlog.get_logger().info("received card 4111 1111 1111 1111", api_key="fake-demo-key")  # Log fake data.
PY
```

The event and API key become `[REDACTED]`; timestamp and IDs vary with context.
Do not use logging to store sensitive payloads. The processor recognizes configured
secrets and common patterns, not every possible secret or encoding.

## What could go wrong

These errors occurred during this phase:

| You see | It means | Fix |
|---|---|---|
| `Cannot connect to the Docker daemon` | Docker’s service is stopped. | Start Docker Desktop, then retry. |
| `bind: address already in use` | Another service owns the requested port. | Set available ports in `.env` and update the matching URLs. |
| `CERTIFICATE_VERIFY_FAILED` | The old system Python could not validate HTTPS certificates. | Use managed Python; metadata checking used the system HTTP client without disabling TLS checks. |
| `I001 Import block is un-sorted or un-formatted` only in hooks | The nested directory changed package classification. | The committed Ruff configuration explicitly identifies `relay` as first-party. |
| `docs/ARCHITECTURE.md: File would be reformatted` | Ruff also discovered illustrative Markdown code. | Checks now explicitly target the Python code directories. |
| GitGuardian: `Generic Password` | Compose's error text was misclassified. | Simplified the required-value expression throughout the phase commits. |

## New words

The [glossary](glossary.md) includes every term introduced here, including UTC
(the shared time reference), health check (a readiness probe), and commit hook
(an automatic check before saving a commit).

## How this connects

**Changed in phase 01:** [Data and policies](phase-01-data-and-policies.md) adds
tables, fixtures, validated rules and more checks. Phase 0 is merged.
**Changed in phase 02:** internal business services and concurrency tests now run.

## Check yourself

1. Why commit a lockfile but ignore `.venv/`?
<details><summary>Answer</summary>The lockfile is a portable installation recipe; the environment contains generated packages specific to a machine.</details>

2. Why redact after formatting exceptions?
<details><summary>Answer</summary>Formatting creates traceback text that may itself contain sensitive values. The final text must pass through redaction.</details>

3. Does a healthy Postgres container mean the banking tables exist?
<details><summary>Answer</summary>No. It means the service is ready; application tables and extension activation arrive through Phase 1 migrations.</details>
