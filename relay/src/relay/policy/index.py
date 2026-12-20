"""Explicit model setup and atomic indexing of the reviewed handbook corpus."""

import argparse
import asyncio
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import structlog
from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from relay.config import Settings
from relay.db.models import AuditLog, PolicyChunk, Sandbox
from relay.db.session import create_engine, session_factory
from relay.observability.logging import configure_logging
from relay.policy.embeddings import (
    Embedder,
    EmbeddingConfig,
    LocalEmbedder,
    download_model,
    load_embedding_config,
)
from relay.policy.search import POLICY_SCOPE, handbook_chunks, validate_vectors


async def index_handbook(
    factory: async_sessionmaker[AsyncSession],
    directory: Path,
    embedder: Embedder,
    config: EmbeddingConfig,
) -> int:
    """Embed before taking locks, then replace the corpus in one administrative transaction."""
    chunks = handbook_chunks(directory)
    vectors = await embedder.embed([f"{title}\n{content}" for _, _, title, content in chunks])
    validate_vectors(vectors, len(chunks))
    async with factory.begin() as session:
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended('relay:handbook-index',0))")
        )
        root = await session.get(Sandbox, POLICY_SCOPE)
        if root is None:
            session.add(
                Sandbox(
                    sandbox_id=POLICY_SCOPE,
                    label="Reviewed policy handbook",
                    is_template=True,
                    seed_version="handbook-v1",
                    as_of=datetime.now(UTC),
                    expires_at=None,
                )
            )
            await session.flush()
        elif root.seed_version != "handbook-v1" or not root.is_template:
            raise ValueError("Reserved handbook scope has an incompatible purpose")
        await session.execute(delete(PolicyChunk).where(PolicyChunk.sandbox_id == POLICY_SCOPE))
        for (source, position, title, content), vector in zip(chunks, vectors, strict=True):
            session.add(
                PolicyChunk(
                    sandbox_id=POLICY_SCOPE,
                    id=f"pch_{Path(source).stem.replace('-', '_')}_{position}",
                    source=source,
                    position=position,
                    title=title,
                    content=content,
                    model_revision=config.revision,
                    embedding=vector,
                )
            )
        session.add(
            AuditLog(
                sandbox_id=POLICY_SCOPE,
                id=f"aud_{uuid4().hex}",
                actor="system:handbook",
                operation="handbook.index",
                details={"revision": config.revision, "chunks": len(chunks)},
            )
        )
    return len(chunks)


async def main() -> None:
    """Download weights only when requested, or index using an already-local model."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["download", "index"])
    action = parser.parse_args().action
    settings = Settings()
    configure_logging(settings)
    config = load_embedding_config(settings.project_dir)
    if action == "download":
        await download_model(config, settings.embedding_cache_dir)
        structlog.get_logger().info("embedding.ready", revision=config.revision)
        return
    embedder = await LocalEmbedder.load(config, settings.embedding_cache_dir)
    engine = create_engine(settings)
    try:
        count = await index_handbook(
            session_factory(engine), settings.project_dir / "policies/handbook", embedder, config
        )
        structlog.get_logger().info("handbook.indexed", chunks=count, revision=config.revision)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
