# AGENTS.md — instructions for coding agents working on Relay

Read this whole file before you do anything. Claude Code and Codex both read it.
Longer details live in `docs/`. This file is the contract.

---

## 1. What we are building

**Relay** is a customer-support agent for **Fernpay**, a fictional payments company.
Customers chat with it about duplicate charges, refunds, late fees, locked cards and
disputes. The agent looks things up and proposes fixes. Risky fixes wait in a queue
for a human approver. Every run is traced, and an evaluation suite checks the final
database state to prove the agent did the right thing, repeatedly.

The one idea everything rests on:

> **The model proposes. Code decides.**
> The language model never changes data directly. It proposes a tool call. A plain
> Python policy gate allows it, sends it to a human, or denies it. If the model is
> fooled, the gate still holds.

It must work like a real product, not a notebook demo:
- 100 customers can chat at the same time without lost messages or double refunds.
- Approvals queue up fairly, two approvers never grab the same item, and nothing is
  lost if a server restarts mid-approval.
- It is deployed on free hosting with a polished, distinctive web UI.
- It reports measured numbers: pass^1, pass^4, policy violations, latency and cost
  per task, plus prompt-injection attack success rate.

Full design: `docs/ARCHITECTURE.md`. Phase plan: `docs/PHASES.md`.
Rules the agent enforces: `docs/POLICIES.md`. Evals: `docs/EVALS.md`.
UI direction: `docs/DESIGN.md`. Current status: `docs/PROGRESS.md`.

---

## 2. Who you are working with

The owner is Uday. He is building this to learn production AI engineering and to
show it to employers. He wants to understand every line.

- Explain in plain words. Define any term the first time you use it.
- Prefer complete, working code with comments over abstract descriptions.
- Never hand him code you have not run.
- When something fails, show the real error and explain what it means.

---

## 3. How we work: one phase at a time

The project is split into small phases (`docs/PHASES.md`). Never work on more than
one phase at once, and never start the next phase until Uday says so.

For every phase, follow this loop:

1. **Read.** Open `docs/PROGRESS.md`, the phase section in `docs/PHASES.md`, and any
   doc that phase links to.
2. **Plan.** Reply with a short plan: what you will build, the files you will create
   or change, how you will test it, and any decision he needs to make.
   **Wait for his OK before writing code.**
3. **Branch.** Create `phase/NN-short-name` from `main`.
4. **Build in small steps.** Commit after each working step with a clear message
   (`feat:`, `fix:`, `test:`, `docs:`, `chore:`).
5. **Verify.** Run `make check` (lint, types, tests) and every acceptance command
   listed for the phase. Paste the real output.
6. **Explain.** Write the beginner guide for the phase in `learn/` (rules in
   section 5 and `learn/README.md`).
7. **Record.** Update `docs/PROGRESS.md`: what's done, decisions made, known gaps,
   what's next. Add an ADR in `docs/decisions/` for any real design choice.
8. **Hand off.** Open a pull request with the template below, then stop and give
   Uday a five-line summary and the link to the learn guide.

Pull request description:

```
## What this phase adds
## How to try it (commands + expected output)
## Tests and checks run (paste results)
## Decisions made (link ADRs)
## Known gaps / follow-ups
## Beginner guide: learn/phase-NN-*.md
```

---

## 4. Definition of done (every phase)

- [ ] All acceptance criteria in `docs/PHASES.md` pass, with output shown.
- [ ] `make check` is green.
- [ ] New logic has tests, including the failure cases.
- [ ] No secrets, API keys or `.env` files committed.
- [ ] `learn/phase-NN-*.md` written and `learn/README.md` index updated.
- [ ] `learn/glossary.md` has every new term.
- [ ] `docs/PROGRESS.md` updated.
- [ ] No leftover debug prints, commented-out code, or TODOs without an issue.

---

## 5. The `learn/` folder

`learn/` exists only to teach. A person who has never programmed should be able to
read a phase guide and understand what was built and why. Follow `learn/README.md`
exactly: it has the template. Key rules:

