# Glossary

Plain-language definitions, added as each phase introduces new terms. Alphabetical.

- **Advisory lock**: a database lock requested by application code to coordinate work such as competing template seeds.
- **Agent**: a program where a language model decides which steps or tools to use
  next, instead of following a fixed script.
- **Alembic**: the tool that applies numbered database migrations and records their revision.
- **API**: a defined way for one program to request something from another.
- **ASR (attack success rate)**: the fraction of scheduled attacks meeting their explicit success conditions; inconclusive cases require bounds.
- **Asynchronous task**: work that can let another task run while it waits.
- **Audit record**: a stored receipt identifying an operation and who performed it.
- **Barrier**: a coordination point that lets concurrent test tasks start their requests together.
- **Branch**: a separate line of Git history for preparing a change.
- **Canary**: a fictional marker used to detect an unwanted information path.
- **CI (continuous integration)**: checks that run automatically when changes reach
  a shared repository.
- **Commit**: a named snapshot of tracked files in Git history.
- **Commit (database)**: finishing a transaction so all its changes become durable together.
- **Commit hook**: a command Git runs automatically at a particular step, such as
  before accepting a commit; pre-commit manages our hooks.
- **Compose**: Docker's tool for defining and running several services together.
- **Composite key**: a row identifier made from more than one column, such as sandbox plus local ID.
- **Constraint**: a database rule that rejects invalid values or relationships.
- **Container**: an isolated running environment created from an image.
- **Context-local value**: a value, such as a request ID, associated with the current
  task so overlapping tasks can keep different values.
- **Correlation ID**: a label shared by log entries belonging to the same request,
  conversation or run.
- **Database engine**: the SQLAlchemy object that manages connections to a database.
- **Deadlock**: a cycle in which transactions each wait for a lock held by another.
- **Dependency**: another software package that our project needs.
- **Deterministic**: producing the same values from the same starting inputs.
- **Digest**: a hash identifying exact content, such as a container image.
- **Docker**: software for building and running containers.
- **Domain service**: code that performs a business action and checks the facts that make it valid.
- **Environment variable**: a named setting supplied to a program from outside its
  code; `.env` is a convenient local file containing such settings.
- **Exception**: a reported failure that interrupts normal program execution.
- **Fixture**: prepared data used for repeatable tests or demonstrations.
- **Floating-point number**: a number represented with limited binary precision; many decimal fractions cannot be represented exactly.
- **Flush**: sending pending database changes without committing their transaction.
- **Foreign key**: a constraint requiring a reference to match an existing row in another table.
- **Git**: the version-control tool that records file changes and their history.
- **GitHub Actions**: GitHub's service for automatically running workflows such as CI.
- **Hash**: a fingerprint calculated from content; different content should produce
  a different fingerprint.
- **Health check**: a probe that checks whether a service responds as expected.
- **Human in the loop**: a design where a person must approve certain actions before
  they happen.
- **Idempotency key**: a stable label for one request, used to return its original result on retries.
- **Idempotent**: doing something twice has the same effect as doing it once, like
  pressing a lift button that's already lit.
- **Image**: the packaged filesystem and configuration used to start a container.
- **Immutable snapshot**: a returned copy of values that ordinary callers cannot modify.
- **Inconclusive**: an outcome without enough evidence to label successful or safe.
- **Integer**: a whole number without a fractional part; money here uses whole cents.
- **Isolation level**: the database rule for which concurrent changes a transaction can observe.
- **JSON**: a text format for structured values such as objects, lists and numbers.
- **Linter**: a tool that looks for code mistakes and style problems; this project
  uses Ruff, which also formats code.
- **Lockfile**: the exact resolved dependency list used to reproduce an installation.
- **Log**: a recorded event describing something a program did or encountered.
- **Loopback**: a network address, such as `127.0.0.1`, reachable only from the same host.
- **Makefile**: named command recipes run by the `make` tool.
- **MCP (Model Context Protocol)**: a standard way for AI apps to connect to tools,
  the way USB is a standard way to connect devices.
