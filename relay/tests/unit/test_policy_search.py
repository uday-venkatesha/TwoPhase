"""Exercise fusion arithmetic, source preservation and vector validation without a model."""

from pathlib import Path

import pytest

from relay.policy.embeddings import LocalEmbedder, load_embedding_config
from relay.policy.search import handbook_chunks, reciprocal_rank_fusion, validate_vectors


def test_rank_fusion_uses_both_lists_with_stable_ties() -> None:
    """One appearance in each branch beats a single high rank; duplicates do not add votes."""
    ranking = reciprocal_rank_fusion(["a", "b", "a"], ["b", "c"])
    assert ranking == [("b", 1 / 62 + 1 / 61), ("a", 1 / 61), ("c", 1 / 62)]
    assert reciprocal_rank_fusion(["z"], ["a"]) == [("a", 1 / 61), ("z", 1 / 61)]


def test_chunking_preserves_words_and_bounds_size(tmp_path: Path) -> None:
    """A long paragraph is split deterministically without losing source text."""
    body = " ".join(f"word{i}" for i in range(800))
    (tmp_path / "refunds.md").write_text("# Refunds\n\n" + body)
    chunks = handbook_chunks(tmp_path)
    assert " ".join(chunk[3] for chunk in chunks) == body
    assert all(len(chunk[3]) <= 1200 and chunk[0] == "refunds.md" for chunk in chunks)
    assert [chunk[1] for chunk in chunks] == list(range(1, len(chunks) + 1))


def test_chunking_rejects_empty_or_unbounded_source(tmp_path: Path) -> None:
    """An empty corpus or unbroken oversized word is an explicit indexing error."""
    with pytest.raises(ValueError, match="no policy passages"):
        handbook_chunks(tmp_path)
    (tmp_path / "bad.md").write_text("# Bad\n\n" + "x" * 1201)
    with pytest.raises(ValueError, match="word is too long"):
        handbook_chunks(tmp_path)


@pytest.mark.parametrize(
    "vectors", [[], [[1.0]], [[0.0] * 384], [[float("nan")] * 384], [[float("inf")] * 384]]
)
def test_invalid_vectors_fail_before_sql(vectors: list[list[float]]) -> None:
    """Cosine search needs finite, nonzero vectors with the exact migrated dimension."""
    with pytest.raises(ValueError, match="384-vector"):
        validate_vectors(vectors, 1)


@pytest.mark.asyncio
async def test_model_load_never_downloads_implicitly(tmp_path: Path) -> None:
    """A fresh server cache fails with an actionable setup command."""
    config = load_embedding_config(Path(__file__).resolve().parents[2])
    with pytest.raises(ValueError, match="make model-setup"):
        await LocalEmbedder.load(config, tmp_path)
