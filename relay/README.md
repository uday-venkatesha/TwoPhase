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
services and keeps the Postgres volume. Phase 4 adds a local naive CLI agent;
there is no customer API or product UI yet.

See the [Phase 0 guide](learn/phase-00-foundations.md) for explanations,
troubleshooting and service checks. The [Phase 1 guide](learn/phase-01-data-and-policies.md)
explains the 50-customer template, isolated copies and validated rules.
The [Phase 2 guide](learn/phase-02-domain-services.md) explains the internal business
services and concurrency checks. Run `make migrate` after pulling to add durable
operation receipts, handbook chunks and agent checkpoints. `make search-setup` explicitly downloads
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
sandbox arguments are for trusted application code; the agent hides them from the
model and injects them at execution. There is no customer authentication or policy gate yet.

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

## Talk to the local baseline

With all three MCP servers running, use a fourth terminal in `relay/`:

```sh
uv run --locked relay chat --as cus_alice --fake
```

Type `I was charged twice for $240 at Corner Cafe.`, then `Yes, refund the duplicate.`
The fake demonstrates a fixed two-turn script; it does not interpret your words.
The result is one $240 refund in a fresh private copy of the fictional data. Save
the printed `thread_id`. `/quit` exits; reopen with `--thread thr_...`. Use `/resume`
in an interactive session, or `--thread thr_... --resume`, to continue interrupted work.
For one-shot turns use `--message 'your message'` instead of interactive input.

Set `OPENAI_API_KEY` privately in `.env` and omit `--fake` to use the configured
real model. That path is implemented but paid acceptance is pending the key.
Settings and prices live in `config/models.yaml` and `config/pricing.yaml`.
The $1 observed-usage stop is not a hard billing guarantee; provider-side budgets
are separate. Each turn also has finite time, attempt, model and tool limits.

This is the deliberately naive Phase 4 baseline: prompt confirmation is not an
authorization check, untrusted content has no reader, and there is no policy gate.
`--as` is a local fictional persona selector, not authentication. Production mode
is rejected. [ADR-0010](docs/decisions/0010-naive-agent-and-recovery.md) explains the scope.

## Inspect traces

Every run writes private JSONL to `.cache/traces/`. These files contain step names,
parent relationships, timings and reported token/cost counts, without chat payloads.
For the optional self-hosted server on a suitably sized Docker host:

```sh
make observability-up
make observability-check
uv run --locked --env-file .env.observability relay chat --as cus_alice --fake
```

Setup preserves existing `.env.observability` secrets. Open `http://127.0.0.1:53000`,
sign in as `relay@localhost.test` using `LF_LOGIN_PASSWORD` from that private file,
and select **Relay local**. Never paste the file or credentials into a PR. The
check command proves synthetic spans reach the server; the chat command records
actual graph steps. Stop this stack with `make observability-down`.

Upstream recommends 16 GiB RAM and 100 GiB disk; ordinary agent tests require only
the existing Postgres/Redis services. See [ADR-0011](docs/decisions/0011-model-boundary-and-tracing.md)
for pins and resource limits, and the [Phase 4 guide](learn/phase-04-naive-agent.md)
for the graph, checkpoints and real verification results.

## For coding agents

Start with [`AGENTS.md`](AGENTS.md).

## For people learning how it works

Start with [`learn/README.md`](learn/README.md).

---

Fernpay is a fictional company. No real payment data is used.
