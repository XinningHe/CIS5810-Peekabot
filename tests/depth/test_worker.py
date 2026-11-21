"""Injected slow/failing inference exercises real queue/lifecycle, not accuracy."""

import time
from threading import Event

import numpy as np
import pytest

from peekabot.depth.contracts import DepthResult, Frame
from peekabot.depth.worker import DepthWorker

pytest.importorskip("cv2")


def frame(i=0, shape=(80, 100, 3), source="s"):
    return Frame(
        "r", source, i, time.perf_counter_ns(), "camera", np.zeros(shape, np.uint8)
    )


def wait(predicate):
    end = time.monotonic() + 3
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(0.005)
    raise AssertionError("Worker timeout")


class Backend:
    def infer(self, f, camera):
        return DepthResult(
            f,
            np.full(f.rgb.shape[:2], 2),
            np.ones(f.rgb.shape[:2], bool),
            time.perf_counter_ns(),
            "injected",
            "injected",
            None,
            "cpu",
        )


def test_measure_without_identity_and_stale_values_disappear(tmp_path):
    w = DepthWorker("r", "camera", Backend, max_age_s=0.1)
    w.start()
    try:
        w.submit(frame())
        wait(lambda: w.completed == 1)
        sid = w.select((50, 40), 0)
        assert w.snapshot()["measurement"]["forward_depth_m"] == 2
        assert w.image(0, sid).shape == (80, 100, 3)
        record = w.record(tmp_path, "placement-1")
        assert record["range_m"] is None and record["rgb_file"]
        time.sleep(0.12)
        assert w.snapshot()["measurement"]["forward_depth_m"] is None
        old = w.snapshot()["historical_measurement"]
        assert old["forward_depth_m"] == 2 and old["frame_id"] == 0
        assert old["selection_id"] == sid and old["age_s"] > 0.1
        assert not w.record(tmp_path, "placement-1")["valid"]
        w.select((40, 30), 1)
        assert w.snapshot()["historical_measurement"] is None
    finally:
        w.stop(2)
    assert not w.alive and w.snapshot()["measurement"] is None


def test_pending_bounded_source_reset_and_stop_during_inference():
    entered, release = Event(), Event()

    class Slow(Backend):
        def infer(self, f, c):
            entered.set()
            release.wait(2)
            return super().infer(f, c)

    w = DepthWorker("r", "camera", Slow)
    w.start()
    w.submit(frame())
    assert entered.wait(2)
    before = time.monotonic()
    for i in range(1, 20):
        w.submit(frame(i))
    assert (
        time.monotonic() - before < 0.2
        and w.snapshot()["pending"] == 1
        and w.dropped >= 18
    )
    w.select((50, 40), 19)
    w.submit(frame(20, source="changed"))
    assert w.snapshot()["selection"] is None
    w.stop()
    release.set()
    wait(lambda: not w.alive)
    assert w.result is None


def test_backend_failure_and_resolution_change():
    class Broken:
        def infer(self, f, c):
            raise RuntimeError("explicit failure")

    w = DepthWorker("r", "camera", Broken)
    w.start()
    w.submit(frame())
    wait(lambda: w.status == "error")
    assert "explicit failure" in w.snapshot()["error"]
    w.stop(1)
    w = DepthWorker("r", "camera", Backend)
    w.start()
    w.submit(frame())
    wait(lambda: w.completed == 1)
    w.select((50, 40), 0)
    w.submit(frame(1, shape=(40, 60, 3)))
    assert w.snapshot()["selection"] is None
    w.stop(1)


def test_changed_source_discards_inflight_and_new_selection_waits_for_frame():
    entered, release = Event(), Event()

    class SlowFirst(Backend):
        def infer(self, f, c):
            if f.frame_id == 0:
                entered.set()
                release.wait(2)
            return super().infer(f, c)

    w = DepthWorker("r", "camera", SlowFirst)
    w.start()
    w.submit(frame())
    assert entered.wait(2)
    w.submit(frame(2, source="new"))
    sid = w.select((50, 40), 2)
    w.submit(frame(1, source="old-out-of-order"))
    release.set()
    wait(lambda: w.completed >= 1)
    assert w.result.frame.source_id == "new" and w.result.frame.frame_id == 2
    assert w.snapshot()["measurement"]["selection_id"] == sid
    w.select((40, 30), 3)
    assert w.snapshot()["measurement"] is None
    w.stop(2)
