"""OSNet adapter tests that do not require torchreid or model downloads."""

import hashlib
import tempfile
import unittest

import numpy as np

from peekabot.identity.osnet_backend import TorchreidOSNetBackend


class RecordingExtractor:
    init_kwargs: dict[str, object] = {}
    batch_sizes: list[int] = []

    def __init__(self, **kwargs: object) -> None:
        type(self).init_kwargs = kwargs
        self.model = type("Model", (), {"feature_dim": 4})()

    def __call__(self, crops: list[np.ndarray]) -> np.ndarray:
        type(self).batch_sizes.append(len(crops))
        return np.ones((len(crops), 4), dtype=np.float32)


class OSNetBackendTests(unittest.TestCase):
    def setUp(self) -> None:
        RecordingExtractor.init_kwargs = {}
        RecordingExtractor.batch_sizes = []
        self.checkpoint = tempfile.NamedTemporaryFile()
        self.checkpoint.write(b"identity checkpoint")
        self.checkpoint.flush()

    def tearDown(self) -> None:
        self.checkpoint.close()

    def backend(self, batch_size: int = 8) -> TorchreidOSNetBackend:
        return TorchreidOSNetBackend(
            self.checkpoint.name,
            device="cpu",
            batch_size=batch_size,
            extractor_factory=RecordingExtractor,
        )

    def test_properties_and_extractor_configuration(self) -> None:
        backend = self.backend()
        self.assertEqual(backend.model_id, "osnet_x0_25")
        self.assertEqual(backend.resolved_device, "cpu")
        self.assertEqual(backend.embedding_dimension, 4)
        self.assertEqual(
            backend.checkpoint_sha256,
            hashlib.sha256(b"identity checkpoint").hexdigest(),
        )
        self.assertEqual(RecordingExtractor.init_kwargs["image_size"], (256, 128))
        self.assertEqual(RecordingExtractor.init_kwargs["device"], "cpu")
        self.assertFalse(RecordingExtractor.init_kwargs["verbose"])

    def test_embedding_is_split_into_batches(self) -> None:
        backend = self.backend(batch_size=2)
        crops = [np.zeros((20, 10, 3), dtype=np.uint8) for _ in range(5)]
        embeddings = backend.embed(crops)
        self.assertEqual(embeddings.shape, (5, 4))
        self.assertEqual(embeddings.dtype, np.float32)
        self.assertEqual(RecordingExtractor.batch_sizes, [2, 2, 1])

    def test_empty_batch_skips_extractor(self) -> None:
        backend = self.backend()
        embeddings = backend.embed(())
        self.assertEqual(embeddings.shape, (0, 4))
        self.assertEqual(RecordingExtractor.batch_sizes, [])

    def test_close_is_idempotent(self) -> None:
        backend = self.backend()
        backend.close()
        backend.close()
        with self.assertRaisesRegex(RuntimeError, "closed"):
            backend.embed((np.zeros((2, 2, 3), dtype=np.uint8),))

    def test_missing_checkpoint_fails(self) -> None:
        with self.assertRaises(FileNotFoundError):
            TorchreidOSNetBackend(
                "/path/that/does/not/exist.pth",
                device="cpu",
                extractor_factory=RecordingExtractor,
            )


if __name__ == "__main__":
    unittest.main()
