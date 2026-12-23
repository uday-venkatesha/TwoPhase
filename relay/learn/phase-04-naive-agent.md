# Phase 04: A naive agent that remembers

Changed in Phase 6: the optional `gate` configuration adds durable checks and real
handoff tickets. The historical naive examples below retain their original behavior;
see [the Phase 6 guide](phase-06-policy-gate.md) for the new mode.

## The short version

You can now talk to a local assistant about Alice's fictional duplicate charge.
It chooses tools, saves its place, and can continue after its process stops.
A free scripted conversation works, while the paid conversation and required browser screenshots remain unverified.

## The big idea

Imagine a receptionist with a checklist and a notebook. The receptionist decides
which desk to contact, writes that choice down, calls the desk, and records its
answer. Here, the language model is the receptionist, the tools are the desks,
and Postgres holds the notebook. The notebook belongs to one conversation, called
a **thread**, inside its own copy of the fictional bank.

An **LLM API call** sends conversation context to a language model service. A
response can contain words for the customer or a **tool call**: a proposed operation
name and arguments. It does not directly change the database. Our execution step
sends that proposal to the private MCP server built in Phase 3. The same interface
also accepts FakeLLM, which returns a fixed script instead of contacting OpenAI.

The script is useful for checking plumbing without spending money. It does not
understand the user: even a negative second reply follows the predefined refund
script. That is why the fake's successful test is not evidence of model quality
or authorization. The real model client is implemented, but no API key was present
for its paid acceptance conversation.

This phase deliberately builds the naive baseline requested in the phase plan.
It has no policy gate, structured confirmation or quarantined reader. The prompt
asks for conversational confirmation, but words in a prompt do not enforce a
rule. Production mode is rejected; all data is fictional and each new thread
gets an isolated sandbox. `--as cus_alice` selects a local persona, not a signed-in
customer. The later protected product must enforce those missing rules in code.

## Where this fits

```mermaid
flowchart LR
    CLI[Local chat] --> Agent[Agent node: propose]
    Agent --> Execute[Execute node: call tool]
    Execute --> MCP[Private MCP servers]
    MCP --> Bank[Domain services and Postgres]
    Execute --> Agent
    Agent -. save .-> Checkpoints[Postgres checkpoints]
    Execute -. save .-> Checkpoints
    Agent -. record .-> Trace[Local JSONL and optional Langfuse]
    Execute -. record .-> Trace
```

A **graph** is a connected set of steps; each step is a **node**. This graph has
only two nodes. The agent either answers or proposes tools. Execution returns
tool results, then the agent decides what follows. Finite model/tool counts and
deadlines stop an endless loop.

## What we built

Paths are relative to `relay/` unless they start with `../`. Grouped filenames
share the first file’s directory.

