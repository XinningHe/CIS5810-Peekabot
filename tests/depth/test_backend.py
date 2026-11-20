"""Configuration/refusal tests; real-model check is an explicit opt-in gate."""

import os
import time

import numpy as np
import pytest

from peekabot.depth.backend import MODEL_ID, WEIGHT_SHA256, MetricBackend
from peekabot.depth.contracts import Frame

pytest.importorskip("torch")


def test_missing_weights_and_unsupported_device():
    with pytest.raises(ValueError, match="device"):
        MetricBackend(device="invented")
    with pytest.raises(ValueError, match="multiple"):
        MetricBackend(input_size=141)
    with pytest.raises(FileNotFoundError):
        MetricBackend(checkpoint="missing-depth-weights.pth")


@pytest.mark.skipif(
    os.environ.get("PEEKABOT_DEPTH_MODEL_TESTS") != "1",
    reason="Actual pinned metric checkpoint and real RGB image required",
)
def test_actual_metric_checkpoint_real_rgb():
    import cv2

    path = os.environ["PEEKABOT_DEPTH_TEST_IMAGE"]
    bgr = cv2.imread(path)
    assert bgr is not None
    frame = Frame(
        "smoke",
        "saved-image",
        0,
        time.perf_counter_ns(),
        "uncalibrated-image",
        cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB),
    )
    backend = MetricBackend()
    result = backend.infer(frame)
    assert result.z_m.shape == bgr.shape[:2] and result.valid.mean() > 0.5
    assert result.model_id == MODEL_ID and result.checkpoint_id == WEIGHT_SHA256
    assert result.calibration_id is None and result.device == "cpu"
    assert 0 < float(np.median(result.z_m[result.valid])) < 20
