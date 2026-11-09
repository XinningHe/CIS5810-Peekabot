"""Embedding normalization and cosine-similarity helpers."""

from __future__ import annotations

import numpy as np


def normalize_embeddings(embeddings: np.ndarray) -> np.ndarray:
    """Return row-wise L2-normalized float32 embeddings."""

    values = np.asarray(embeddings, dtype=np.float32)
    if values.ndim != 2:
        raise ValueError("embeddings must have shape [N,D]")
    if not np.isfinite(values).all():
        raise ValueError("embeddings must be finite")

    norms = np.linalg.norm(values, axis=1, keepdims=True)
    if np.any(norms == 0):
        raise ValueError("embeddings must have nonzero norm")
    return values / norms


def cosine_similarity_matrix(
    candidates: np.ndarray,
    references: np.ndarray,
) -> np.ndarray:
    """Compare every candidate row with every reference row."""

    candidate_values = normalize_embeddings(candidates)
    reference_values = normalize_embeddings(references)
    if candidate_values.shape[1] != reference_values.shape[1]:
        raise ValueError("candidate and reference dimensions must match")

    similarities = candidate_values @ reference_values.T
    return np.clip(similarities, -1.0, 1.0)


def maximum_gallery_scores(
    candidates: np.ndarray,
    references: np.ndarray,
) -> np.ndarray:
    """Return each candidate's best cosine similarity to the gallery."""

    if len(references) == 0:
        raise ValueError("reference gallery must not be empty")
    return cosine_similarity_matrix(candidates, references).max(axis=1)
