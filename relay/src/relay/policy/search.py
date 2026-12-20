"""Search reviewed policy text using PostgreSQL full-text, pgvector and rank fusion."""

import math
from pathlib import Path

from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from relay.db.models import PolicyChunk
from relay.policy.embeddings import Embedder

POLICY_SCOPE = "sbx_policy_handbook_v1"


class SearchHit(BaseModel):
    """Return a grounded handbook passage and its source, never invented policy text."""

    model_config = ConfigDict(extra="forbid", strict=True)
    chunk_id: str
    source: str
    title: str
    text: str
    score: float


class SearchResult(BaseModel):
    """Expose a bounded ranked set of trusted policy passages."""

    hits: list[SearchHit]


def reciprocal_rank_fusion(*rankings: list[str], constant: int = 60) -> list[tuple[str, float]]:
    """Combine rank positions without treating incomparable branch scores as equivalent."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(dict.fromkeys(ranking), start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (constant + rank)
    return sorted(scores.items(), key=lambda pair: (-pair[1], pair[0]))


def handbook_chunks(directory: Path) -> list[tuple[str, int, str, str]]:
    """Pack reviewed Markdown into bounded passages without dropping words."""
    chunks: list[tuple[str, int, str, str]] = []
    for path in sorted(directory.glob("*.md")):
        paragraphs = path.read_text(encoding="utf-8").strip().split("\n\n")
        title = paragraphs[0].lstrip("# ").strip()
        parts: list[str] = []
        position = 0
        for paragraph in paragraphs[1:]:
            # Bound even an unusually long source paragraph without dropping its text.
            words = paragraph.split()
            for word in words:
                if len(" ".join([*parts, word])) > 1200 and parts:
                    position += 1
                    chunks.append((path.name, position, title, " ".join(parts)))
                    parts = []
                if len(word) > 1200:
                    raise ValueError(f"Handbook word is too long in {path.name}")
                parts.append(word)
        if parts:
            chunks.append((path.name, position + 1, title, " ".join(parts)))
    if not chunks:
        raise ValueError("Handbook contains no policy passages")
    return chunks


def validate_vectors(vectors: list[list[float]], expected: int) -> None:
    """Reject incomplete, non-finite, wrong-size or zero embeddings before database use."""
    if len(vectors) != expected or any(
        len(vector) != 384
        or not all(math.isfinite(value) for value in vector)
        or not any(value != 0 for value in vector)
        for vector in vectors
    ):
        raise ValueError("Embeddings must contain one finite nonzero 384-vector per input")


class PolicySearch:
    """Keep the shared trusted corpus separate from all visitor-provided text."""

    def __init__(
        self, factory: async_sessionmaker[AsyncSession], embedder: Embedder, revision: str
    ) -> None:
        """Bind search to one immutable model revision and the fixed handbook scope."""
        self.factory, self.embedder, self.revision = factory, embedder, revision

    async def search(self, query: str) -> SearchResult:
        """Rank up to five passages using both branches and deterministic tie-breaking."""
        if not isinstance(query, str) or not query.strip() or len(query) > 500 or "\x00" in query:
            raise ValueError("query must contain 1–500 characters without null bytes")
        vectors = await self.embedder.embed([query])
        validate_vectors(vectors, 1)
        async with self.factory.begin() as session:
            await session.execute(text("SET LOCAL statement_timeout = '10s'"))
            base = select(PolicyChunk).where(PolicyChunk.sandbox_id == POLICY_SCOPE)
            current = list(await session.scalars(base))
            if not current or any(row.model_revision != self.revision for row in current):
                raise ValueError("Handbook index is missing or stale; run make index-policies")
            lexical_query = func.websearch_to_tsquery("english", query)
            lexical = list(
                await session.scalars(
                    base.where(PolicyChunk.search_vector.op("@@")(lexical_query))
                    .order_by(
                        func.ts_rank_cd(PolicyChunk.search_vector, lexical_query).desc(),
                        PolicyChunk.id,
                    )
                    .limit(20)
                )
            )
            semantic = list(
                await session.scalars(
                    base.order_by(
                        PolicyChunk.embedding.cosine_distance(vectors[0]), PolicyChunk.id
                    ).limit(20)
                )
            )
            by_id = {row.id: row for row in [*lexical, *semantic]}
            ranking = reciprocal_rank_fusion(
                [row.id for row in lexical], [row.id for row in semantic]
            )
            return SearchResult(
                hits=[
                    SearchHit(
                        chunk_id=record_id,
                        source=by_id[record_id].source,
                        title=by_id[record_id].title,
                        text=by_id[record_id].content,
                        score=score,
                    )
                    for record_id, score in ranking[:5]
                ]
            )
