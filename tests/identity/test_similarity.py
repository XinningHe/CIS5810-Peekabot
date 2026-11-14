"""Tests for embedding normalization and gallery similarity."""

import unittest

import numpy as np

from peekabot.identity.similarity import (
    cosine_similarity_matrix,
    maximum_gallery_scores,
    normalize_embeddings,
)


class SimilarityTests(unittest.TestCase):
    def test_normalize_rows(self) -> None:
        values = np.asarray(((3, 4), (0, 2)), dtype=np.float32)
        normalized = normalize_embeddings(values)
        np.testing.assert_allclose(
            normalized,
            np.asarray(((0.6, 0.8), (0.0, 1.0)), dtype=np.float32),
        )
        np.testing.assert_allclose(
            np.linalg.norm(normalized, axis=1),
            np.ones(2),
        )

    def test_cosine_similarity_matrix(self) -> None:
        candidates = np.asarray(((1, 0), (0, 1)), dtype=np.float32)
        references = np.asarray(((1, 0), (1, 1)), dtype=np.float32)
        similarities = cosine_similarity_matrix(candidates, references)
        np.testing.assert_allclose(
            similarities,
            np.asarray(
                (
                    (1.0, 1 / np.sqrt(2)),
                    (0.0, 1 / np.sqrt(2)),
                )
            ),
            atol=1e-6,
        )

    def test_maximum_gallery_score(self) -> None:
        candidates = np.asarray(((1, 0), (0, 1)), dtype=np.float32)
        references = np.asarray(((1, 0), (-1, 0)), dtype=np.float32)
        scores = maximum_gallery_scores(candidates, references)
        np.testing.assert_allclose(scores, np.asarray((1.0, 0.0)))

    def test_invalid_embeddings_are_rejected(self) -> None:
        for values in (
            np.asarray((1, 2), dtype=np.float32),
            np.asarray(((0, 0),), dtype=np.float32),
            np.asarray(((np.nan, 1),), dtype=np.float32),
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                normalize_embeddings(values)

    def test_dimensions_must_match(self) -> None:
        with self.assertRaisesRegex(ValueError, "dimensions"):
            cosine_similarity_matrix(
                np.ones((1, 2), dtype=np.float32),
                np.ones((1, 3), dtype=np.float32),
            )

    def test_gallery_must_not_be_empty(self) -> None:
        with self.assertRaisesRegex(ValueError, "gallery"):
            maximum_gallery_scores(
                np.ones((1, 2), dtype=np.float32),
                np.empty((0, 2), dtype=np.float32),
            )


if __name__ == "__main__":
    unittest.main()
