"""Exercise loss → route → verification → tracking without real-time sleeps."""
import unittest
from dataclasses import replace
from peekabot.demo.session import DemoSession
from peekabot.recovery import Point, Rect, Scene
from peekabot.recovery.geometry import traversable
from peekabot.state_machine import State


class Clock:
    """Controllable monotonic seconds for deterministic controller tests."""
    def __init__(self):
        self.now = 0.0
    def __call__(self):
        return self.now
    def step(self, amount=.1):
        self.now += amount


class SessionTests(unittest.TestCase):
    def tracked(self, scene=None):
        clock = Clock()
        session = DemoSession(scene, clock)
        session.select()
        for _ in range(3):
            clock.step()
            session.advance()
        self.assertEqual(session.supervisor.state, State.TRACK)
        return session, clock

    def moving(self):
        session, clock = self.tracked()
        old_camera = session.camera
        session.occlude()
        self.assertEqual(session.camera, old_camera)
        for _ in range(7):
            clock.step()
            session.advance()
        self.assertEqual(session.supervisor.state, State.MOVE)
        return session, clock

    def test_explicit_selection_required(self):
        clock = Clock()
        session = DemoSession(clock=clock)
        session.advance()
        self.assertEqual(session.snapshot()["state"], "IDLE")

    def test_fixed_camera_loss_produces_safe_route(self):
        session, _ = self.moving()
        selected = session.plan.selected
        self.assertIsNotNone(selected)
        self.assertEqual(selected.path[0], session.camera)
        self.assertTrue(all(traversable(session.scene, a, b) for a, b in zip(selected.path, selected.path[1:])))
        self.assertTrue(session.snapshot()["movement_enabled"])

    def test_complete_recovery(self):
        session, clock = self.moving()
        for _ in range(30):
            if session.supervisor.state == State.MOVE:
                snapshot = session.snapshot()
                if snapshot["next_position"]:
                    session.acknowledge()
            clock.step()
            session.advance()
            if session.supervisor.state == State.TRACK:
                break
        self.assertEqual(session.supervisor.state, State.TRACK)
        self.assertFalse(session.snapshot()["movement_enabled"])
        self.assertTrue(session.snapshot()["target_visible"])

    def test_verification_pauses_arrivals(self):
        session, clock = self.moving()
        while not session.snapshot()["target_visible"]:
            session.acknowledge()
        clock.step()
        session.advance()
        self.assertEqual(session.supervisor.state, State.VERIFY)
        with self.assertRaises(ValueError):
            session.acknowledge()

    def test_pose_edits_cannot_invalidate_an_active_route(self):
        session, _ = self.moving()
        old_camera = session.camera
        with self.assertRaises(ValueError):
            session.set_pose(Point(.5, .5))
        self.assertEqual(session.camera, old_camera)

    def test_invalid_pose_rejected_without_mutation(self):
        session, _ = self.tracked()
        old_camera = session.camera
        with self.assertRaises(ValueError):
            session.set_pose(Point(-1, 0))
        self.assertEqual(session.camera, old_camera)

    def test_no_budget_enters_lost(self):
        scene = replace(Scene(), camera=Point(.6, .5), budget=.01)
        session, clock = self.tracked(scene)
        session.occlude()
        for _ in range(7):
            clock.step()
            session.advance()
        self.assertEqual(session.supervisor.state, State.LOST)
        self.assertIsNone(session.plan.selected)

    def test_snapshot_reads_do_not_advance_confirmation(self):
        session = DemoSession(clock=Clock())
        session.select()
        for _ in range(10):
            session.snapshot()
        self.assertEqual(session.supervisor.state, State.VERIFY)

    def test_timeout_disables_guidance(self):
        session, clock = self.moving()
        clock.step(61)
        session.advance()
        self.assertEqual(session.supervisor.state, State.LOST)
        self.assertFalse(session.snapshot()["movement_enabled"])

    def test_initial_camera_clearance_is_required(self):
        with self.assertRaises(ValueError):
            DemoSession(replace(Scene(), camera=Point(0, 0)))

    def test_occlude_requires_track(self):
        with self.assertRaises(ValueError):
            DemoSession().occlude()

    def test_webcam_does_not_use_map_visibility_as_identity_evidence(self):
        clock = Clock()
        session = DemoSession(clock=clock, mode="webcam")
        session.select()
        for _ in range(5):
            clock.step()
            session.advance()
        self.assertEqual(session.supervisor.state, State.VERIFY)
        for sequence in range(3):
            clock.step()
            session.observe(True, sequence)
        self.assertEqual(session.supervisor.state, State.TRACK)
        self.assertFalse(session.snapshot()["movement_enabled"])

    def test_webcam_loss_and_silence_request_recovery(self):
        clock = Clock()
        session = DemoSession(clock=clock, mode="webcam")
        session.select()
        for sequence in range(3):
            clock.step()
            session.observe(True, sequence)
        clock.step(1.7)
        session.advance()
        self.assertEqual(session.supervisor.state, State.MOVE)
        self.assertIsNotNone(session.plan.selected)

    def test_webcam_sequences_are_checked(self):
        clock = Clock()
        session = DemoSession(clock=clock, mode="webcam")
        session.select()
        clock.step()
        session.observe(True, 0)
        for sequence in (0, -1, None):
            with self.assertRaises(ValueError):
                session.observe(True, sequence)

    def test_webcam_reappearance_confirms_and_disables_movement(self):
        clock = Clock()
        session = DemoSession(clock=clock, mode="webcam")
        session.select()
        for sequence in range(3):
            clock.step()
            session.observe(True, sequence)
        for sequence in range(3, 10):
            clock.step()
            session.observe(False, sequence)
        self.assertEqual(session.supervisor.state, State.MOVE)
        for sequence in range(10, 13):
            clock.step()
            session.observe(True, sequence)
        self.assertEqual(session.supervisor.state, State.TRACK)
        self.assertFalse(session.snapshot()["movement_enabled"])


if __name__ == "__main__":
    unittest.main()