| Files | What they do |
|---|---|
| `src/relay/llm/types.py`, `config.py`, `client.py` | Validate requests, load bounds/prices, and manage real or scripted calls. |
| `config/models.yaml`, `pricing.yaml`, `agent-prompt.txt` | Select model settings, reviewed prices and baseline instructions. |
| `src/relay/agent/state.py`, `graph.py` | Store conversation state and connect proposal/execution steps. |
| `src/relay/agent/tools.py` | Discover MCP tools, hide identity arguments and inject trusted context. |
| `src/relay/agent/threads.py`, `runner.py`, `cli.py` | Own threads, coordinate restartable runs and expose terminal chat. |
| `src/relay/db/models.py` | Add the thread ownership row and supporting constraints. |
| `alembic/versions/0004_persist_agent_thread_ownership_and_.py` | Create thread and checkpoint storage through the migration system. |
| `src/relay/config.py`, `observability/logging.py` | Load optional provider settings and redact their secrets. |
| `src/relay/observability/tracing.py`, `setup.py`, `smoke.py` | Record spans, generate local credentials and verify server readback. |
| `docker-compose.observability.yml`, `.env.example` | Define the optional isolated tracing services and document settings. |
| `Makefile`, `../Makefile`, `../.github/workflows/ci.yml` | Expose tracing commands and run normal plus tracing CI checks. |
| `pyproject.toml`, `uv.lock` | Pin dependencies and register the `relay` command. |
| `tests/unit/test_llm.py`, `test_agent_contracts.py`, `test_agent_limits.py` | Check provider requests, billing, retries, traces, identity and loop bounds. |
| `tests/unit/test_config.py`, `test_logging.py` | Check blank settings and secret redaction. |
| `tests/concurrency/test_agent_recovery.py` | Verify real HTTP tools, CLI restarts and recovery after a committed refund. |
| `AGENTS.md`, `README.md`, `docs/ARCHITECTURE.md`, `docs/PROGRESS.md` | Keep commands, implemented scope and remaining gaps accurate. |
| `docs/decisions/0010-naive-agent-and-recovery.md`, `0011-model-boundary-and-tracing.md` | Explain durability, model limits and the optional trace stack. |
| `docs/verification/phase-04.md`, `phase-04-trace.jsonl` | Preserve actual verification evidence without credentials or chat payloads. |
| This guide, `learn/README.md`, `glossary.md`, and `phase-00` through `phase-03` guides | Teach the new pieces and distinguish earlier output from current behavior. |

## The important code, line by line

These excerpts show the boundaries; they are not standalone programs.

```python
# src/relay/agent/tools.py: execution owns identity.
if HIDDEN_FIELDS.intersection(call.arguments):  # Detect model-supplied identity or retry keys.
    return {"error": "trusted_context_argument_forbidden"}  # Refuse the proposal.
arguments = dict(call.arguments)  # Copy only the proposed business arguments.
properties = self._internal[call.name]["properties"]  # Read the private server's full contract.
assert isinstance(properties, dict)  # Check the expected schema shape.
for name, value in scope.model_dump().items():  # Get identity from the trusted thread.
    if name in properties:  # Supply only context this operation needs.
        arguments[name] = value  # Never take this value from conversation text.
if "idempotency_key" in properties:  # Writes require a stable request identity.
    arguments["idempotency_key"] = retry_key  # Replays carry the previously saved key.
```

```python
# src/relay/agent/graph.py: save these proposals before execution starts.
pending = [  # Build a persistent list of the proposed calls.
    {  # Keep the proposal together with its caller-owned retry key.
        "call": call.model_dump(),  # Store validated, JSON-compatible arguments.
        "retry_key": f"{state.thread_id}:{state.run_id}:{state.model_index}:{index}",  # Stable across replay.
    }  # Finish one pending item.
    for index, call in enumerate(reply.calls)  # Give each proposal its own ordinal.
]  # The node returns this list for synchronous checkpoint storage.
```

```python
# src/relay/agent/runner.py: pending work resumes before new chat begins.
if snapshot.next:  # The saved graph still has a step to finish.
    if message is not None:  # A new turn must not erase unfinished work.
        raise ValueError("Thread has pending work; use --resume before adding a message")  # Explain recovery.
    assert previous is not None  # A pending graph must have saved state.
    state, graph_input = previous, None  # None tells LangGraph to continue its saved work.
```

## Save points and receipts

A **checkpoint** is like a video-game save point: it stores both position and
state. The proposal checkpoint finishes before a tool request leaves the process.
If a refund commits but the next checkpoint does not, execution may run again.
Phase 2's durable receipt recognizes the same retry key and returns the original
refund. Saving a conversation alone would not prevent double refunds.

A Postgres **advisory lock** is a reserved meeting room: cooperating processes
must claim it before using this thread. The connection owns the lock, so killing
the process releases it. Tests actually kill processes and inspect the database;
one refund and one audit remain after recovery. Model requests can still repeat
after a crash, because the external provider is outside that database transaction.

## Reading the bill and the trace

