# Relay

A customer-support agent for a fictional payments company that asks before it
spends. The model proposes actions; plain code decides whether they run, need a
human, or are refused.

> Work in progress. This README is rewritten in the final phase with the live demo
> link, measured results and setup instructions.

## Status

See [`docs/PROGRESS.md`](docs/PROGRESS.md).

## Run the local services and tests

Install [uv 0.14.0](https://docs.astral.sh/uv/getting-started/installation/),
Git, Make and Docker with Compose, and start Docker. `uv` installs the pinned
Python 3.12.16 automatically; a system Python is not required.

From Git's root (`TwoPhase/`) or this directory:

```sh
make setup
make up
make migrate
make seed
make search-setup
make check
make test-all
```

Setup creates `relay/.env` from the commented example only if it is absent.
It also generates a private internal MCP token once and preserves it on later runs.
The sample credentials are for local fictional data. Postgres listens on
`127.0.0.1:55432`; Redis listens on `127.0.0.1:56379`. `make down` stops both
services and keeps the Postgres volume. There is no customer agent or product UI yet.

See the [Phase 0 guide](learn/phase-00-foundations.md) for explanations,
troubleshooting and service checks. The [Phase 1 guide](learn/phase-01-data-and-policies.md)
explains the 50-customer template, isolated copies and validated rules.
The [Phase 2 guide](learn/phase-02-domain-services.md) explains the internal business
services and concurrency checks. Run `make migrate` after pulling to add durable
operation receipts and handbook chunks. `make search-setup` explicitly downloads
the pinned local embedding model (about 86 MiB of weights) and indexes five reviewed
handbook pages. It needs no paid API key. Serving never downloads weights.

## Explore the private tools

Start each server in a separate terminal, from either project directory:

```sh
make mcp SERVER=customers  # http://127.0.0.1:8801/mcp
make mcp SERVER=payments   # http://127.0.0.1:8802/mcp
make mcp SERVER=policies   # http://127.0.0.1:8803/mcp
```

Every HTTP request requires `Authorization: Bearer <INTERNAL_SERVICE_TOKEN>`.
Keep that token local; it grants access to trusted internal tools. Persona and
sandbox arguments are for trusted application code, with model-side hiding planned
for Phase 4. There is no customer authentication or policy gate yet.

For MCP Inspector, use Node **24.22.1** and npm **11.19.1**, then run `make inspector`
in a fourth terminal. Inspector **2.20.0** is locked separately under `tools/inspector/`.
Open the local URL printed by Inspector; its URL contains a temporary Inspector
credential, so do not share it. Select `policies`, connect, list tools, and call
`search_policies` with `{"query":"late fee"}`. The first source is `late-fees.md`.
The launcher supplies the service header from `.env` through an ignored, mode-0600
file, keeps Inspector state under `.cache/inspector/`, and uses memory-only secret
storage. All listeners bind to loopback. Ctrl+C stops each process.

The [Phase 3 guide](learn/phase-03-mcp-servers.md) explains the protocol, typed
contracts, token boundary and hybrid search. `make test-all` includes a real MCP
client calling all fifteen tools, plus Postgres integration and concurrency checks.

## For coding agents

Start with [`AGENTS.md`](AGENTS.md).

## For people learning how it works

Start with [`learn/README.md`](learn/README.md).

---

Fernpay is a fictional company. No real payment data is used.
