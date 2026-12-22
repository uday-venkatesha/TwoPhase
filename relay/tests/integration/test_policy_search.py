"""Verify both ranking branches and atomic corpus replacement in real PostgreSQL."""

from pathlib import Path

import pytest
from sqlalchemy import func, select, update

from relay.db.models import AuditLog, PolicyChunk
from relay.policy.embeddings import load_embedding_config
from relay.policy.index import index_handbook
from relay.policy.search import POLICY_SCOPE, PolicySearch

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]
PROJECT = Path(__file__).resolve().parents[2]


class KnownVectors:
    """Make lexical and semantic rankings deliberately disagree, without any network access."""

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Place apple last semantically, and use the positive first axis for the query."""
        return [
            [-1.0, 0.0] + [0.0] * 382
            if text.startswith("Apple\n")
            else [0.0, 1.0] + [0.0] * 382
            if text.startswith("Third\n")
            else [1.0, 0.0] + [0.0] * 382
            for text in texts
        ]


async def test_index_replacement_fuses_both_branches_and_audits(db_factory, tmp_path: Path) -> None:
    """Exact SQL ranks produce the hand-calculated RRF scores, with stable repeat indexing."""
    for name, body in {
        "apple": "# Apple\n\nAn apple handbook passage.",
        "second": "# Second\n\nA semantically close passage.",
        "third": "# Third\n\nAnother passage.",
    }.items():
        (tmp_path / f"{name}.md").write_text(body)
    config = load_embedding_config(PROJECT)
    async with db_factory() as session:
        previous_audits = await session.scalar(
            select(func.count()).select_from(AuditLog).where(AuditLog.sandbox_id == POLICY_SCOPE)
        )
    for _ in range(2):
        assert await index_handbook(db_factory, tmp_path, KnownVectors(), config) == 3
    result = await PolicySearch(db_factory, KnownVectors(), config.revision).search("apple")
    assert [hit.source for hit in result.hits] == ["apple.md", "second.md", "third.md"]
    assert [hit.score for hit in result.hits] == pytest.approx([1 / 61 + 1 / 63, 1 / 61, 1 / 62])
    async with db_factory() as session:
        assert (
            await session.scalar(
                select(func.count())
                .select_from(PolicyChunk)
                .where(PolicyChunk.sandbox_id == POLICY_SCOPE)
            )
            == 3
        )
        assert (
            await session.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.sandbox_id == POLICY_SCOPE)
            )
            == previous_audits + 2
        )


async def test_search_ignores_visitor_scope_and_rejects_stale_index(domain) -> None:
    """Even an exact matching visitor passage cannot join the reviewed search corpus."""
    runtime, scope = domain
    config = load_embedding_config(PROJECT)
    async with runtime.factory.begin() as session:
        session.add(
            PolicyChunk(
                sandbox_id=scope.sandbox_id,
                id="pch_foreign",
                source="forged.md",
                position=1,
                title="late fee",
                content="Invented visitor policy",
                model_revision=config.revision,
                embedding=[1.0] + [0.0] * 383,
            )
        )
    result = await PolicySearch(runtime.factory, KnownVectors(), config.revision).search("late fee")
    assert result.hits and all(hit.source != "forged.md" for hit in result.hits)
    async with runtime.factory.begin() as session:
        await session.execute(
            update(PolicyChunk)
            .where(PolicyChunk.sandbox_id == POLICY_SCOPE)
            .values(model_revision="0" * 40)
        )
    with pytest.raises(ValueError, match="missing or stale"):
        await PolicySearch(runtime.factory, KnownVectors(), config.revision).search("late fee")


async def test_invalid_reindex_preserves_previous_corpus(db_factory) -> None:
    """Embedding failure cannot delete a usable index or record a successful rebuild."""

    class InvalidVectors:
        async def embed(self, texts):
            return [[0.0] * 384 for _ in texts]

    async def snapshot():
        async with db_factory() as session:
            chunks = list(
                await session.execute(
                    select(PolicyChunk.id, PolicyChunk.content)
                    .where(PolicyChunk.sandbox_id == POLICY_SCOPE)
                    .order_by(PolicyChunk.id)
                )
            )
            audits = await session.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.sandbox_id == POLICY_SCOPE)
            )
            return chunks, audits

    before = await snapshot()
    assert before[0]
    with pytest.raises(ValueError, match="384-vector"):
        await index_handbook(
            db_factory,
            PROJECT / "policies/handbook",
            InvalidVectors(),
            load_embedding_config(PROJECT),
        )
    assert await snapshot() == before
