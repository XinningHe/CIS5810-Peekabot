"""Real native loop + real AVI codecs, explicitly synthetic perception and labels.

No physical camera, learned identity accuracy, or human review is claimed.
GUI calls alone are mocked; frame decoding, encoding, drawing, logging,
annotation key handling, metrics, forecasts and summaries execute normally.
"""

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

HAS_VIDEO = (
    importlib.util.find_spec("cv2") is not None
    and importlib.util.find_spec("numpy") is not None
)
spec = importlib.util.spec_from_file_location(
    "metrics_codec_test", Path(__file__).parents[1] / "peekabot_metrics.py"
)
metrics = importlib.util.module_from_spec(spec)
spec.loader.exec_module(metrics)


@unittest.skipUnless(HAS_VIDEO, "Optional codec integration needs video dependencies")
class NativeRecordingTests(unittest.TestCase):
    """Verify instrumentation compatibility with the checked-in native runtime."""

    def test_native_record_review_score_forecast_summary(self):
        import cv2
        import numpy as np
        import yaml

        from peekabot.detector import YoloDetector
        from peekabot.detector.yolo_detector import RawDetection
        from peekabot.identity import FakeIdentityBackend

        repo = Path(__file__).resolve().parents[2]
        original_capture = cv2.VideoCapture

        class SyntheticTracker:
            """Return a known synthetic current observation from real detector contracts."""

            def update(self, result):
                """Adapt the neutral predictor's detection to the tracker contract."""
                d = result.detections[0]
                return [
                    dict(
                        track_id=1,
                        detection_id=d.detection_id,
                        frame_id=result.frame_id,
                        t_capture_ns=result.t_capture_ns,
                        bbox_xyxy=d.bbox_xyxy,
                        center=(50.0, 60.0),
                        score=d.score,
                        observed=True,
                    )
                ]

        def detector(config):
            """Use the actual detector adapter with an explicit neutral test predictor."""
            return YoloDetector(
                config,
                predictor=lambda rgb: [
                    RawDetection((20.0, 10.0, 80.0, 110.0), 0.95, 0, "person")
                ],
            )

        def backend(*args, **kwargs):
            """Synthetic embeddings only; never present these as learned recognition."""
            value = FakeIdentityBackend()
            value.checkpoint_sha256 = "synthetic-test-checkpoint"
            return value

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "synthetic.avi"
            writer = cv2.VideoWriter(
                str(source), cv2.VideoWriter_fourcc(*"MJPG"), 10.0, (160, 120)
            )
            self.assertTrue(writer.isOpened())
            for _ in range(6):
                writer.write(np.full((120, 160, 3), (0, 0, 255), dtype=np.uint8))
            writer.release()
            weights = root / "synthetic.pt"
            weights.write_bytes(b"explicit test fixture, not model weights")
            cfg = yaml.safe_load((repo / "configs/detector_baseline.yaml").read_text())
            cfg["detector"]["model_id"] = str(weights)
            config = root / "detector.yaml"
            config.write_text(yaml.safe_dump(cfg))
            args = SimpleNamespace(
                repo=str(repo),
                root=str(root / "runs"),
                scene="configs/recovery_demo.json",
                checkpoint=str(weights),
                detector_config=str(config),
                identity_config="configs/identity_baseline.yaml",
                camera=None,
                video=str(source),
                headless=True,
                select_frame=0,
                select_track_id=1,
                max_frames=6,
                device="cpu",
                stationary_camera=True,
                condition="continuous",
                policy="synthetic_codec_test",
                note="Synthetic test only",
            )
            fake_tracker_module = SimpleNamespace(PersonTracker=SyntheticTracker)
            with (
                patch.dict(
                    sys.modules, {"peekabot.tracker.byte_tracker": fake_tracker_module}
                ),
                patch("peekabot.detector.YoloDetector", side_effect=detector),
                patch("peekabot.identity.TorchreidOSNetBackend", side_effect=backend),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                metrics.record(args)
            self.assertIs(cv2.VideoCapture, original_capture)
            trial = next((root / "runs").iterdir())
            manifest = json.loads((trial / "manifest.json").read_text())
            self.assertEqual(manifest["status"], "finished")
            rows, _, _ = metrics.load_frames(trial)
            index = [
                json.loads(line)
                for line in (trial / "frames.jsonl").read_text().splitlines()
            ]
            self.assertEqual(len(rows), 6)
            self.assertEqual(
                [r["frame_id"] for r in rows], [r["frame_id"] for r in index]
            )
            self.assertEqual(
                [r["t_ns"] for r in rows], [i * 100_000_000 for i in range(6)]
            )
            first = {}
            for name in ("raw.avi", "overlay.avi"):
                capture = cv2.VideoCapture(str(trial / name))
                self.assertTrue(capture.isOpened())
                self.assertEqual(round(capture.get(cv2.CAP_PROP_FRAME_COUNT)), 6)
                ok, first[name] = capture.read()
                self.assertTrue(ok)
                capture.release()
            self.assertGreater(
                np.mean(
                    np.abs(
                        first["raw.avi"].astype(float)
                        - first["overlay.avi"].astype(float)
                    )
                ),
                1.0,
            )

            callback = [None]
            keys = []
            for i in range(6):
                if i == 0:
                    keys.append(ord("s"))
                keys.extend((ord("1"), ord("c")))
                if i < 5:
                    keys.append(ord("d"))
            keys.extend((ord("e"), 13))
            key_iter = iter(keys)

            def register(window, handler):
                """Capture the real annotation mouse handler for synthetic box input."""
                callback[0] = handler

            def key(delay):
                """Draw fixture ground truth independently of logged candidate boxes."""
                callback[0](cv2.EVENT_LBUTTONDOWN, 20, 150, 0, None)
                callback[0](cv2.EVENT_LBUTTONUP, 80, 250, 0, None)
                return next(key_iter)

            with (
                patch.object(cv2, "namedWindow"),
                patch.object(cv2, "setMouseCallback", side_effect=register),
                patch.object(cv2, "imshow"),
                patch.object(cv2, "waitKey", side_effect=key),
                patch.object(cv2, "destroyAllWindows"),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                metrics.annotate(
                    SimpleNamespace(
                        session=str(trial), annotator="SCRIPTED SYNTHETIC TEST", step=1
                    )
                )
                metrics.score(SimpleNamespace(session=str(trial)))
                metrics.forecast(
                    SimpleNamespace(session=str(trial), horizons=[0.2], tolerance=0.001)
                )
                metrics.summary(SimpleNamespace(root=str(root / "runs"), output=None))
            self.assertTrue(
                json.loads((trial / "labels.json").read_text())["review_complete"]
            )
            self.assertTrue(
                json.loads((trial / "metrics.json").read_text())["review_complete"]
            )
            for file in (
                trial / "metrics.csv",
                trial / "frames.csv",
                trial / "forecast_pairs.csv",
                trial / "forecast_summary.csv",
                root / "runs/reports/summary.csv",
            ):
                self.assertTrue(file.is_file())
                self.assertGreater(file.stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()
