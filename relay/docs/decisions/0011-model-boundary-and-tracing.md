# ADR-0011: Bound model calls and retain payload-free operational traces

**Status:** accepted · **Date:** 2026-12-21

## Decision

Use OpenAI SDK 3.74.1 and the Responses API. The configured cost-conscious model is
`gpt-6.1-terra`, with low reasoning effort, no temperature override, `store=false`,
encrypted reasoning continuation, and no parallel tool calls. The official model
page lists no dated snapshot; this alias is therefore not an immutable model pin.
Model settings and reviewed prices are YAML data, never literals in provider logic.
The first paid conversation remains pending an `OPENAI_API_KEY`.

Requests have a 64,000-byte serialized-input limit, 4,096 output tokens and a
30-second attempt timeout. ManagedLLM owns at most three attempts, exponential
backoff with jitter, bounded Retry-After handling, two in-process concurrency slots
and 60 requests/minute pacing. Cancellation propagates. Authentication errors,
malformed tool output, refusals and incomplete responses do not reach tools.
The distributed limiter belongs to the worker phase.

A turn allows at most eight tool proposals, ten logical model calls, a 25-step
graph recursion limit and 120 seconds of active execution. MCP calls have a
ten-second timeout. Per-turn accounting stops after one dollar of reported usage;
it checks before another model call and before dispatching an over-budget proposal.
This is an observed-usage limit, **not a hard provider billing cap**: the last call
can exceed it, failed requests may have unknown charges, and a crash can repeat a
provider request before its usage checkpoint commits. Manual resumption can also
repeat uncheckpointed work and time. Use a provider-side project budget as well.

Use actual API usage, including cached input, cache writes by lifetime and output
reasoning tokens. Prices are decimal strings; costs are integer nanodollars
(one billion per US dollar). Business money remains integer cents. FakeLLM reports
zero provider spend. The configured standard short-context rates are $1 input,
$0.05 cached input and $5 output per million tokens, with separate $1.25/$2.50
cache-write rates. The input bound stays below the model's long-context price tier.

Trace using Langfuse SDK 5.3.0. Each run, node, logical model request, individual
attempt and tool call has a span. Run IDs deterministically select trace IDs so
resumption correlates with earlier steps. Metadata includes thread/run/sandbox
IDs, status, durations and known usage/cost. No prompts, arguments, tool results,
model text or exception messages are exported. Missing usage is null, never a
claimed zero bill. Langfuse's display API receives USD floats; the ledger stays
integer. Mode-0600 JSONL files under `.cache/traces` work without a tracing server.
Checkpoint history still contains conversation/tool data, separately from traces.

## Optional local server

Implement ADR-0004 using a separate Compose file and `observability` profile.
Pin Langfuse web/worker 4.101.0, ClickHouse 26.3.62.3, Postgres 17.12, Redis 7.4.12,
and MinIO by immutable multi-platform image digest. MinIO's upstream moving tag is
safe here only because the digest fixes its contents. The inference gateway from
upstream's seven-service example is omitted: Relay calls OpenAI directly and the
server's optional AI features are disabled. All six tracing services have their
own volumes/network, separate from Relay's application database.

Generate credentials once into ignored `.env.observability` with mode 0600,
including the complete internal database URL derived from its Postgres password.
Headless initialization creates the local organization, project and login. Only
web 53000 and object storage 59000 publish loopback ports. `make down` and
`make observability-down` manage their separate stacks and preserve volumes.
Never print rendered Compose configuration or bootstrap logs containing secrets.

The local Mac has 8 GiB physical RAM, 4 GiB allocated to Docker and about 6.4 GiB
free disk at inspection. Upstream recommends 16 GiB RAM and 100 GiB disk. Keep
the optional stack off here and verify ingestion/readback in its own Linux CI job.
The SDK exporter contract also runs in normal unit tests. A passing API readback
does not replace the required UI screenshot, currently blocked by browser access.

## Sources

- [OpenAI function calling](https://developers.openai.com/api/docs/guides/function-calling)
- [Terra model and pricing](https://developers.openai.com/api/docs/models/gpt-6.1-terra)
- [Langfuse Compose requirements](https://langfuse.com/self-hosting/deployment/docker-compose)
- [Headless initialization](https://langfuse.com/self-hosting/administration/headless-initialization)
- [SDK instrumentation](https://langfuse.com/docs/observability/sdk/instrumentation)
