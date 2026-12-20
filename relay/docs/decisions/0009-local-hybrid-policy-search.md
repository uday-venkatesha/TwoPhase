# ADR-0009: Pinned local hybrid handbook search

Status: accepted. Date: 2026-12-20.

## Context

Phase 3 requires full-text and vector retrieval. There are five reviewed handbook
pages, no chat-model integration, and no paid provider credentials are needed yet.
Keyword matching and semantic similarity have incompatible raw scoring scales.

## Decision

Use PostgreSQL's English full-text search and pgvector cosine distance. The
`policy_chunks` migration stores source, position, title, content, model revision,
a 384-dimensional vector and a generated `tsvector` with a GIN index. Pack body
words into passages of at most 1,200 characters. Stable source-position IDs and
deterministic tie ordering make the tiny corpus easy to inspect.

Use FastEmbed 0.10.0, pgvector's Python adapter 0.5.1 and huggingface-hub 2.8.0.
`config/embeddings.yaml` pins MiniLM's ONNX repository to
`d13954661f83248295ba75c1ed411eef3b7b936e`, with six explicitly listed files.
The reviewed repository is `Qdrant/all-MiniLM-L6-v2-onnx` (Apache-2.0).
Download during `make model-setup` only; serving loads cached files or fails with
a setup instruction. CPU inference runs on a thread, using two ONNX threads and a
lock that remains held even if the caller's twenty-second wait times out. A timed
out wait cannot terminate inference already running in a native thread.

Store the shared trusted corpus in reserved scope `sbx_policy_handbook_v1`; queries
never accept a caller-supplied search scope. It is an administrative template root,
not a customer sandbox. Visitor cloning copies business rows only. Indexing computes
and validates vectors before taking the administrative transaction lock, replaces
the corpus atomically, and writes one audit event for each successful rebuild.
Rebuilding deliberately records a new administrative action while keeping passage
IDs and content stable. A failed rebuild preserves the previous corpus.

Fetch up to twenty results per branch. Reciprocal Rank Fusion adds
`1 / (60 + rank)` per branch, starting at rank one, and returns the top five. Exact
vector scanning is adequate for five passages; no approximate vector index or
external vector database is needed. Scores measure ranking evidence, not truth or
policy approval. Vector floats never represent money.

## Consequences and validation

Setup needs a free network download of roughly 86 MiB of weights and local disk
space. After setup, inference needs no provider API or API key. Rebuild after
handbook changes; the server rejects indexes using a different model revision.
Changing dimensions needs a migration. This embedding path is distinct from the
future `relay.llm` chat-model path and is not a customer-response model.

Known-vector tests make lexical and semantic order disagree, then check the exact
fused scores in real Postgres. Other tests cover visitor-scope exclusion, stale
revisions, invalid vectors and failed rebuild preservation. A real-model MCP call
and Inspector call both rank `late-fees.md` first for `late fee`. These are functional
checks, not retrieval-quality benchmarks; no accuracy percentage is claimed.

References: [FastEmbed](https://github.com/qdrant/fastembed),
[pinned model](https://huggingface.co/Qdrant/all-MiniLM-L6-v2-onnx/tree/d13954661f83248295ba75c1ed411eef3b7b936e).
