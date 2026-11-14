"""Stage two: observed identity centers drive real branch predictor math."""

import json
from types import SimpleNamespace

import numpy as np
import pytest

from peekabot.recovery.episode import EpisodeLog
from peekabot.recovery.motion_bridge import MotionObservationBridge


def test_observations_prediction_expiry_and_motion_reset(tmp_path):
    log = EpisodeLog(tmp_path / "motion.jsonl")
    bridge = MotionObservationBridge(log, stationary=True)
    for i in range(3):
        frame = SimpleNamespace(frame_id=i, t_capture_ns=1_000_000_000 + i * 100_000_000,
                                source_id="video", rgb=np.zeros((80, 100, 3)))
        track = dict(frame_id=i, t_capture_ns=frame.t_capture_ns,
                     observed=True, center=(20 + 10 * i, 30))
        bridge.update(frame, track)
    frame.frame_id = 3
    frame.t_capture_ns += 200_000_000
    prediction = bridge.update(frame, None)
    assert prediction["value"]["center"] == pytest.approx((60, 30))
    assert prediction["value"]["velocity_px_s"] == pytest.approx((100, 0))
    assert prediction["coordinate_frame"] == "original_image_pixels"
    assert len(bridge.history) == 3  # prediction is never fed back
    frame.frame_id += 1
    frame.t_capture_ns += 1_600_000_000
    assert bridge.update(frame, None)["value"] is None
    bridge.set_stationary(False)
    assert not bridge.history
    frame.frame_id += 1
    frame.t_capture_ns += 100_000_000
    assert bridge.update(frame, None)["value"] is None
    with pytest.raises(ValueError, match="increase"):
        bridge.update(frame, None)
    log.close()
    assert all("outcome" not in json.loads(line)["payload"]
               for line in log.path.read_text().splitlines())


def test_prediction_disabled_by_default(tmp_path):
    log = EpisodeLog(tmp_path / "off.jsonl")
    bridge = MotionObservationBridge(log)
    frame = SimpleNamespace(frame_id=0, t_capture_ns=1, source_id="v", rgb=np.zeros((10, 10, 3)))
    assert bridge.update(frame, None)["value"] is None
    assert not bridge.history
    log.close()
