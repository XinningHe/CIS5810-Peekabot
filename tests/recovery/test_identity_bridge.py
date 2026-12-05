"""Connection tests use the branch's declared fake backend, never real ReID."""

import json
import time

import numpy as np
import pytest

from peekabot.identity import (CropSettings, FakeIdentityBackend, IdentityConfig,
                               IdentityFrame, IdentityVerifier, RuntimeSettings)
from peekabot.recovery.controller import RecoveryController
from peekabot.recovery.episode import EpisodeLog
from peekabot.recovery.identity_bridge import IdentityRecoveryBridge


@pytest.fixture
def bridge(tmp_path):
    config = IdentityConfig(crop=CropSettings(minimum_width_px=2, minimum_height_px=2,
                                              minimum_area_px=4),
                            runtime=RuntimeSettings(stale_after_s_from_capture=10))
    log = EpisodeLog(tmp_path / "system.jsonl")
    clock = [1.0]
    value = IdentityRecoveryBridge(RecoveryController(mode="external", clock=lambda: clock[0]),
                                   IdentityVerifier(config, FakeIdentityBackend()), log)
    yield value, clock
    log.close()


def observation(i, track_id=1, color=(255, 0, 0), x=0):
    """Build explicitly synthetic current image evidence for adapter tests."""
    stamp = time.perf_counter_ns()
    frame = IdentityFrame("test", i, stamp, np.full((60, 60, 3), color, dtype=np.uint8))
    track = dict(track_id=track_id, detection_id=f"d:{i}", frame_id=i,
                 t_capture_ns=stamp, bbox_xyxy=(x, 0, x + 30, 60),
                 center=(x + 15, 30), score=.95, observed=True)
    return frame, track


def test_identity_supervisor_and_rebinding(bridge):
    value, clock = bridge
    f, t = observation(0)
    value.enroll(f, t)
    scene = value.controller.scene
    for i in range(1, 4):
        clock[0] += .1
        f, t = observation(i)
        _, accepted, state = value.update(f, [t])
    assert state["state"] == "TRACK" and accepted is not None
    clock[0] += .1
    f, t = observation(4, color=(0, 255, 0))
    _, accepted, state = value.update(f, [t])
    assert state["state"] == "COAST" and accepted is None
    assert len(value.memory.history) == 4  # mismatch cannot contaminate motion input
    target_uid = value.verifier.target_uid
    for i, track_id in enumerate((7, 8, 7, 7, 7, 7, 7), start=5):
        clock[0] += .1
        f, t = observation(i, track_id=track_id)
        evidence, accepted, state = value.update(f, [t])
        assert evidence.status.value == "MATCH" and evidence.target_uid == target_uid
        if i < 9:
            assert accepted is None and value.memory.track_id == 1
            assert state["state"] not in ("VERIFY", "TRACK")
        elif i < 11:
            assert accepted["track_id"] == 7 and state["state"] == "VERIFY"
    assert state["state"] == "TRACK" and value.memory.track_id == 7
    assert accepted["track_id"] == 7
    assert value.controller.scene == scene
    events = [json.loads(line) for line in value.log.path.read_text().splitlines()]
    assert any(e["kind"] == "identity" for e in events)
    assert len({e["episode_id"] for e in events}) == 1


def test_unknown_ticks_and_duplicate_rejected(bridge):
    value, clock = bridge
    f, t = observation(0)
    value.enroll(f, t)
    f, _ = observation(1)
    clock[0] += .1
    _, accepted, _ = value.update(f, None, upstream_available=False)
    assert accepted is None and value.controller.last_sequence == -1
    with pytest.raises(ValueError, match="increasing"):
        value.update(f, [])
    with pytest.raises(ValueError, match="separate"):
        value.log.write("ground_truth", outcome="success")


def test_identity_motion_overlay_connections(bridge):
    """Stage three uses synthetic crops; it is not real recorded-video QA."""
    pytest.importorskip("cv2")
    from peekabot.recovery.motion_bridge import MotionObservationBridge
    from peekabot.recovery.video import draw_prediction

    value, clock = bridge
    motion = MotionObservationBridge(value.log, stationary=True)
    f, t = observation(0)
    value.enroll(f, t)
    original_scene = value.controller.scene
    for i in range(1, 4):
        clock[0] += .1
        f, t = observation(i, x=i * 2)
        _, accepted, state = value.update(f, [t])
        prediction = motion.update(f, accepted, motion_t_ns=i * 100_000_000)
    assert state["state"] == "TRACK"
    assert prediction["value"]["velocity_px_s"] == pytest.approx((20, 0))
    assert prediction["value"]["center"] == pytest.approx(t["center"])
    image = np.zeros_like(f.rgb)
    draw_prediction(image, prediction)
    assert image.any()
    assert tuple(prediction["value"]["center"]) == t["center"]
    assert value.controller.scene == original_scene
    with pytest.raises(ValueError, match="dimensions"):
        draw_prediction(image[:20], prediction)


def test_plan_and_transition_log_preserves_supplied_target(bridge):
    value, clock = bridge
    value.controller.episode_log = value.log
    f, t = observation(0)
    value.enroll(f, t)
    for i in range(1, 4):
        clock[0] += .1
        f, t = observation(i)
        value.update(f, [t])
    f, _ = observation(4)
    clock[0] += .1
    value.update(f, [])
    clock[0] += .6
    f, _ = observation(5)
    value.update(f, [])
    events = [json.loads(line) for line in value.log.path.read_text().splitlines()]
    transitions = [e["payload"]["current"] for e in events if e["kind"] == "supervisor_transition"]
    assert "PLAN" in transitions and "MOVE" in transitions
    plan = next(e for e in events if e["kind"] == "plan")
    assert plan["payload"]["coordinate_frame"] == "world_map_metres"
    assert plan["payload"]["target"] == {"x": 2., "y": 2.4}
    assert plan["t_capture_ns"] == f.t_capture_ns