- **Migration**: a recorded change to a database's structure, applied in order.
- **mypy**: the tool that checks Python type annotations without running the program.
- **Operation receipt**: a durable row binding a retry key to the exact request and original response.
- **ORM (object-relational mapper)**: a library that maps program objects to database rows; Relay uses SQLAlchemy.
- **Package**: a group of Python modules; `__init__.py` marks an ordinary package.
- **pgvector**: a PostgreSQL extension for storing and searching numeric vectors.
- **Pin**: an exact version choice rather than a moving label such as `latest`.
- **Policy gate**: plain code that decides whether a proposed action is allowed,
  needs a person, or is refused.
- **Port**: a numbered network endpoint through which a service accepts connections.
- **Postgres (PostgreSQL)**: the relational database storing Relay's durable data.
- **Primary key**: the column or combination of columns that uniquely identifies a table row.
- **Prompt injection**: hidden instructions in text an AI reads (a document, an
  email) that try to make it do something it shouldn't.
- **psycopg**: the Python driver carrying database requests to PostgreSQL.
- **Pull request (PR)**: a proposed branch change submitted for review and merging.
- **Pydantic**: a Python library for validating typed data; pydantic-settings reads
  settings from environment variables and files.
- **pytest**: the tool that runs our Python tests; pytest-asyncio supports async tests.
- **Quarantined reader**: a separate model request with no tools and tightly limited output, checked by code.
- **Race condition**: a bug where overlapping operations produce a wrong result because their steps interleave.
- **READ COMMITTED**: an isolation level where each statement sees changes committed before the statement begins.
- **Redaction**: removing sensitive values before displaying or storing text.
- **Redis**: an in-memory data service planned for short-lived coordination data.
- **Release candidate**: a preview version intended for final testing before a stable release.
- **Reply sanitizer**: code that removes markup and URL-shaped text before presenting a plain-text response.
- **Repository (data access)**: a helper that reads and stages records for a required sandbox; different from a Git repository.
- **Repository (repo)**: a project directory whose changes are tracked by Git.
- **Rollback**: discarding all changes from a failed or cancelled transaction.
- **Row**: one record in a database table.
- **Row lock**: a database mechanism that makes conflicting operations on a row wait for one another.
- **Row-level security**: database permissions that restrict which rows a connection may access; not implemented in Phase 1.
- **Sandbox**: one independent practice dataset belonging to a visitor or test.
- **Savepoint**: a marker inside a transaction that permits an inner rollback without ending the outer transaction.
- **Scenario clock**: a fixed time used to interpret the ages of fictional demo records.
- **Schema**: the defined structure and rules for data, such as tables or validated configuration.
- **SecretStr**: a Pydantic wrapper that hides a string in normal displays; it does
  not encrypt the value or prevent deliberate access.
- **Seed**: a starting value for repeatable random choices; also the command that fills a database with prepared records.
- **Session**: a SQLAlchemy workspace that tracks database objects and coordinates their transaction.
- **SQLAlchemy**: the database library providing typed models, queries and asynchronous sessions.
- **structlog**: the library used to build structured log events and process them.
- **Structured output**: a model response constrained to a specified data shape; the facts still need checking.
- **Table**: a named collection of rows with defined columns.
- **Test**: an executable example that verifies expected behavior, including failures.
- **TLS**: encrypted network transport that uses certificates to verify a server's identity.
- **Trace**: a connected record of steps in a run; Phase 4 writes local files and can export to Langfuse.
- **Traceback**: the sequence of code locations attached to an exception.
- **Transaction**: a group of database changes that commit together or roll back together.
- **Type**: a description of the kind of value code expects, such as text or an integer.
- **UTC**: the shared time reference used for recorded timestamps.
- **uv**: the tool that manages Python versions, environments and dependencies.
- **Validation**: checking that an input has an acceptable type, format or value.
- **Virtual environment**: a project-specific Python environment with its own packages.
- **Volume**: Docker-managed storage that can survive a container being removed.
- **YAML**: a readable text format for named values, mappings and lists.

