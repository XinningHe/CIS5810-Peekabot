from peekabot.web.manual_recovery import ManualRecovery


class Log:
    def __init__(self):
        self.events = []

    def write(self, kind, **payload):
        self.events.append((kind, payload))


def test_manual_recovery_isolated_and_verified(monkeypatch):
    ticks = iter([100, 200, 400, 500])
    monkeypatch.setattr("peekabot.web.manual_recovery.time.perf_counter_ns", lambda: next(ticks))
    recovery, log = ManualRecovery(), Log()
    route = {"xy": [1, 2], "path_xy": [[0, 0], [1, 2]], "yaw_rad": 0}
    recovery.begin(log, "run", "epoch", "scene", "map", "grid", "person", route)
    first = recovery.snapshot()["id"]
    route["xy"][0] = 999
    assert recovery.snapshot()["candidate"]["xy"] == [1, 2]
    assert not recovery.spatial_frame_allowed(150)
    recovery.observe(log, 150, 1, {}, "person")
    assert recovery.snapshot()["success"] is None
    recovery.arrive(log, first, {"x": 2})
    recovery.observe(log, 199, 2, {}, "person")
    recovery.observe(log, 201, 3, {}, "distractor")
    recovery.observe(log, 202, 4, None, "person")
    assert recovery.snapshot()["success"] is None
    recovery.observe(log, 203, 5, {}, "person")
    assert recovery.snapshot()["success"] is True
    assert recovery.snapshot()["reacquisition_ns"] == 203
    recovery.begin(log, "run", "epoch", "scene", "map", "grid", "person", route)
    assert recovery.snapshot()["id"] != first
    assert recovery.snapshot()["arrival_ns"] is None
    assert recovery.snapshot()["actual_pose"] is None
    assert recovery.snapshot()["success"] is None
    import pytest
    with pytest.raises(ValueError):
        recovery.arrive(log, first, {"x": 9})
    recovery.fail(log, "pipeline_ended")
    assert recovery.snapshot()["success"] is False
    assert [e[1]["event"] for e in log.events] == ["departure", "arrival", "reacquisition", "departure", "failure"]