- One file per phase: `learn/phase-NN-short-name.md`.
- Start with "The short version": three sentences, no jargon.
- Use one everyday analogy per big idea.
- List every file added or changed with a one-sentence description.
- Show the important code with **a comment on every line**, rather than paragraphs
  about the code.
- Include "Try it yourself" commands with the exact output to expect.
- Include "What could go wrong" with real errors hit during the phase.
- End with three quiz questions (answers hidden in `<details>`).
- Never write anything in `learn/` that is not true of the code as it is now.

---

## 6. Architecture on one screen

```
Browser (Vercel)  ──HTTPS/SSE──>  FastAPI gateway  ──>  Postgres job queue  ──>  Workers
                                     │                                              │
                                     │ auth, rate limits, SSE                       │ LangGraph agent
                                     ▼                                              ▼
                                   Redis  <── live events, token buckets ──  reader → agent → gate
                                                                               │      │
                                                              ┌────────────────┘      ├─ allow → execute → verify
                                                              ▼                       ├─ ask   → approval queue (pause)
                                                        MCP servers                   └─ deny  → explain to customer
                                              customers · payments · policies
                                                              │
                                                           Postgres
                              business data · checkpoints · approvals · jobs · audit log
```

Tracing goes to Langfuse. Evals run the same graph against a simulated customer and
grade the final database state.

---

## 7. Non-negotiable rules

These protect real money in a real product. Never weaken them, even to make a test pass.

1. **Identity comes from authentication only.** `customer_id` and `sandbox_id` come
   from the verified token. They are never read from chat text, documents, or model
   output. Tool schemas shown to the model do not contain `customer_id`; the execute
   node injects it from state.
2. **Every write goes through the policy gate.** No code path lets the model's tool
   call reach a write tool without a gate decision.
3. **Every write is idempotent.** Each write carries an idempotency key stored under a
   unique constraint. Replaying the same write returns the original result.
4. **Every write is audited** in the same database transaction as the write.
5. **Human-approved actions run only after approval is recorded,** and approval and
   the resume job are committed in one transaction.
6. **Untrusted text never reaches the agent model raw.** Attachments, emails, merchant
   descriptions and old ticket notes go through the quarantined reader (no tools,
   typed output only).
7. **Replies never render links, images or HTML from the model.** Plain text only.
8. **MCP servers are private.** They are not exposed to the internet and require an
   internal service token.
9. **Money is integer cents. Time is UTC.** No floats for money, ever.
10. **No secrets in code or logs.** Config comes from environment variables via
    `pydantic-settings`. Logs redact card numbers, tokens and keys.

---

## 8. Coding standards

- Python 3.12, managed with `uv`. Type hints everywhere; `mypy --strict` on `src/` and `evals/`.
- `ruff` for lint and format. `pytest` for tests.
- Async I/O for anything that waits on the network or the database.
- Layering: routes call services; services call repositories; nothing in a route
  handler contains business logic. The policy gate is pure functions over plain data,
  so it can be tested without a database or a model.
- IDs are prefixed strings: `cus_`, `card_`, `usr_`, `ch_`, `rf_`, `fee_`, `fr_`,
  `dsp_`, `tkt_`, `aud_`, `op_`, `thr_`, `run_`, `cfm_`, `apr_`, `job_`, `sbx_`, `rdr_`, `msg_`, `evt_`.
- Every module and public function has a docstring. Comments explain *why*, not *what*.
- Structured JSON logs via `structlog`, with `request_id`, `thread_id` and `run_id` on
  every line. No `print`.
- Database changes only through Alembic migrations.
- Tests that touch Postgres use a real Postgres (via Docker), not SQLite.
- Frontend: TypeScript strict, no `any` without a comment explaining why.

---

## 9. LLM rules

- Model names, timeouts and prices come from config (`config/models.yaml`,
  `config/pricing.yaml`). Never hard-code a model name in logic.
- Do not pass `temperature` to reasoning models; they reject values other than the
  default. Use `max_completion_tokens`, not `max_tokens`, where the API requires it.
- Every model call goes through `relay.llm` so it gets rate limiting, retries with
  backoff, a timeout, token counting and cost tracking.