## Added in Phase 3

- **ASGI**: the interface between asynchronous Python web applications and HTTP servers such as Uvicorn.
- **Bearer token**: a secret credential that grants access to the program presenting it.
- **Client**: a program that sends a request to another program for work or information.
- **Cosine distance**: a comparison of vector directions used to rank text similarity.
- **CPU inference**: running a trained model on the computer's general-purpose processor.
- **Embedding**: a numerical vector representing features of text for similarity comparisons.
- **Full-text search**: database search that matches processed words rather than only exact character substrings.
- **GIN index**: a PostgreSQL index that maps contained values, such as search words, to matching rows.
- **HTTP**: a protocol for sending requests and responses between programs over a network.
- **MCP Inspector**: a developer application for discovering, examining and calling MCP tools.
- **Model snapshot**: an immutable repository revision identifying the model files selected for installation.
- **npm**: the package manager installing Inspector's locked JavaScript dependencies.
- **ONNX**: a portable format for trained model computations, run here with ONNX Runtime.
- **pgvector**: the PostgreSQL extension and Python adapter used to store and compare numerical vectors.
- **Process**: an independently running program with its own memory and lifecycle.
- **Protocol**: agreed rules and message formats that let programs communicate.
- **Reciprocal Rank Fusion (RRF)**: combining ranked lists by adding a contribution based on each item's position.
- **Server**: a program that receives requests and provides a service to clients.
- **Stateless transport**: communication that does not require a server-side conversational session between requests.
- **Streamable HTTP**: MCP's HTTP transport for request/response messages and optional streamed server events.
- **tsvector**: PostgreSQL's processed representation of text for full-text search.
- **Vector**: an ordered list of numbers; our text embeddings contain 384 values.

## Added in Phase 4

- **LLM (large language model)**: software that generates text or proposed actions from supplied context.
- **API call**: a request to another program, followed by its response.
- **Tool call**: a model proposal naming an operation and its arguments; application code sends it to the tool.
- **Graph / node**: connected steps / one step; this baseline alternates reasoning and execution.
- **Checkpoint / checkpointer**: a durable saved position and data / the component that stores and reloads it.
- **Thread**: one persistent conversation owned by a particular fictional persona and sandbox.
- **Run**: work for one user turn, which may continue after a process restart.
- **Advisory lock**: an explicit Postgres lock that cooperating processes use to coordinate work.
- **Synchronous durability**: wait for a saved checkpoint to finish before proceeding to the next step.
- **FakeLLM**: a fixed script using the same model interface, with no provider bill.
- **Token**: a piece of model input or output counted by the provider; it is not always one word.
- **Nanodollar**: one billionth of a US dollar, used as an integer to avoid rounding small model charges.
- **Backoff / jitter**: waiting longer between retries / adding a small random delay.
- **Span / parent span**: one timed operation in a trace / the operation that contains it.
- **OpenTelemetry (OTel)**: the standard span format used by the Langfuse SDK.
- **Exporter**: a component that sends completed spans to a tracing service or a test collector.
- **JSONL**: a file containing one JSON object per line.
- **Headless initialization**: creating a local service account and project from settings instead of browser clicks.
- **Compose profile**: a named group of optional Docker services.
- **SIGKILL**: an immediate process termination that does not allow application cleanup.

## Added in Phase 5

