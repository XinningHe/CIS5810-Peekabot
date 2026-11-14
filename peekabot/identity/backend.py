"""Embedding backend contract and deterministic test implementation."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Protocol, runtime_checkable

import numpy as np


EmbeddingFunction = Callable[[np.ndarray], np.ndarray]


@runtime_checkable
class IdentityBackend(Protocol):
    @property
    def model_id(self) -> str: ...

    @property
    def resolved_device(self) -> str: ...

    @property
    def embedding_dimension(self) -> int: ...

    def warmup(self) -> None: ...

    def embed(self, rgb_crops: Sequence[np.ndarray]) -> np.ndarray: ...

    def close(self) -> None: ...


class FakeIdentityBackend:
    """Create predictable embeddings without loading a ReID model."""

    def __init__(
        self,
        embedding_function: EmbeddingFunction | None = None,
        embedding_dimension: int = 3,
        model_id: str = "fake-mean-rgb",
    ) -> None:
        self._embedding_function = embedding_function or _mean_rgb_embedding
        self._embedding_dimension = embedding_dimension
        self._model_id = model_id
        self._closed = False

    @property
    def model_id(self) -> str:
        return self._model_id

    @property
    def resolved_device(self) -> str:
        return "cpu"

    @property
    def embedding_dimension(self) -> int:
        return self._embedding_dimension

    def warmup(self) -> None:
        self._ensure_open()

    def embed(self, rgb_crops: Sequence[np.ndarray]) -> np.ndarray:
        self._ensure_open()
        if not rgb_crops:
            return np.empty((0, self.embedding_dimension), dtype=np.float32)

        rows = [
            np.asarray(self._embedding_function(crop), dtype=np.float32)
            for crop in rgb_crops
        ]
        embeddings = np.stack(rows)
        if embeddings.shape != (len(rgb_crops), self.embedding_dimension):
            raise ValueError(
                f"fake backend expected embeddings with dimension {self.embedding_dimension}"
            )
        return embeddings

    def close(self) -> None:
        self._closed = True

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("identity backend is closed")


def _mean_rgb_embedding(rgb_crop: np.ndarray) -> np.ndarray:
    """Simple color descriptor for tests; not a production identity model."""

    return rgb_crop.reshape(-1, 3).mean(axis=0) / 255.0