Think of provider usage as a utility meter. **Tokens** are the meter's units,
which are pieces of input/output rather than whole words. The client uses returned
counts, charges cached input at its configured rate, and stores costs as integer
**nanodollars**. One billion nanodollars is one US dollar. Fake calls cost zero;
failed calls without reported usage have unknown charges. The one-dollar stop
uses reported usage and can be exceeded by the last call. It is not a hard billing cap.

A **trace** is a parcel's tracking history. A **span** records one step, its parent,
duration and status. Each retry gets its own span. Local JSONL files hold one
record per line; optional Langfuse export provides a visual tree. Neither contains
chat text, tool arguments/results or exception messages. Conversation checkpoints
do contain the conversation, so those remain private application data.

## Try it yourself

After `make setup`, `make up`, `make migrate`, `make seed`, and `make search-setup`,
start the three servers in separate terminals:

```sh
make mcp SERVER=customers  # Start the customer tool server.
make mcp SERVER=payments  # Start the payments tool server.
make mcp SERVER=policies  # Start the handbook tool server.
# In a fourth terminal, from relay/:
uv run --locked relay chat --as cus_alice --fake  # Start a free fixed script.
```

Enter the duplicate-charge question, then confirm. Actual CLI output, trimmed:

```text
I found two $240 Corner Cafe charges. Would you like me to refund the duplicate?
Your $240 duplicate-charge refund was recorded. Refunds usually arrive in 3–5 business days.
```

The printed thread/run identifiers change each run. Save the thread identifier,
exit, and reopen it with `--thread thr_...`; use `--resume` for interrupted work.
The [README](../README.md) covers optional Langfuse startup and local login.

Actual `make check` and `make test-all` output, trimmed; durations vary:

```text
All checks passed!
91 files already formatted
Success: no issues found in 59 source files
123 passed in 3.09s
186 passed in 35.03s
```

See [saved verification](../docs/verification/phase-04.md) for the clean checkout,
Linux CI, migration round trip, crash tests and outstanding acceptance items.

## What could go wrong

| Observed error or limitation | Meaning and resolution |
|---|---|
| `Set OPENAI_API_KEY in relay/.env, or use --fake for the free scripted demo` | The real client needs a privately configured key; paid acceptance remains pending. |
| `Thread has pending work; use --resume before adding a message` | Finish the interrupted node before starting another turn. |
| `This thread is already running in another process` | Another connection holds the thread lock; let it finish. |
| `No browser is available` | The connected browser cannot provide the required screenshots; API tests do not replace them. |
| `container relay-observability-lf-worker-1 is unhealthy` | Docker's hostname made the server bind away from loopback; explicitly binding all container interfaces makes the health probe reachable. Host ports still bind only to local addresses. |
| `CERTIFICATE_VERIFY_FAILED` during package metadata inspection | System Python lacked the needed CA certificates; using the environment's certifi bundle fixed verification without disabling TLS. |

## New words

**Backoff** means waiting between retries; **jitter** adds a small random delay.
An **exporter** sends spans to a service. **Headless initialization** creates local
accounts from settings without browser clicks. See the [glossary](glossary.md).

## How this connects

Phase 3 supplied private callable tools. This phase connects proposals, execution,
durable conversation state and operational evidence. Phase 5 will evaluate final
database outcomes across tasks and trials; it has not started. Scripted plumbing
tests and a healthy tracing service do not supply those future quality metrics.

## Check yourself

1. Why hide customer IDs if the prompt already tells the model to be careful?
<details><summary>Answer</summary>Identity must come from trusted application state. A prompt cannot prevent invented or copied IDs from reaching a tool.</details>

2. Why can a refund safely run again after a crash?
<details><summary>Answer</summary>The proposal and retry key were saved first. The database receipt returns the original result under that same key.</details>

3. Does a zero-cost fake conversation prove the real model will behave correctly?
<details><summary>Answer</summary>No. It proves the scripted path works through the infrastructure. Real-model acceptance and later evaluations are separate.</details>
