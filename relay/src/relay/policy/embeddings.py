"""Pinned local semantic embeddings; serving never downloads model weights."""

import asyncio
from pathlib import Path
from threading import Lock
from typing import Annotated, Literal, Protocol

import yaml
from fastembed import TextEmbedding
from huggingface_hub import snapshot_download
from pydantic import BaseModel, ConfigDict, Field


class EmbeddingConfig(BaseModel):
    """Pin the model snapshot and dimension used by the database migration."""

    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: Literal[1]
    model_name: Literal["sentence-transformers/all-MiniLM-L6-v2"]
    repository: Literal["Qdrant/all-MiniLM-L6-v2-onnx"]
    revision: Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]
    dimensions: Literal[384]
    files: list[
        Literal[
            "config.json",
            "model.onnx",
            "special_tokens_map.json",
            "tokenizer.json",
            "tokenizer_config.json",
            "vocab.txt",
        ]
    ]


def load_embedding_config(project_dir: Path) -> EmbeddingConfig:
    """Load the reviewed model manifest, separate from future chat-model settings."""
    return EmbeddingConfig.model_validate(
        yaml.safe_load((project_dir / "config/embeddings.yaml").read_text(encoding="utf-8"))
    )


class Embedder(Protocol):
    """Allow isolated ranking tests to supply vectors without downloading a model."""

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Return one 384-dimensional vector per text."""
        ...


async def download_model(config: EmbeddingConfig, cache_dir: Path) -> Path:
    """Download only the immutable reviewed snapshot during explicit setup."""
    target = cache_dir / config.revision

    def download() -> None:
        snapshot_download(
            repo_id=config.repository,
            revision=config.revision,
            local_dir=str(target),
            allow_patterns=list(config.files),
        )

    await asyncio.to_thread(download)
    return target


class LocalEmbedder:
    """Run the pinned ONNX model on a worker thread, serializing shared tokenizer access."""

    def __init__(self, model: TextEmbedding) -> None:
        """Keep one model per policy-server process, never one per request."""
        self._model = model
        self._lock = Lock()

    @classmethod
    async def load(cls, config: EmbeddingConfig, cache_dir: Path) -> "LocalEmbedder":
        """Fail clearly when explicit model setup has not been run."""
        target = cache_dir / config.revision
        if (
            any(not (target / name).is_file() for name in config.files)
            or not (target / "model.onnx").is_file()
        ):
            raise ValueError("Local embedding model is missing; run make model-setup")
        model = await asyncio.to_thread(
            TextEmbedding,
            model_name=config.model_name,
            specific_model_path=str(target),
            local_files_only=True,
            threads=2,
            providers=["CPUExecutionProvider"],
        )
        return cls(model)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Perform CPU inference off the event loop with a bounded serving wait."""

        def compute() -> list[list[float]]:
            # A timed-out await cannot stop a thread; retain the lock until inference ends.
            with self._lock:
                return [[float(value) for value in vector] for vector in self._model.embed(texts)]

        async with asyncio.timeout(20):
            return await asyncio.to_thread(compute)
