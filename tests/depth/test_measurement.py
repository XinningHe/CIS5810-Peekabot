"""Synthetic surfaces and independent evaluation bookkeeping."""

import time

import numpy as np
import pytest

from peekabot.depth.contracts import DepthResult, Frame
from peekabot.depth.evaluation import score_measurements
from peekabot.depth.measurement import Selection, measure_surface

from .test_geometry import camera


def fixture():
    f = Frame(
        "r", "s", 0, time.perf_counter_ns(), "camera", np.zeros((80, 100, 3), np.uint8)
    )
    z = np.full((80, 100), 2, np.float32)
    mask = np.ones_like(z, bool)
    return f, z, mask


def test_constant_surface_forward_range_and_no_intrinsics():
    f, z, mask = fixture()
    c = camera()
    d = DepthResult(f, z, mask, time.perf_counter_ns(), "test", "test", "cal", "cpu")
    s = Selection("r", "s", 0, 75, 40, "sel")
    m = measure_surface(d, s, c)
    assert m.valid and m.forward_depth_m == 2 and m.range_m > 2
    assert m.sample_count == 121 and m.spread_m == 0
    assert measure_surface(d, s).reason == "calibration_required_for_alignment"
    d = DepthResult(f, z, mask, time.perf_counter_ns(), "test", "test", None, "cpu")
    m = measure_surface(d, s)
    assert m.valid and m.range_m is None and m.forward_depth_m == 2


@pytest.mark.parametrize(
    "case", ["mixture", "centre", "coverage", "bounds", "frame", "calibration"]
)
def test_surface_refusals(case):
    f, z, mask = fixture()
    s = Selection("r", "s", 0, 50, 40, "sel")
    c = camera()
    if case == "mixture":
        z[:, 51:] = 5
    if case == "centre":
        z[40, 50] = 5
    if case == "coverage":
        mask[:] = False
    if case == "bounds":
        s = Selection("r", "s", 0, 0, 0, "sel")
    if case == "frame":
        s = Selection("r", "s", 7, 50, 40, "sel")
    if case == "calibration":
        c = camera(calibration_id="other")
    d = DepthResult(f, z, mask, time.perf_counter_ns(), "test", "test", "cal", "cpu")
    assert not measure_surface(d, s, c).valid


def test_scoring_includes_rejections_and_equal_placement_weight():
    labels = dict(
        schema="peekabot-depth-truth/1",
        annotator="human",
        procedure="independent tape to selected surface",
        samples=[
            dict(
                sample_id=str(i), placement_id=str(i // 2), split="held_out", range_m=2
            )
            for i in range(24)
        ],
    )
    ms = [
        dict(
            sample_id=str(i),
            placement_id=str(i // 2),
            valid=i != 0,
            range_m=2.1 if i else None,
            reason="ok" if i else "mixed_surface_patch",
            age_ms=100,
            latency_ms=50,
        )
        for i in range(24)
    ]
    result = score_measurements(ms, labels)
    s = result["summary"]["held_out"]
    assert s["placements"] == 12 and s["valid_coverage"] == pytest.approx(23 / 24)
    assert s["mae_m"] == pytest.approx(0.1) and s["engineering_target_met"]
    assert result["placements"][0]["coverage"] == 0.5
    labels["samples"][0]["split"] = "development"
    with pytest.raises(ValueError, match="both splits"):
        score_measurements(ms, labels)


def test_missing_and_rejected_attempts_cannot_be_zero_error_success():
    truth = dict(
        schema="peekabot-depth-truth/1",
        annotator="human",
        procedure="independent optical-centre measurements",
        samples=[
            dict(sample_id=str(i), placement_id=str(i), split="held_out", range_m=2.0)
            for i in range(12)
        ],
    )
    result = score_measurements([], truth)["summary"]["held_out"]
    assert result["valid_coverage"] == 0 and result["mae_m"] is None
    assert result["rejection_reasons"] == {"missing_result": 12}
    assert not result["engineering_target_met"]


def test_placement_weight_not_adjacent_frame_count_and_mismatch_refused():
    samples = [
        dict(
            sample_id=str(i),
            placement_id="a" if i < 20 else "b",
            split="held_out",
            range_m=2.0,
        )
        for i in range(21)
    ]
    ms = [
        dict(
            sample_id=s["sample_id"],
            placement_id=s["placement_id"],
            valid=True,
            range_m=2.0 if s["placement_id"] == "a" else 3.0,
            reason="ok",
        )
        for s in samples
    ]
    truth = dict(
        schema="peekabot-depth-truth/1",
        annotator="human",
        procedure="test-only independent labels",
        samples=samples,
    )
    report = score_measurements(ms, truth)["summary"]["held_out"]
    assert report["mae_m"] == 0.5 and report["rmse_m"] == pytest.approx(np.sqrt(0.5))
    assert not report["acceptance_eligible"]
    ms[0]["placement_id"] = "other"
    with pytest.raises(ValueError, match="placement mismatch"):
        score_measurements(ms, truth)


def test_offline_score_cli_keeps_forward_only_attempt(tmp_path):
    """Actual CLI with synthetic bookkeeping labels; no physical truth claim."""
    import json
    import subprocess
    import sys

    measurements = tmp_path / "attempts.jsonl"
    truth = tmp_path / "synthetic-truth.json"
    out = tmp_path / "report.json"
    measurements.write_text(
        json.dumps(
            dict(
                sample_id="s",
                placement_id="p",
                valid=True,
                forward_depth_m=2.0,
                range_m=None,
                reason="forward_only_missing_intrinsics",
            )
        )
        + "\n"
    )
    truth.write_text(
        json.dumps(
            dict(
                schema="peekabot-depth-truth/1",
                annotator="synthetic test",
                procedure="Synthetic bookkeeping fixture, not real data",
                samples=[
                    dict(sample_id="s", placement_id="p", split="held_out", range_m=1.5)
                ],
            )
        )
    )
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "peekabot.depth",
            "score",
            "--measurements",
            str(measurements),
            "--truth",
            str(truth),
            "--output",
            str(out),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    report = json.loads(out.read_text())["summary"]["held_out"]
    assert report["valid_coverage"] == 0 and report["mae_m"] is None
    assert report["rejection_reasons"] == {"missing_intrinsics_or_range": 1}
