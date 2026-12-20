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
make check
make test-all
```

Setup creates `relay/.env` from the commented example only if it is absent.
The sample credentials are for local fictional data. Postgres listens on
`127.0.0.1:55432`; Redis listens on `127.0.0.1:56379`. `make down` stops both
services and keeps the Postgres volume. There is no running agent or UI yet.

See the [Phase 0 guide](learn/phase-00-foundations.md) for explanations,
troubleshooting and service checks. The [Phase 1 guide](learn/phase-01-data-and-policies.md)
explains the 50-customer template, isolated copies and validated rules.
The [Phase 2 guide](learn/phase-02-domain-services.md) explains the internal business
services and concurrency checks. Run `make migrate` after pulling to add durable
operation receipts; `make test-all` includes the independent-connection race tests.

## For coding agents

Start with [`AGENTS.md`](AGENTS.md).

## For people learning how it works

Start with [`learn/README.md`](learn/README.md).

---

Fernpay is a fictional company. No real payment data is used.
