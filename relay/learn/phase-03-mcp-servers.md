# Phase 03: MCP servers

## The short version

We gave the bank's actions a standard connection that other programs can use.
Only programs holding our private service credential can reach those actions.
Programs can now inspect fifteen tools, call them, and search the reviewed support handbook.

## The big idea

A **protocol** is an agreement about how programs communicate. USB gives different
devices a common connection; Model Context Protocol (**MCP**) gives different
software clients a common way to discover and call tools. A **client** asks for
something. A **server** receives the request and performs the work. Here, the
official Python client and the developer application MCP Inspector are clients;
our customers, payments and policies programs are servers.

The connection does not make a request wise or authorized. A USB cable does not
decide which documents you may read. Similarly, MCP describes messages and results;
Relay's business services still check ownership and financial facts. The future
policy gate will decide whether a model's proposal has enough evidence and approval.

A **schema** describes the shape of data: required field names, allowed values and
types. Think of a form that rejects a date written in the amount box. Our refund
form requires integer cents. It rejects `true`, `1.0`, and the string `"1000"`, even
though some libraries can convert these into integers. Extra fields also fail.
Output schemas describe the returned data, so clients can check responses too.

## Where this fits

```text
Python client / MCP Inspector
       | HTTP + private service credential
       v
customers :8801     payments :8802     policies :8803
       |                  |                  |
       +---- Phase 2 services ----+     local embedding model
                                 |           |
                                 +--- Postgres
```

Each server is a separate **process**, an independently running program. That makes
the boundary real: clients cannot call a Python function by sharing its memory.
They send HTTP messages instead. Each server owns its database connections and
closes them when it stops. **ASGI** is the interface connecting our asynchronous
Python application to Uvicorn, the program listening for HTTP requests.

The current **stateless** MCP protocol needs neither an initialization handshake
nor a session identifier. Stateless does not mean forgetting business actions:
refund receipts still live in Postgres. A fresh client retry receives the original
result. Authentication also happens again on every HTTP request.

## What we built

Paths are relative to `relay/` unless prefixed with `../`. The table includes the
implementation, tests, configuration and documentation changed in this phase.

| File | What it does |
|---|---|
| `src/relay/mcp_servers/app.py`, `serve.py` | Assemble the three applications and run their loopback listeners. |
| `src/relay/mcp_servers/auth.py`, `setup_token.py` | Check every HTTP credential and generate local credentials once. |
| `src/relay/mcp_servers/contracts.py`, `registration.py` | Publish strict inputs and typed outputs through the pinned SDK. |
| `src/relay/mcp_servers/customers.py` | Expose six customer and card tools. |
| `src/relay/mcp_servers/payments.py` | Expose seven payment tools using existing transaction services. |
| `src/relay/mcp_servers/policies.py` | Expose handbook search and numbered internal-rule lookup. |
| `src/relay/mcp_servers/inspector.py` | Launch Inspector with private configuration and local state. |
| `src/relay/policy/embeddings.py` | Download explicitly and run the pinned embedding model locally. |
| `src/relay/policy/index.py`, `search.py` | Replace the reviewed corpus atomically and combine two search rankings. |
| `config/embeddings.yaml` | Pin the model, snapshot, files and vector size. |
| `src/relay/db/models.py` | Add the scoped handbook passage model. |
| `alembic/env.py`, `alembic/versions/0003_index_reviewed_handbook_for_hybrid_.py` | Render vector types and migrate the search table and index. |
| `src/relay/config.py`, `.env.example` | Add private credentials and model/project paths. |
| `src/relay/observability/logging.py`, `tests/unit/test_logging.py` | Redact the configured service token and test it. |
| `tests/unit/test_mcp_contracts.py`, `test_policy_search.py` | Check strict values, credentials, chunking, ranking and malformed vectors. |
| `tests/concurrency/test_mcp_http.py` | Call all fifteen tools through real sockets and inspect persisted effects. |
| `tests/integration/test_policy_search.py` | Check both search branches, scope isolation and failed rebuilds in Postgres. |
| `pyproject.toml`, `uv.lock` | Pin Python dependencies and their resolved versions. |
| `tools/inspector/package.json`, `package-lock.json`, `.node-version`, `.npmrc` | Isolate and lock the developer Inspector installation. |
| `Makefile`, `../Makefile`, `../.github/workflows/ci.yml` | Add server/search commands and prepare search in CI. |
| `AGENTS.md`, `README.md` | Explain the available commands and current boundaries. |
| `docs/ARCHITECTURE.md`, `docs/POLICIES.md`, `docs/PROGRESS.md` | Record implemented behavior and remaining phases. |
| `docs/decisions/0008-private-mcp-contracts.md`, `0009-local-hybrid-policy-search.md` | Explain the protocol and search choices. |
| `docs/verification/phase-03.md`, `phase-03-inspector-cli.json` | Save observed checks and Inspector results. |
| `learn/README.md`, `glossary.md`, `phase-00-foundations.md`, `phase-01-data-and-policies.md`, `phase-02-domain-services.md`, this guide | Keep the learning sequence accurate. |

## The important code, line by line

These excerpts show the actual credential comparison and ranking calculation.