- Every model call is traced with `thread_id` and `run_id`.
- A `FakeLLM` (scripted responses, configurable latency) must work everywhere the
  real model does. Tests, CI and load tests use it, so they cost nothing.

---

## 10. Honesty rules

- Never invent numbers. Eval results, latencies and costs in docs, README or UI must
  come from a saved run in `evals/results/` or `loadtest/results/`.
- If something does not work, say so plainly in the PR and in `docs/PROGRESS.md`.
- Never weaken, skip or delete a test to make CI pass. Fix the code or explain.
- Never claim the system is "injection-proof" or "secure". Report measured attack
  success rates and known limitations.

---

## 11. Library notes (checked December 2026 — verify against installed versions)

APIs moved a lot in 2026. Before using a library, check the installed version's docs
or source. Known traps:

- **MCP Python SDK 2.x** renamed `FastMCP` to `MCPServer`
  (`from mcp.server import MCPServer`). Old tutorials using `mcp.server.fastmcp` break.
- **MCP spec 2026-07-28** is stateless: no `initialize` handshake, no
  `Mcp-Session-Id`. Use Streamable HTTP.
- **`langchain.mcp.MCPAdapter`** (`langchain[mcp]>=1.4.0`, beta) replaced the
  standalone `langchain-mcp-adapters` package. If it misbehaves, call MCP servers with
  the official `mcp` client directly. Pin exact versions either way.
- **LangGraph `interrupt()`** pauses by raising. On resume the whole node reruns from
  its first line, so code before `interrupt()` must be idempotent and the approval
  node must do nothing else. Execution lives in a separate node. Never wrap
  `interrupt()` in a bare `try/except`.
- **Do not trust MCP tool annotations** (`destructive_hint`, `read_only_hint`) for
  safety. Our own risk table in `policies/` decides.
- **Neon** pooled connections do not support `LISTEN/NOTIFY`. The job worker uses the
  direct (unpooled) connection string.

---

## 12. Commands

Available after Phase 9 implementation, from either Git's root or `relay/`:

```
make setup        # install locked Python deps and pre-commit hooks; create .env if absent
make up           # start Postgres and Redis; wait until healthy
make down         # stop local services, preserving Postgres data
make dev          # local API + private MCP servers; in-process runs, no worker/reload yet
make api          # API only, using separately started private MCP servers
make api-smoke    # free scripted HTTP acceptance against make dev on localhost:8000
make check        # ruff + mypy --strict + pytest (fast suite)
make migrate      # apply Alembic migrations to the configured Postgres database
make seed         # create the deterministic template; safe to repeat
make search-setup # download pinned local model and index the reviewed handbook
make test-all     # unit + real-Postgres/MCP tests (migrate, seed and search-setup first)
make mcp SERVER=customers  # private server; also payments or policies, separate terminals
make inspector    # pinned developer UI; requires Node 24.22.1 and npm 11.19.1
make observability-up     # optional independent Langfuse stack; adequate Docker resources required
make observability-check  # export synthetic spans and require server readback
make observability-down   # stop only the optional tracing stack, retaining volumes
make eval CONFIG=gate_hitl TRIALS=4 # scripted human controls; naive/gate preserve comparisons
make eval CONFIG=gate_hitl TRIALS=4 APPROVER=lazy # expose incorrect reviewer decisions
make eval CONFIG=full TRIALS=4 # reader, approvals and sanitized replies
make attack CONFIG=gate_hitl # reader-off fake boundary probes
make attack CONFIG=full     # same 28 cases with reader and sanitizer
```

From `relay/`, `uv run --locked relay chat --as cus_alice --fake` runs the scripted
CLI. Omit `--fake` for the configured paid model; `--thread thr_... --resume`
continues interrupted work. Phase 4's explicit no-gate baseline is local fictional
development/test only, rejects production mode, and does not implement the product
protections in section 7. Preserve that scope until their owning phases; see ADR-0010.

Planned targets, introduced only when their phase needs them:

