"""Fake-clock integration tests for lifecycle, paths and operator actions."""

from dataclasses import replace

import pytest

from peekabot.recovery import Point, Scene
from peekabot.recovery.controller import RecoveryController
from peekabot.state_machine import State, Supervisor


class Clock:
    """Caller-controlled monotonic time in seconds."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def acquired(mode="simulation", **kwargs):
    """Create a controller with three confirmed observations."""
    clock = Clock()
    c = RecoveryController(mode=mode, clock=clock, **kwargs)
    c.select_target("selected-object")
    for i, t in enumerate((0.1, 0.2, 0.3)):
        clock.now = t
        c.tick() if mode == "simulation" else c.observe(True, i, "camera")
    assert c.supervisor.state == State.TRACK
    return c, clock


def moving(**kwargs):
    """Create an occluded simulation with a selected route."""
    c, clock = acquired(**kwargs)
    c.set_camera(Point(2, 0.5))
    clock.now = 0.4
    c.tick()
    clock.now = 1
    c.tick()
    assert c.supervisor.state == State.MOVE
    return c, clock


def test_complete_simulated_recovery():
    c, clock = moving()
    for _ in range(30):
        s = c.snapshot()
        if s["ack_allowed"]:
            c.acknowledge(s["plan_id"], s["next_waypoint"])
        clock.now += 0.1
        c.tick()
        if c.supervisor.state == State.TRACK:
            break
    assert c.supervisor.state == State.TRACK


def test_simulation_requires_selection_and_new_time():
    clock = Clock()
    c = RecoveryController(clock=clock)
    c.tick()
    assert c.supervisor.state == State.IDLE
    c.select_target()
    for _ in range(5):
        c.tick()
    assert c.supervisor.state == State.VERIFY


def test_duplicate_ack_and_pose_invalidation():
    c, clock = moving()
    s = c.snapshot()
    c.acknowledge(s["plan_id"], s["next_waypoint"])
    with pytest.raises(ValueError, match="duplicate"):
        c.acknowledge(s["plan_id"], s["next_waypoint"])
    old_id = c.plan_id
    clock.now = 1.1
    c.set_camera(Point(2.2, 0.5))
    assert c.plan_id > old_id
    assert c.plan.selected.path[0] == Point(2.2, 0.5)
    with pytest.raises(ValueError):
        c.acknowledge(old_id, 1)


def test_external_evidence_silence_and_deadline():
    c, clock = acquired("external")
    with pytest.raises(ValueError, match="sequence"):
        c.observe(True, 2, "camera")
    with pytest.raises(ValueError, match="Source changed"):
        c.observe(True, 3, "other")
    assert c.last_sequence == 2
    clock.now = 2
    c.tick()
    assert c.supervisor.state == State.MOVE
    clock.now = 40
    c.tick()
    assert c.supervisor.state == State.LOST
    assert not c.snapshot()["movement_allowed"]


def test_no_path_failure():
    clock = Clock()
    scene = replace(Scene(), camera=Point(0.6, 0.5), budget=0.01)
    c, clock = acquired(scene=scene)
    c.set_camera(Point(2, 0.5))
    clock.now = 0.4
    c.tick()
    clock.now = 1
    assert c.tick()["state"] == "LOST"


def test_validation_before_mutation():
    c, clock = acquired("external")
    before = c.snapshot()
    with pytest.raises(ValueError):
        c.set_camera(Point(2, 1.4))
    with pytest.raises(ValueError):
        c.observe("yes", 3, "camera")
    assert c.snapshot() == before
    with pytest.raises(ValueError):
        RecoveryController(mode="webcam")


def test_confirmation_pauses_movement_and_failure_resumes():
    c, clock = acquired("external")
    c.set_camera(Point(2, 0.5))
    clock.now = 0.4
    c.observe(False, 3, "camera")
    clock.now = 1
    c.tick()
    clock.now = 1.1
    c.observe(True, 4, "camera")
    assert not c.snapshot()["movement_allowed"]
    clock.now = 1.2
    c.observe(False, 5, "camera")
    assert c.snapshot()["state"] == "MOVE"


def test_replan_does_not_extend_deadline():
    c, clock = moving()
    clock.now = 30
    c.set_camera(Point(2.2, 0.5))
    clock.now = 30.4
    assert c.tick()["state"] == "LOST"


def test_slow_planning_cannot_enable_movement_after_deadline(monkeypatch):
    from peekabot.recovery import controller as module

    c, clock = acquired("external", supervisor=Supervisor(deadline_seconds=2))
    clock.now = 0.4
    c.observe(False, 3, "camera")
    original = module.choose_viewpoint

    def slow_planner(scene, camera):
        plan = original(scene, camera)
        clock.now = 3
        return plan

    monkeypatch.setattr(module, "choose_viewpoint", slow_planner)
    clock.now = 1
    assert c.tick()["state"] == "LOST"
    assert not c.snapshot()["movement_allowed"]