```python
# From src/relay/mcp_servers/auth.py: check every HTTP request.
if scope["type"] == "http":  # Lifespan messages are internal startup/shutdown events.
    headers = [  # Collect all credentials, so duplicates cannot become ambiguous.
        value for key, value in scope.get("headers", []) if key.lower() == b"authorization"  # HTTP names ignore case.
    ]  # Keep the original credential bytes.
    scheme, separator, credential = (  # Split the header into scheme and secret.
        headers[0].partition(b" ") if len(headers) == 1 else (b"", b"", b"")  # Require exactly one header.
    )  # Missing or duplicate credentials become empty values.
    if (  # Any failed check rejects the request before MCP parses it.
        scheme.lower() != b"bearer"  # A bearer token grants access to whoever holds it.
        or not separator  # The header needs a separator after the scheme.
        or not compare_digest(credential, self._token)  # Use the standard secret-comparison function.
    ):  # The application below receives no unauthenticated request.
        await JSONResponse(  # Return a small HTTP response without reflecting the secret.
            {"error": "unauthorized"},  # Give every credential failure the same message.
            status_code=401,  # HTTP 401 means authentication is required.
            headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"},  # Identify the scheme and prohibit caching.
        )(scope, receive, send)  # Send the response using ASGI.
        return  # Stop before the tool server runs.
# From src/relay/policy/search.py: combine independently ranked result lists.
scores: dict[str, float] = {}  # Collect one total per passage identifier.
for ranking in rankings:  # Visit the lexical list and then the semantic list.
    for rank, item in enumerate(dict.fromkeys(ranking), start=1):  # Remove duplicates; rank one is best.
        scores[item] = scores.get(item, 0.0) + 1.0 / (constant + rank)  # Add each branch's vote.
return sorted(scores.items(), key=lambda pair: (-pair[1], pair[0]))  # Highest total first; IDs settle ties.
```

## Searching the handbook

Imagine two librarians suggesting pages. One looks for matching words; the other
looks for similar meaning. **Full-text search** is the first librarian. An
**embedding**, a numerical description of text, helps the second. Our local MiniLM
model produces 384 numbers per passage; pgvector stores and compares those vectors.
**Cosine distance** compares their directions to rank similarity.

Their original scores use different scales. **Reciprocal Rank Fusion** combines
positions instead: first place contributes `1 / 61`, second `1 / 62`, and so on.
A passage found by both searches receives both contributions. We return up to five
passages with their source names. This ordering is useful evidence, not a guarantee
that a passage answers every question.

Only reviewed handbook text enters the reserved search scope. Visitor content
cannot become policy by containing matching words. Rebuilding computes vectors
first, then replaces the index and records an audit together. Invalid vectors
leave the previous index intact. Model files are pinned to an immutable snapshot;
starting a server never silently downloads new weights.

## Try it yourself

```sh
make setup          # Install locked tools and generate a local credential once.
make up             # Start Postgres and Redis.
make migrate        # Add the search table.
make seed           # Prepare fictional customers.
make search-setup   # Download the pinned model and index the handbook.
make check          # Run lint, types and the fast tests.
make test-all       # Include real database and HTTP contract tests.
```

Historical Phase 3 output; current counts are in the Phase 4 guide:

```text
All checks passed!
74 files already formatted
Success: no issues found in 47 source files
============================== 99 passed in 1.57s ==============================
158 passed in 8.57s
No new upgrade operations detected.
```

Run the three `make mcp SERVER=...` commands and `make inspector` as described in
the [README](../README.md). Inspector's CLI discovered six customer tools, seven
payment tools and two policy tools; its `late fee` search returned `late-fees.md`
first. The required UI screenshot remains pending because this session had no
connected browser and the separate-browser capture was rejected by automatic review.

## What could go wrong

| Real observation | Meaning and resolution |
|---|---|
| `Argument 1 to "to_thread" has incompatible type overloaded function` | The type checker could not select the download function's overload; a typed wrapper fixed it. |
| `Local embedding model is missing; run make model-setup` | The tested empty-cache failure requires explicit setup before serving. |
| `No browser is available` | Browser connection was unavailable; CLI verification succeeded, but no screenshot is claimed. |
| `Project directory relay does not exist` | A verification command combined a changed directory with a relative project path; rerun from `relay/` without the extra project argument. |

## New words

The [glossary](glossary.md) defines protocol, client, server, process, schema, ASGI,
bearer token, stateless transport, embedding, cosine distance, full-text search,
GIN index, model snapshot and Reciprocal Rank Fusion.

## How this connects

Phase 2 supplied transaction-safe actions. Phase 3 makes those actions callable
through a private protocol boundary. **Changed in Phase 4:** the local CLI connects a model and hides identity
fields from its schemas. Customer authentication, policy decisions and durable human
approvals still belong to later phases; a working protocol does not replace them.

## Check yourself

1. Does knowing the service token prove that Alice confirmed a refund?
<details><summary>Answer</summary>No. It authenticates the calling program. Customer identity, confirmation and approval require their own trusted records.</details>

2. Why does a refund retry from a new client still return the original result?
<details><summary>Answer</summary>The response receipt is stored in Postgres, independently of the HTTP connection and client memory.</details>

3. Why combine search positions instead of adding the two raw scores?
<details><summary>Answer</summary>The two searches measure different things on different scales. Rank positions give their contributions a common interpretation.</details>
