# ADR-0008: Private stateless MCP contracts

Status: accepted for Phase 3 implementation; visual acceptance remains pending.
Date: 2026-12-20.

## Context

Phase 2 services protect database invariants and retries. Phase 3 needs an actual
protocol boundary that other clients can inspect and call, without introducing a
model or implying that service authentication authorizes a customer's request.

## Decision

Use MCP Python SDK 2.4.0 `MCPServer`, Uvicorn 0.58.0 and Streamable HTTP. Each of
customers, payments and policies owns a separate process, async engine and lifespan.
Use the stateless 2026-07-28 protocol; tests assert no initialize handshake and no
session-ID header. Pin httpx2 2.18.1 and Starlette 1.11.2 explicitly with the SDK.

Wrap every HTTP entry in bearer authentication, including malformed requests and
discovery. Reject absent, wrong or duplicate credentials before parsing. Generate a
random token during local setup, preserve it on reruns, redact it from application
logs, and require it when constructing a server. Bind to loopback, cap request
bodies at 65,536 bytes, and enable the SDK's Host/Origin checks.

Publish strict Pydantic input and output contracts. A small pinned SDK adapter
registers `Tool` metadata explicitly; its validator bypasses the SDK's convenience
parsing of JSON-looking strings. Otherwise `"1000"` could become an integer before
our money validator saw it. Unknown fields, floats and booleans must fail. Publish
output schemas explicitly: supplying only an output model does not enable SDK
structured-result validation. Keep adapters thin; existing services own transactions.

Internal identity arguments belong to the trusted caller. A service token grants
access to these internal primitives; it is not customer authentication and does not
prove confirmation or approval. Phase 4 must remove identity from model-visible
schemas and inject it from trusted state. Gate and approval phases remain necessary.
Own risk-table entries determine classifications; annotations are descriptive only.

## Consequences and validation

The metadata adapter uses SDK submodules and must be rechecked on SDK upgrades.
Real-socket tests exercise all fifteen tools with the official client, validate
outputs, reject unauthenticated traffic and invalid identities, and replay a refund
through a new client while checking one database effect and audit. Inspector 2.20.0
also discovers all tools with strict schema checks. Its isolated Node 24.22.1/npm
11.19.1 lockfile is developer tooling; no product frontend is introduced.

Inspector configuration is ignored and private on disk. Its own temporary URL
credential must not appear in screenshots or PRs. The required visual capture is
pending because this session has no connected Browser and automatic approval review
rejected a separate-browser fallback.

References: [SDK client](https://github.com/modelcontextprotocol/python-sdk/blob/main/docs/client/index.md),
[Streamable HTTP](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports).