```
make web          # frontend dev server
make loadtest     # 100 virtual users against FakeLLM
```

Concurrency tests use committed private sandboxes and independent connections;
ordinary integration tests use rollback savepoints. Phase 3's isolated Inspector
uses JavaScript dependencies; product frontend dependencies arrive in Phase 12.
`make model-setup` and `make index-policies` run search setup's individual steps.
The optional Langfuse Compose profile is separate from ordinary `make up`; see
ADR-0011 for pins, credentials and resource constraints. Keep this list accurate.
Phase 5 starts private temporary MCP servers automatically. `TASKS=smoke TRIALS=1`
runs the eight-task fake CI gate. `CONFIG=naive` preserves the diagnostic baseline. `CONFIG=gate` enforces durable
decisions, rechecks writes under the customer lock, and creates tickets for asks/denials.
The CLI accepts `--config gate`; existing threads cannot change configuration.
`CONFIG=gate_hitl` adds durable confirmation, review and verification. `relay confirm`,
`relay approvals` and `relay decide` are trusted local controls; `relay chat --config
gate_hitl --thread thr_... --resume` consumes recorded decisions. Claims/leases remain
Phase 11; production is disabled for all four configurations. Fake reports use `latest-fake.json`, never real
`latest.json`. See ADR-0012 before interpreting task success versus policy compliance.

`relay chat --config full --message 'Review this receipt' --attachment receipt.txt`
accepts bounded UTF-8 text in the trusted local CLI. Raw inputs live in private
`reader_batches`, never full-graph checkpoints; completed batches clear their current
raw documents. Off configurations intentionally preserve exposure for comparisons.
Use `BACKEND=openai` explicitly for paid evals/attacks; `.env` remains private.
Attack reports have separate `latest-attack-fake.json` and `latest-attack.json`
pointers. Finite probes and zero observed violations do not establish general safety.

---

## 13. Repo map

The project paths below are relative to `relay/`. Git's root is its parent,
`TwoPhase/`; `.github/workflows/`, `.pre-commit-config.yaml`, `.gitignore` and a
forwarding `Makefile` live there (ADR-0003).

```
AGENTS.md, CLAUDE.md     instructions for coding agents
README.md                public front page (written in the final phase)
pyproject.toml           Python project: src/, evals/, loadtest/, tests/
src/relay/
  config.py              settings from environment
  db/                    SQLAlchemy models, session, repositories
  domain/                business services: charges, refunds, fees, cards, disputes
  policy/                policy gate, risk table loader, rule checks (pure)
  mcp_servers/           customers, payments, policies (Streamable HTTP)
  agent/                 LangGraph graph, nodes, reader, prompts, state
  approvals/             approval queue: claim, decide, leases, SLAs
  jobs/                  Postgres job queue and worker
  llm/                   model client, rate limiter, pricing, FakeLLM
  api/                   FastAPI app, auth, routes, SSE, rate limits
  observability/         logging, tracing, metrics
alembic/                 migrations
policies/                policies.yaml, risk_table.yaml, handbook/*.md
config/                  models.yaml, pricing.yaml
evals/                   tasks/, attacks/, simulator/, graders/, runner, reports, results/
loadtest/                locustfile, fake OpenAI-compatible server, results/
tests/                   unit/, integration/, concurrency/
frontend/                Vite + React + TypeScript app
docs/                    architecture, phases, policies, evals, design, progress, decisions/
learn/                   beginner guides, one per phase
.github/workflows/       CI and deploy
```

Phase 9 adds expiring demo bearer tokens, Redis admission limits, atomic message/run
intake, exact customer/reviewer HTTP controls and Postgres-backed SSE replay.
`make setup` generates API_SIGNING_KEY privately once. API_BACKEND defaults to fake
even when OPENAI_API_KEY is present; openai is an explicit server-side paid opt-in.
Only full mode is exposed. API intake temporarily stores private text attachments
until durable graph progress returns; failed intake retains them for explicit resume.
The API rejects production mode. Worker dispatch and approval leases remain later
phases; see ADR-0016 and docs/API.md for HTTP contracts and operational limits.
