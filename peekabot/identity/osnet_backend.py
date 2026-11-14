"""Torchreid OSNet embedding backend."""

from __future__ import annotations

from collections.abc import Callable, Sequence
import hashlib
from pathlib import Path
from typing import Any

import numpy as np


ExtractorFactory = Callable[..., Any]


class TorchreidOSNetBackend:
    """Extract body-appearance features with a local OSNet checkpoint."""

    def __init__(
        self,
        model_path: str | Path,
        model_id: str = "osnet_x0_25",
        device: str = "auto",
        batch_size: int = 8,
        extractor_factory: ExtractorFactory | None = None,
    ) -> None:
        checkpoint = Path(model_path)
        if not checkpoint.is_file():
            raise FileNotFoundError(f"OSNet checkpoint not found: {checkpoint}")

        self._model_id = model_id
        self._resolved_device = _resolve_device(device)
        self._batch_size = batch_size
        self._checkpoint_sha256 = _sha256(checkpoint)
        self._closed = False

        if extractor_factory is None:
            try:
                from torchreid.utils import FeatureExtractor
            except ImportError as exc:
                raise RuntimeError(
                    "torchreid is required for the OSNet identity backend"
                ) from exc
            extractor_factory = FeatureExtractor

        self._extractor = extractor_factory(
            model_name=model_id,
            model_path=str(checkpoint),
            image_size=(256, 128),
            device=self._resolved_device,
            verbose=False,
        )
        model = getattr(self._extractor, "model", None)
        self._embedding_dimension = int(getattr(model, "feature_dim", 512))

    @property
    def model_id(self) -> str:
        return self._model_id

    @property
    def resolved_device(self) -> str:
        return self._resolved_device

    @property
    def embedding_dimension(self) -> int:
        return self._embedding_dimension

    @property
    def checkpoint_sha256(self) -> str:
        return self._checkpoint_sha256

    def warmup(self) -> None:
        self._ensure_open()
        sample = np.zeros((256, 128, 3), dtype=np.uint8)
        self.embed((sample,))

    def embed(self, rgb_crops: Sequence[np.ndarray]) -> np.ndarray:
        self._ensure_open()
        if not rgb_crops:
            return np.empty((0, self.embedding_dimension), dtype=np.float32)

        batches: list[np.ndarray] = []
        for start in range(0, len(rgb_crops), self._batch_size):
            features = self._extractor(
                list(rgb_crops[start : start + self._batch_size])
            )
            if hasattr(features, "detach"):
                features = features.detach().cpu().numpy()
            batches.append(np.asarray(features, dtype=np.float32))
        return np.concatenate(batches, axis=0)

    def close(self) -> None:
        if self._closed:
            return
        self._extractor = None
        self._closed = True

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("identity backend is closed")


def _resolve_device(requested: str) -> str:
    normalized = requested.strip().lower()
    if normalized == "cpu":
        return "cpu"
    import torch

    if normalized == "auto":
        if torch.backends.mps.is_available():
            return "mps"
        if torch.cuda.is_available():
            return "cuda:0"
        return "cpu"
    if normalized == "mps" and not torch.backends.mps.is_available():
        raise RuntimeError("requested MPS device is unavailable")
    if normalized.startswith("cuda") and not torch.cuda.is_available():
        raise RuntimeError(f"requested CUDA device is unavailable: {requested}")
    return requested


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
