"""Synthetic evidence only: verifies scorer logic, not real tracking accuracy."""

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

spec = importlib.util.spec_from_file_location(
    "peekabot_metrics", Path(__file__).parents[1] / "peekabot_metrics.py"
)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class MetricsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name) / "trial"
        self.folder.mkdir()
        self.events = []

    def tearDown(self):
        self.temp.cleanup()

    def fixture(self, states=None, statuses=None, times=None, replay=False):
        states = states or ["TRACK", "COAST", "MOVE", "VERIFY", "TRACK", "TRACK"]
        statuses = statuses or [
            "MATCH",
            "UNKNOWN",
            "UNKNOWN",
            "MATCH",
            "MATCH",
            "MATCH",
        ]
        times = times or [0, 1, 2, 3, 4, 7]
        for i, (state, status, seconds) in enumerate(zip(states, statuses, times)):
            host = 9_000_000_000 + i * 100_000_000
            media = round(seconds * 1e9)
            stamp = host if replay else 9_000_000_000 + media
            self.event(
                "capture",
                i,
                stamp,
                source_id="camera:0",
                image_size=[640, 480],
                media_t_ns=media if replay else None,
                tracks=[],
            )
            self.event(
                "identity",
                i,
                stamp,
                evidence={
                    "status": status,
                    "candidate_track_id": 7,
                    "bound_track_id": 7,
                },
            )
            self.event(
                "prediction",
                i,
                stamp,
                stationary=True,
                value={
                    "center": [10 + i * 10, 20],
                    "velocity_px_s": [10, 0],
                    "seconds_missing": 0 if status == "MATCH" else 1,
                    "search_radius_px": 100,
                },
            )
            self.event("overlay", i, stamp, supervisor_state=state)
        self.event("operator_action", 0, 9_000_000_000, action="enroll")
        self.flush()
        m.write_json(
            self.folder / "manifest.json",
            {
                "trial_id": "synthetic",
                "condition": "short_occlusion",
                "policy": "baseline",
                "status": "finished",
                "git_commit": "synthetic-not-real",
            },
        )
        labels = {
            "schema": "peekabot-metrics-labels/1",
            "episode_id": "e",
            "review_complete": True,
            "sample_step": 1,
            "annotator": "synthetic-test",
            "start_frame": 0,
            "end_frame": len(states) - 1,
            "loss_frame": 1,
            "first_visible_frame": 3,
            "no_return": False,
            "frames": {},
        }
        for i in range(len(states)):
            confirmed = states[i] == "TRACK" and statuses[i] == "MATCH"
            labels["frames"][str(i)] = {
                "visibility": "absent" if i in (1, 2) else "visible",
                "confirmation": "correct" if confirmed else "none",
                "bbox": None,
            }
        m.write_json(self.folder / "labels.json", labels)
        return labels

    def event(self, kind, frame, stamp, **payload):
        self.events.append(
            {
                "schema": "peekabot-episode/1",
                "episode_id": "e",
                "kind": kind,
                "frame_id": frame,
                "t_capture_ns": stamp,
                "logged_monotonic_ns": stamp + 50_000_000,
                "payload": payload,
            }
        )

    def flush(self):
        (self.folder / "system.jsonl").write_text(
            "".join(json.dumps(e) + "\n" for e in self.events)
        )

    def test_recovery_uses_first_visual_return_and_confirmation_separately(self):
        self.fixture()
        result, _, _ = m.score_session(self.folder)
        self.assertTrue(result["review_complete"])
        self.assertEqual(result["loss_to_confirmation_s"], 3)
        self.assertEqual(result["visible_to_confirmation_s"], 1)
        self.assertTrue(result["recovery_at_5s"])
        self.assertEqual(result["acquisition_to_overlay_log_p95_ms"], 50)

    def test_replay_uses_media_clock_not_decode_host_clock(self):
        self.fixture(replay=True)
        result, _, _ = m.score_session(self.folder)
        self.assertEqual(result["loss_to_confirmation_s"], 3)

    def test_track_state_without_current_match_is_not_confirmed(self):
        self.fixture(
            states=["TRACK"] * 6,
            statuses=["MATCH", "UNKNOWN", "UNKNOWN", "UNKNOWN", "MATCH", "MATCH"],
        )
        rows, _, _ = m.load_frames(self.folder)
        self.assertFalse(rows[3]["confirmed"])

    def test_wrong_match_kept_even_if_later_recovered(self):
        labels = self.fixture()
        labels["frames"]["4"]["confirmation"] = "wrong"
        m.write_json(self.folder / "labels.json", labels)
        result, _, _ = m.score_session(self.folder)
        self.assertTrue(result["wrong_confirmation_after_loss"])
        self.assertEqual(result["loss_to_confirmation_s"], 6)
        self.assertFalse(result["recovery_at_5s"])

    def test_short_failed_trial_is_censored_not_counted_as_failure_at_10(self):
        labels = self.fixture(
            statuses=["MATCH", "UNKNOWN", "UNKNOWN", "UNKNOWN", "UNKNOWN", "UNKNOWN"]
        )
        m.write_json(self.folder / "labels.json", labels)
        result, _, _ = m.score_session(self.folder)
        self.assertFalse(result["recovery_at_5s"])
        self.assertIsNone(result["recovery_at_10s"])

    def test_unreviewed_confirmation_invalidates_primary_metrics(self):
        labels = self.fixture()
        labels["frames"]["4"]["confirmation"] = "unknown"
        m.write_json(self.folder / "labels.json", labels)
        result, _, _ = m.score_session(self.folder)
        self.assertFalse(result["review_complete"])
        self.assertIsNone(result["recovery_at_5s"])

    def test_sparse_coverage_still_requires_all_postloss_confirmations(self):
        labels = self.fixture()
        labels["sample_step"] = 3
        labels["frames"].pop("4")
        m.write_json(self.folder / "labels.json", labels)
        result, _, _ = m.score_session(self.folder)
        self.assertFalse(result["review_complete"])

    def test_absent_correct_confirmation_rejected(self):
        labels = self.fixture()
        labels["frames"]["4"]["visibility"] = "absent"
        m.write_json(self.folder / "labels.json", labels)
        result, _, _ = m.score_session(self.folder)
        self.assertFalse(result["review_complete"])

    def test_no_return_is_explicit(self):
        labels = self.fixture(
            statuses=["MATCH", "UNKNOWN", "UNKNOWN", "UNKNOWN", "UNKNOWN", "UNKNOWN"]
        )
        labels.update(first_visible_frame=None, no_return=True)
        for i in range(1, 6):
            labels["frames"][str(i)]["visibility"] = "absent"
        m.write_json(self.folder / "labels.json", labels)
        result, _, _ = m.score_session(self.folder)
        self.assertTrue(result["review_complete"])
        self.assertFalse(result["correct_recovery"])

    def test_new_session_without_labels_stays_in_inventory(self):
        self.fixture()
        (self.folder / "labels.json").unlink()
        result, _, _ = m.score_session(self.folder)
        self.assertFalse(result["review_complete"])
        with contextlib.redirect_stdout(io.StringIO()):
            m.summary(SimpleNamespace(root=self.temp.name, output=None))
        text = (Path(self.temp.name) / "reports/summary.csv").read_text()
        self.assertIn("baseline", text)

    def test_nonmonotonic_capture_time_rejected(self):
        self.fixture(times=[0, 1, 2, 2, 4, 7])
        with self.assertRaisesRegex(ValueError, "strictly increase"):
            m.load_frames(self.folder)

    def test_wrong_episode_labels_rejected(self):
        labels = self.fixture()
        labels["episode_id"] = "other"
        m.write_json(self.folder / "labels.json", labels)
        with self.assertRaisesRegex(ValueError, "different episode"):
            m.score_session(self.folder)

    def test_truncated_log_rejected(self):
        self.fixture()
        with (self.folder / "system.jsonl").open("a") as f:
            f.write('{"schema":')
        with self.assertRaisesRegex(ValueError, "Truncated"):
            m.load_frames(self.folder)

    def test_forecast_uses_only_anchor_and_independent_future_box(self):
        labels = self.fixture(
            times=[0, 0.5, 1, 1.5, 2, 2.5], states=["TRACK"] * 6, statuses=["MATCH"] * 6
        )
        labels.update(loss_frame=None, first_visible_frame=None)
        manifest = json.loads((self.folder / "manifest.json").read_text())
        manifest["condition"] = "continuous"
        m.write_json(self.folder / "manifest.json", manifest)
        for i in range(6):
            # Motion is 20 px/s while logged predictor reports 10 px/s.
            labels["frames"][str(i)].update(
                visibility="visible", bbox=[5 + 10 * i, 15, 15 + 10 * i, 25]
            )
        m.write_json(self.folder / "labels.json", labels)
        with contextlib.redirect_stdout(io.StringIO()):
            m.forecast(
                SimpleNamespace(
                    session=str(self.folder), horizons=[0.5], tolerance=0.01
                )
            )
        import csv

        with (self.folder / "forecast_pairs.csv").open() as f:
            pairs = list(csv.DictReader(f))
        self.assertEqual(len(pairs), 5)
        self.assertEqual(float(pairs[0]["cv_error_px"]), 5)
        self.assertEqual(float(pairs[0]["hold_last_error_px"]), 10)
        self.assertEqual(float(pairs[0]["fde_px"]), 5)
        self.assertEqual(float(pairs[0]["ade_px"]), 5)
        with (self.folder / "forecast_summary.csv").open() as stream:
            summary = list(csv.DictReader(stream))[0]
        self.assertEqual(int(summary["candidate_anchor_count"]), 5)
        self.assertEqual(float(summary["eligible_pair_fraction"]), 1.0)

    def test_false_visibility_before_declared_return_rejected(self):
        labels = self.fixture()
        labels["frames"]["2"]["visibility"] = "visible"
        m.write_json(self.folder / "labels.json", labels)
        result, _, _ = m.score_session(self.folder)
        self.assertFalse(result["review_complete"])

    def test_wilson_interval_is_not_degenerate_at_zero_or_one(self):
        self.assertGreater(m.wilson(0, 3)[1], 0)
        self.assertLess(m.wilson(3, 3)[0], 1)

    def test_generated_trial_json_does_not_change_code_fingerprint(self):
        (self.folder / "configs").mkdir()
        (self.folder / "configs/local.yaml").write_text("source")
        (self.folder / "baseline_runs/run").mkdir(parents=True)
        (self.folder / "baseline_runs/run/manifest.json").write_text("{}")

        def fake_git(repo, *args):
            if args[0] == "ls-files":
                return "configs/local.yaml\nbaseline_runs/run/manifest.json\n"
            return "test"

        with patch.object(m, "git", side_effect=fake_git):
            info = m.provenance(self.folder, [])
        self.assertEqual(list(info["untracked_source_sha256"]), ["configs/local.yaml"])

    def test_record_wrapper_preserves_raw_frames_and_records_failure(self):
        repo = Path(self.temp.name) / "repo"
        (repo / "peekabot/recovery").mkdir(parents=True)
        (repo / "peekabot/recovery/video.py").write_text("# synthetic runtime")
        for name in (
            "scene.json",
            "checkpoint.pt",
            "detector.yaml",
            "identity.yaml",
            "yolo.pt",
        ):
            (repo / name).write_text("synthetic")
        recorded = []
        released = []

        class Image:
            shape = (480, 640, 3)

            def __init__(self, value=1):
                self.value = value

            def copy(self):
                return Image(self.value)

        class Capture:
            def __init__(self, *a):
                pass

            def read(self):
                return True, Image()

            def get(self, key):
                return 30

        class Writer:
            def __init__(self, *a):
                pass

            def isOpened(self):
                return True

            def write(self, image):
                recorded.append(image.value)

            def release(self):
                released.append(True)

        class Log:
            def __init__(self, path):
                self.context = {}
                self.episode_id = "mock-recorder"
                self.file = Path(path).open("x")

            def write(self, kind, **kw):
                self.file.write(json.dumps({"kind": kind}) + "\n")

            def close(self):
                self.file.close()

        cv2 = SimpleNamespace(
            VideoCapture=Capture,
            VideoWriter=Writer,
            VideoWriter_fourcc=lambda *a: 0,
            CAP_PROP_FPS=5,
        )

        def run(args, log):
            capture = cv2.VideoCapture(0)
            _, image = capture.read()
            log.context = {"frame_id": 0, "t_capture_ns": 100}
            image.value = 9  # Simulate in-place runtime overlays.
            log.write("capture", media_t_ns=None)
            raise RuntimeError("synthetic failure")

        runtime = SimpleNamespace(
            __file__=str(repo / "peekabot/recovery/video.py"), run=run
        )
        detector = SimpleNamespace(
            DetectorConfig=SimpleNamespace(
                from_yaml=lambda p: SimpleNamespace(
                    detector=SimpleNamespace(model_id="yolo.pt")
                )
            )
        )
        modules = {
            "peekabot.recovery.video": runtime,
            "peekabot.recovery.episode": SimpleNamespace(EpisodeLog=Log),
        }
        args = SimpleNamespace(
            repo=str(repo),
            root=str(Path(self.temp.name) / "runs"),
            scene="scene.json",
            checkpoint="checkpoint.pt",
            detector_config="detector.yaml",
            identity_config="identity.yaml",
            camera=0,
            video=None,
            headless=False,
            select_frame=None,
            select_track_id=None,
            max_frames=0,
            device="cpu",
            stationary_camera=True,
            condition="continuous",
            policy="baseline",
            note="synthetic",
        )
        meta = {"input_files": {}, "git_commit": "test"}
        before = Path.cwd()
        with (
            patch.dict(sys.modules, {"cv2": cv2, "peekabot.detector": detector}),
            patch.object(
                m.importlib, "import_module", side_effect=lambda name: modules[name]
            ),
            patch.object(m, "provenance", return_value=meta),
            patch.object(m, "git", return_value=""),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            with self.assertRaisesRegex(RuntimeError, "synthetic failure"):
                m.record(args)
        self.assertEqual(recorded, [1])
        self.assertEqual(released, [True])
        self.assertIs(cv2.VideoCapture, Capture)
        self.assertEqual(Path.cwd(), before)
        manifest = next((Path(self.temp.name) / "runs").glob("*/manifest.json"))
        self.assertEqual(json.loads(manifest.read_text())["status"], "failed")
        self.assertTrue((manifest.parent / "frames.jsonl").exists())

    def continuous_review(self):
        """Finalize explicitly synthetic continuous labels for forecast checks."""
        labels = self.fixture(
            states=["TRACK"] * 6, statuses=["MATCH"] * 6, times=[0, 0.5, 1, 1.5, 2, 2.5]
        )
        labels.update(loss_frame=None, first_visible_frame=None)
        for truth in labels["frames"].values():
            truth.update(
                visibility="visible", confirmation="correct", bbox=[5, 10, 20, 30]
            )
        manifest = json.loads((self.folder / "manifest.json").read_text())
        manifest["condition"] = "continuous"
        m.write_json(self.folder / "manifest.json", manifest)
        m.write_json(self.folder / "labels.json", labels)
        return labels

    def test_forecast_rejects_unfinished_review(self):
        labels = self.continuous_review()
        labels["review_complete"] = False
        m.write_json(self.folder / "labels.json", labels)
        with self.assertRaisesRegex(ValueError, "finalized"):
            m.forecast(
                SimpleNamespace(session=str(self.folder), horizons=[0.5], tolerance=0.1)
            )

    def test_forecast_rejects_invalid_box_between_coverage_samples(self):
        labels = self.continuous_review()
        labels["sample_step"] = 5
        labels["frames"]["1"].update(confirmation="none", bbox=[5, 10, 5, 30])
        # Frame 1 is not a system confirmation or coverage sample, but its box
        # could otherwise become an invalid future forecast target.
        event = next(
            e for e in self.events if e["kind"] == "identity" and e["frame_id"] == 1
        )
        event["payload"]["evidence"]["status"] = "UNKNOWN"
        self.flush()
        m.write_json(self.folder / "labels.json", labels)
        with self.assertRaisesRegex(ValueError, "box"):
            m.forecast(
                SimpleNamespace(session=str(self.folder), horizons=[0.5], tolerance=0.1)
            )

    def test_forecast_rejects_nonfinite_tolerance(self):
        self.continuous_review()
        with self.assertRaisesRegex(ValueError, "finite"):
            m.forecast(
                SimpleNamespace(
                    session=str(self.folder), horizons=[0.5], tolerance=float("nan")
                )
            )

    def test_forecast_tolerance_cannot_extend_horizon(self):
        self.continuous_review()
        for event in self.events:
            event["t_capture_ns"] = 9_000_000_000 + event["frame_id"] * 1_600_000_000
            event["logged_monotonic_ns"] = event["t_capture_ns"] + 10_000_000
        self.flush()
        with contextlib.redirect_stdout(io.StringIO()):
            m.forecast(
                SimpleNamespace(session=str(self.folder), horizons=[1.5], tolerance=0.2)
            )
        import csv

        with (self.folder / "forecast_summary.csv").open() as stream:
            row = next(csv.DictReader(stream))
        self.assertEqual(int(row["pairs"]), 0)

    def test_second_occlusion_requires_separate_trial(self):
        labels = self.fixture()
        labels["frames"]["4"].update(visibility="absent", confirmation="wrong")
        m.write_json(self.folder / "labels.json", labels)
        result, _, _ = m.score_session(self.folder)
        self.assertFalse(result["review_complete"])
        self.assertIn("second loss", result["unscored_reason"])

    def test_unenrolled_recording_is_not_a_valid_baseline(self):
        self.fixture()
        self.events = [
            event for event in self.events if event["kind"] != "operator_action"
        ]
        self.flush()
        result, _, _ = m.score_session(self.folder)
        self.assertFalse(result["review_complete"])
        self.assertIsNone(result["recovery_at_5s"])
        self.assertIn("enrollment", result["unscored_reason"])

    def test_blank_log_lines_are_ignored_consistently(self):
        self.fixture()
        path = self.folder / "system.jsonl"
        path.write_text("\n" + path.read_text() + "\n")
        rows, _, _ = m.load_frames(self.folder)
        self.assertEqual(len(rows), 6)

    def test_fingerprint_separates_recording_and_environment_settings(self):
        meta = {
            "git_commit": "test",
            "input_files": {},
            "runtime_environment": {"packages": {"torch": "one"}},
        }
        args = SimpleNamespace(
            device="cpu", headless=False, stationary_camera=True, video=None, camera=0
        )
        original = m.recording_fingerprint(meta, args, "")[0]
        for field, value in (
            ("device", "mps"),
            ("headless", True),
            ("stationary_camera", False),
            ("camera", 1),
        ):
            changed = SimpleNamespace(**{**vars(args), field: value})
            self.assertNotEqual(original, m.recording_fingerprint(meta, changed, "")[0])
        changed = {**meta, "runtime_environment": {"packages": {"torch": "two"}}}
        self.assertNotEqual(original, m.recording_fingerprint(changed, args, "")[0])

    def test_record_restores_module_search_path_on_early_failure(self):
        before = sys.path[:]

        def fail(args):
            """Model a setup failure after modifying the import search path."""
            sys.path.insert(0, "synthetic")
            raise ValueError("test")

        with patch.object(m, "_record", side_effect=fail):
            with self.assertRaises(ValueError):
                m.record(SimpleNamespace())
        self.assertEqual(sys.path, before)


if __name__ == "__main__":
    unittest.main()
