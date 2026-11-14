"""Exercise actual detector contracts and target memory without model weights."""

import time
from dataclasses import replace

import numpy as np
import pytest

from peekabot.detector import DetectorStatus, FakeDetection, FakeDetector, FramePacket
from peekabot.recovery.controller import RecoveryController
from peekabot.recovery.tracker_bridge import TrackerRecoveryBridge
from peekabot.state_machine import State


def fixture():
    clock = [0.0]
    controller = RecoveryController(mode="external", clock=lambda: clock[0])
    bridge = TrackerRecoveryBridge(controller)
    detector = FakeDetector((FakeDetection((1, 1, 10, 10)),))
    return clock, controller, bridge, detector


def observation(detector, index):
    result = detector.detect(
        FramePacket(
            index, "camera", time.perf_counter_ns(), np.zeros((20, 20, 3), np.uint8)
        )
    )
    track = {
        "track_id": 1,
        "frame_id": index,
        "t_capture_ns": result.t_capture_ns,
        "center": (5, 5),
        "observed": True,
    }
    return result, track


def test_full_evidence_connection_requires_approval():
    clock, c, b, d = fixture()
    _, t = observation(d, 0)
    b.select(t)
    for i in range(1, 4):
        clock[0] = i * 0.1
        result, track = observation(d, i)
        b.update(result, [track])
    assert c.supervisor.state == State.VERIFY
    for i in range(4, 7):
        clock[0] = i * 0.1
        result, track = observation(d, i)
        b.update(result, [track], identity_approved=True)
    assert c.supervisor.state == State.TRACK
    clock[0] = 0.7
    r, _ = observation(d, 7)
    b.update(r, [], identity_approved=True)
    assert c.supervisor.state == State.COAST
    clock[0] = 1.3
    b.controller.tick()
    assert c.supervisor.state == State.MOVE


def test_malformed_selection_does_not_start_episode():
    clock, c, b, d = fixture()
    with pytest.raises(ValueError):
        b.select({"observed": True, "track_id": 1})
    assert c.supervisor.state == State.IDLE and b.memory.track_id is None


def test_unavailable_is_not_empty_and_duplicate_is_rejected():
    clock, c, b, d = fixture()
    r, t = observation(d, 0)
    b.select(t)
    clock[0] = 0.1
    b.update(r, [t], True)
    before = list(b.memory.history)
    with pytest.raises(ValueError, match="duplicate"):
        b.update(r, [t], True)
    assert list(b.memory.history) == before
    clock[0] = 0.2
    b.update(replace(r, status=DetectorStatus.ERROR, error_code="MODEL_ERROR"), None)
    assert c.last_sequence == 0 and b.memory.status == "unknown"


def test_wrong_id_or_unobserved_track_cannot_confirm():
    clock, c, b, d = fixture()
    r, t = observation(d, 0)
    b.select(t)
    clock[0] = 0.1
    with pytest.raises(ValueError):
        b.update(r, [dict(t, observed=False)], True)
    for i in range(1, 4):
        r, t = observation(d, i)
        clock[0] = i * 0.1
        b.update(r, [dict(t, track_id=2)], True)
    assert c.supervisor.state == State.VERIFY
