"""Independent synthetic truth checks; these do not validate real scene accuracy."""

import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from peekabot_metrics_toolkit.scene_metrics import score_scene

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "peekabot_metrics_toolkit" / "peekabot_metrics.py"


class SceneMetricsTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.folder = Path(self.temporary.name)
        self.episode = self.folder / "episode.jsonl"
        self.labels = self.folder / "truth.json"
        self.output = self.folder / "range.csv"
        self.events = [
            dict(
                schema="peekabot-episode/1",
                episode_id="episode-1",
                event_index=0,
                kind="operator_action",
                payload={"action": "calibrate_floor"},
            ),
            dict(
                schema="peekabot-episode/1",
                episode_id="episode-1",
                event_index=1,
                kind="scene_measurement",
                payload=dict(
                    measurement_id="obstacle-1",
                    calibration_id="calibration-1",
                    calibration_overlap=False,
                    horizontal_range_m=2.0,
                    base_width_m=0.6,
                ),
            ),
        ]
        self.truth = dict(
            schema="peekabot-scene-truth/1",
            episode_id="episode-1",
            annotator="independent reviewer",
            independent_source="Tape measure after capture",
            measurements=[
                dict(
                    measurement_id="obstacle-1",
                    calibration_id="calibration-1",
                    horizontal_range_m=1.0,
                    base_width_m=0.5,
                )
            ],
        )

    def tearDown(self):
        self.temporary.cleanup()

    def write(self):
        self.episode.write_text("".join(json.dumps(e) + "\n" for e in self.events))
        self.labels.write_text(json.dumps(self.truth))

    def score(self):
        self.write()
        return score_scene(self.episode, self.labels)

    def cli(self, *, module=False):
        self.write()
        command = (
            [sys.executable, "-m", "peekabot_metrics_toolkit"]
            if module
            else [sys.executable, "-S", str(SCRIPT)]
        )
        return subprocess.run(
            command
            + [
                "scene-score",
                str(self.episode),
                "--labels",
                str(self.labels),
                "--output",
                str(self.output),
            ],
            cwd=ROOT if module else self.folder,
            capture_output=True,
            text=True,
        )

    def test_actual_cli_wrong_scale_has_one_metre_error(self):
        result = self.cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        summary = json.loads(result.stdout)
        self.assertEqual(summary["n_measurements"], 1)
        self.assertEqual(summary["range_mae_m"], 1.0)
        self.assertEqual(summary["range_rmse_m"], 1.0)
        self.assertEqual(summary["n_width_measurements"], 1)
        self.assertAlmostEqual(summary["width_mae_m"], 0.1)
        self.assertEqual(
            json.loads(self.output.with_suffix(".summary.json").read_text()), summary
        )
        with self.output.open(newline="") as stream:
            row = next(csv.DictReader(stream))
        self.assertEqual(float(row["range_error_m"]), 1.0)
        self.assertEqual(row["calibration_id"], "calibration-1")

    def test_module_cli_exact_case_and_optional_width(self):
        self.events[1]["payload"]["horizontal_range_m"] = 1
        self.truth["measurements"][0].pop("base_width_m")
        result = self.cli(module=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        summary = json.loads(result.stdout)
        self.assertEqual(summary["range_rmse_m"], 0)
        self.assertEqual(summary["n_width_measurements"], 0)
        self.assertIsNone(summary["width_mae_m"])

    def test_aggregate_signed_errors_and_counts(self):
        self.events.append(
            dict(
                self.events[1],
                event_index=2,
                payload=dict(
                    self.events[1]["payload"],
                    measurement_id="obstacle-2",
                    horizontal_range_m=0.5,
                ),
            )
        )
        self.truth["measurements"].append(
            dict(
                self.truth["measurements"][0],
                measurement_id="obstacle-2",
                horizontal_range_m=1.5,
            )
        )
        rows, summary = self.score()
        self.assertEqual([r["range_error_m"] for r in rows], [1, -1])
        self.assertEqual(summary["n_measurements"], 2)
        self.assertEqual(summary["range_mae_m"], 1)
        self.assertEqual(summary["range_rmse_m"], 1)

    def test_refuses_calibration_overlap_without_output(self):
        self.events[1]["payload"]["calibration_overlap"] = True
        result = self.cli()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("overlap", result.stderr)
        self.assertFalse(self.output.exists())

    def test_refuses_repeated_system_measurement_even_if_identical(self):
        self.events.append(dict(self.events[1], event_index=2))
        with self.assertRaisesRegex(ValueError, "Repeated measurement_id"):
            self.score()

    def test_refuses_duplicate_truth_measurement(self):
        self.truth["measurements"].append(dict(self.truth["measurements"][0]))
        with self.assertRaisesRegex(ValueError, "Duplicate truth"):
            self.score()

    def test_refuses_mixed_episode_even_on_unscored_event(self):
        self.events[0]["episode_id"] = "different-episode"
        with self.assertRaisesRegex(ValueError, "Mixed episode"):
            self.score()

    def test_refuses_mismatched_episode_calibration_or_measurement(self):
        for field in ("episode_id", "calibration_id", "measurement_id"):
            with self.subTest(field=field):
                target = (
                    self.truth
                    if field == "episode_id"
                    else self.truth["measurements"][0]
                )
                original = target[field]
                target[field] = "does-not-match"
                with self.assertRaises(ValueError):
                    self.score()
                target[field] = original

    def test_refuses_missing_nonfinite_negative_or_boolean_distances(self):
        for target in (self.events[1]["payload"], self.truth["measurements"][0]):
            for value in (None, -1, float("nan"), float("inf"), True, "1", 10**1000):
                with self.subTest(
                    system=target is self.events[1]["payload"], value=value
                ):
                    target["horizontal_range_m"] = value
                    with self.assertRaises(ValueError):
                        self.score()
            target["horizontal_range_m"] = 1
            del target["horizontal_range_m"]
            with self.assertRaises(ValueError):
                self.score()
            target["horizontal_range_m"] = 1

    def test_requires_annotator_and_independent_source(self):
        for field in ("annotator", "independent_source"):
            original = self.truth[field]
            for value in (None, "", "   ", True):
                with self.subTest(field=field, value=value):
                    self.truth[field] = value
                    with self.assertRaisesRegex(ValueError, field):
                        self.score()
            self.truth[field] = original

    def test_width_truth_requires_an_estimated_width(self):
        self.events[1]["payload"]["base_width_m"] = None
        with self.assertRaisesRegex(ValueError, "no estimated base width"):
            self.score()

    def test_no_scene_measurements_is_not_a_zero_error_success(self):
        self.events = self.events[:1]
        with self.assertRaisesRegex(ValueError, "no scene_measurement"):
            self.score()

    def test_output_cannot_overwrite_truth_or_episode(self):
        self.labels = self.output
        result = self.cli()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("overwrite", result.stderr)
        self.assertEqual(
            json.loads(self.labels.read_text())["schema"], "peekabot-scene-truth/1"
        )


if __name__ == "__main__":
    unittest.main()