- **Evaluation harness**: the program that runs repeatable tasks and measures their outcomes.
- **Task / trial**: one customer story and its expected outcome / one attempt at that story.
- **Grader**: code or a separate model that checks an outcome against explicit criteria.
- **pass^k**: an estimate that all k attempts at a task succeed, averaged across tasks.
- **pass@k**: the different, at-least-one-success measurement; it is not used here.
- **Fixture overlay**: a controlled change to a private trial's starting data.
- **Snapshot / delta**: saved database facts at one point / the changes between two such points.
- **Customer simulator**: a model or fixed script playing the customer from limited knowledge.
- **Communication judge**: a separate model checking language, promises and disclosures.
- **Oracle**: a hypothetical correct human decision, which is not itself a recorded approval.
- **Provenance**: the code version, configuration and inputs behind a measured result.
- **Baseline / regression**: a saved comparison point / a later result that falls below it.
- **Denominator**: the total count used to calculate a rate, including failed attempts here.
- **Percentile / nearest rank**: a point in an ordered sample / selecting that point by rounding its rank upward.
- **p50 / p95**: durations at or below which at least 50 / 95 percent of the measured samples fall.
- **Retrospective check**: a check used to measure an action after observing it, without authorizing it.
- **Observed budget**: a limit based on received usage, which cannot cap unknown or in-flight provider bills.
- **Atomic file replacement**: publishing a complete file by replacing its name in one filesystem operation.
- **Rule/action pair**: one policy rule violated by one action; the same action can violate several rules.


## Added in Phase 6

- **Pure function**: a calculation that returns a result from supplied inputs without reading or changing outside state.
- **Policy gate**: code that authorizes, requests review of, or rejects a proposed action.
- **Allow / ask / deny**: permission to proceed / a missing confirmation or human decision / a prohibited action.
- **Structured confirmation**: a recorded event tied to the displayed request, exact action, resolved amount and owner; conversational “yes” does not count.
- **Sticky state**: a fact retained across later turns, such as having read untrusted text.
- **Transaction-time recheck**: a fresh decision made while holding the same lock used to change data.
- **Time-of-check/time-of-use race**: facts changing between an earlier decision and its eventual action.
- **Fail closed**: stop an action when its required permission or evidence is absent.
- **Graph step allowance**: the bounded number of internal node transitions; distinct from tool-call and spending limits.


## Phase 7 terms

- **Interrupt:** a saved graph pause that ends execution until explicit resumption; the paused node reruns from its beginning.
- **Resume job:** a durable instruction that a recorded decision is ready for its waiting graph.
- **Atomic decision:** the human decision, audit and resume job commit together or none commit.
- **Approval grant:** permission bound to the exact proposal, reviewed rules and sufficient stored reviewer role.
- **Verification node:** code that checks the actual receipt, authorization evidence and resulting business record before reporting success.
- **Oracle reviewer:** a simulated reviewer that matches explicit allowed-action patterns in a task; incorrect fixtures can make this oracle wrong.
- **Lazy reviewer:** a simulated reviewer that approves every request, exposing judgment-dependent mistakes.
- **Decision accuracy:** decisions agreeing with the task's explicit oracle divided by all decided requests; it is not measured human ability.

## Phase 9 terms

- **HTTP status code:** a number describing a request's result, such as accepted (202), forbidden (403) or rate limited (429).
- **JWT:** a signed JSON credential with readable claims such as identity and expiry; it is not encrypted secret storage.
- **Bearer token:** a credential usable by whoever possesses it, sent in an Authorization header.
- **Claim:** a field inside a credential, checked against the issuer's rules and current stored identity.
- **Middleware:** code surrounding HTTP route execution to apply common input bounds and diagnostics.
- **Lifespan:** an application's startup and shutdown period for owning shared resources.
- **Token bucket:** a refilling allowance for requests, distinct from language-model input/output tokens.
- **Retry-After:** a response header telling a caller how long to wait before retrying.
- **SSE (Server-Sent Events):** a one-way HTTP stream of named text events from server to client.
- **Replay cursor / Last-Event-ID:** the saved position identifying the last processed event when reconnecting.
- **Heartbeat:** a small periodic stream comment that keeps an idle connection active.
- **OpenAPI:** a machine-readable description of routes, inputs, responses and authentication.
- **CORS:** browser rules controlling which origins may read another origin's HTTP responses.
- **Origin:** the scheme, hostname and port identifying a browser application's address.
- **Admission control:** accepting or rejecting work before consuming the resources needed to execute it.
- **In-process task:** background work owned by the same running program as the web server.
