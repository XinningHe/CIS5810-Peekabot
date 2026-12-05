"""Iteration 2 caller integration: real bridge/predictor, synthetic observations."""

from types import SimpleNamespace

import numpy as np
import pytest

from peekabot.recovery.episode import EpisodeLog
from peekabot.recovery.motion_bridge import MotionObservationBridge
from peekabot.tracker.motion import predict_motion


def test_sparse_approved_frames_fit_velocity_but_long_gap_does_not():
    history = [
        dict(frame_id=i * 2, t_capture_ns=i * 200_000_000, center=(i * 20.0, 10.0))
        for i in range(3)
    ]
    assert predict_motion(history, 400_000_000).velocity_px_s == (0, 0)
    assert predict_motion(
        history, 400_000_000, "gap_tolerant"
    ).velocity_px_s == pytest.approx((100, 0))
    history.append(dict(frame_id=9, t_capture_ns=900_000_000, center=(90, 10)))
    assert predict_motion(history, 900_000_000, "gap_tolerant").velocity_px_s == (0, 0)


def test_bridge_additive_contract_horizons_and_no_feedback(tmp_path):
    log = EpisodeLog(tmp_path / "events.jsonl")
    bridge = MotionObservationBridge(log, stationary=True)
    for i in range(3):
        frame = SimpleNamespace(
            frame_id=i * 2,
            source_id="test",
            t_capture_ns=1_000_000_000 + i * 200_000_000,
            rgb=np.zeros((60, 100, 3)),
        )
        accepted = dict(
            frame_id=frame.frame_id,
            t_capture_ns=frame.t_capture_ns,
            observed=True,
            center=(i * 20.0, 10.0),
        )
        result = bridge.update(frame, accepted)
    assert result["reason"] == "velocity_fit"
    assert result["forecasts"][1]["center"] == pytest.approx([90.0, 10.0])
    frame.frame_id += 1
    frame.t_capture_ns += 1_000_000_000
    result = bridge.update(frame, None)
    assert all(
        result["value"]["seconds_missing"] + f["offset_s"] <= 1.5
        for f in result["forecasts"]
    )
    assert len(bridge.history) == 3
    frame.frame_id += 1
    frame.t_capture_ns += 600_000_000
    result = bridge.update(frame, None)
    assert result["reason"] == "expired" and result["forecasts"] == []
    bridge.set_stationary(False)
    assert not bridge.history
    log.close()


def test_gap_and_window_boundaries_and_rebind(tmp_path):
    history = [
        dict(frame_id=i * 2, t_capture_ns=i * 300_000_000, center=(i * 30.0, 0))
        for i in range(4)
    ]
    assert predict_motion(
        history, 900_000_000, "gap_tolerant"
    ).velocity_px_s == pytest.approx((100, 0))
    log = EpisodeLog(tmp_path / "rebind.jsonl")
    bridge = MotionObservationBridge(log, stationary=True)
    for i, track_id in enumerate([1, 1, 1, 7]):
        frame = SimpleNamespace(
            frame_id=i,
            source_id="s",
            t_capture_ns=1 + i * 100_000_000,
            rgb=np.zeros((10, 10, 3)),
        )
        result = bridge.update(
            frame,
            dict(
                frame_id=i,
                t_capture_ns=frame.t_capture_ns,
                observed=True,
                track_id=track_id,
                center=(i, 0),
            ),
        )
    assert (
        result["sample_count"] == 1 and result["reason"] == "insufficient_samples_hold"
    )
    assert len(result["trail"]) == 1
    log.close()
