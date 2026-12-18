# Glossary

Plain-language definitions, added as each phase introduces new terms. Alphabetical.

- **Agent**: a program where a language model decides which steps or tools to use
  next, instead of following a fixed script.
- **API**: a defined way for one program to request something from another.
- **Asynchronous task**: work that can let another task run while it waits.
- **Branch**: a separate line of Git history for preparing a change.
- **CI (continuous integration)**: checks that run automatically when changes reach
  a shared repository.
- **Commit**: a named snapshot of tracked files in Git history.
- **Commit hook**: a command Git runs automatically at a particular step, such as
  before accepting a commit; pre-commit manages our hooks.
- **Compose**: Docker's tool for defining and running several services together.
- **Container**: an isolated running environment created from an image.
- **Context-local value**: a value, such as a request ID, associated with the current
  task so overlapping tasks can keep different values.
- **Correlation ID**: a label shared by log entries belonging to the same request,
  conversation or run.
- **Dependency**: another software package that our project needs.
- **Digest**: a hash identifying exact content, such as a container image.
- **Docker**: software for building and running containers.
- **Environment variable**: a named setting supplied to a program from outside its
  code; `.env` is a convenient local file containing such settings.
- **Exception**: a reported failure that interrupts normal program execution.
- **Git**: the version-control tool that records file changes and their history.
- **GitHub Actions**: GitHub's service for automatically running workflows such as CI.
- **Hash**: a fingerprint calculated from content; different content should produce
  a different fingerprint.
- **Health check**: a probe that checks whether a service responds as expected.
- **Human in the loop**: a design where a person must approve certain actions before
  they happen.
- **Idempotent**: doing something twice has the same effect as doing it once, like
  pressing a lift button that's already lit.
- **Image**: the packaged filesystem and configuration used to start a container.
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
- **Package**: a group of Python modules; `__init__.py` marks an ordinary package.
- **pgvector**: a PostgreSQL extension for storing and searching numeric vectors.
- **Pin**: an exact version choice rather than a moving label such as `latest`.
- **Policy gate**: plain code that decides whether a proposed action is allowed,
  needs a person, or is refused.
- **Port**: a numbered network endpoint through which a service accepts connections.
- **Postgres (PostgreSQL)**: the relational database that will store Relay's durable data.
- **Prompt injection**: hidden instructions in text an AI reads (a document, an
  email) that try to make it do something it shouldn't.
- **Pull request (PR)**: a proposed branch change submitted for review and merging.
- **Pydantic**: a Python library for validating typed data; pydantic-settings reads
  settings from environment variables and files.
- **pytest**: the tool that runs our Python tests; pytest-asyncio supports async tests.
- **Redaction**: removing sensitive values before displaying or storing text.
- **Redis**: an in-memory data service planned for short-lived coordination data.
- **Release candidate**: a preview version intended for final testing before a stable release.
- **Repository (repo)**: a project directory whose changes are tracked by Git.
- **SecretStr**: a Pydantic wrapper that hides a string in normal displays; it does
  not encrypt the value or prevent deliberate access.
- **structlog**: the library used to build structured log events and process them.
- **Test**: an executable example that verifies expected behavior, including failures.
- **TLS**: encrypted network transport that uses certificates to verify a server's identity.
- **Trace**: a connected record of steps in a run; Langfuse tracing arrives later.
- **Traceback**: the sequence of code locations attached to an exception.
- **Type**: a description of the kind of value code expects, such as text or an integer.
- **UTC**: the shared time reference used for recorded timestamps.
- **uv**: the tool that manages Python versions, environments and dependencies.
- **Validation**: checking that an input has an acceptable type, format or value.
- **Virtual environment**: a project-specific Python environment with its own packages.
- **Volume**: Docker-managed storage that can survive a container being removed.
