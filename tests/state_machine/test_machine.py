"""Behavioral tests; run with unittest or pytest, without a webcam."""

import unittest

from peekabot.state_machine import State, Supervisor


class SupervisorTests(unittest.TestCase):
    def tracked(self):
        """Create a selected target confirmed in three successive frames."""
        machine = Supervisor()
        machine.select_target(0.0)
        for now in (0.1, 0.2, 0.3):
            machine.observe(True, now)
        self.assertEqual(machine.state, State.TRACK)
        return machine

    def moving(self):
        """Create a successful recovery episode after sustained absence."""
        machine = self.tracked()
        machine.observe(False, 0.4)
        machine.tick(1.0)
        self.assertEqual(machine.state, State.PLAN)
        machine.planned(True, 1.0)
        return machine

    def test_unselected_person_does_not_start_tracking(self):
        machine = Supervisor()
        self.assertEqual(machine.observe(True, 0.0), State.IDLE)

    def test_selection_and_consecutive_confirmation(self):
        machine = Supervisor()
        self.assertEqual(machine.select_target(0.0), State.VERIFY)
        self.assertEqual(machine.observe(True, 0.1), State.VERIFY)
        self.assertEqual(machine.observe(True, 0.2), State.VERIFY)
        self.assertEqual(machine.observe(True, 0.3), State.TRACK)

    def test_missing_or_ambiguous_match_breaks_streak(self):
        machine = Supervisor()
        machine.select_target(0.0)
        machine.observe(True, 0.1)
        machine.observe(True, 0.2)
        machine.observe(False, 0.3)
        self.assertEqual(machine.observe(True, 0.4), State.VERIFY)
        machine.observe(True, 0.5)
        self.assertEqual(machine.observe(True, 0.6), State.TRACK)

    def test_brief_gap_recovers_without_planning(self):
        machine = self.tracked()
        self.assertEqual(machine.observe(False, 0.4), State.COAST)
        machine.observe(True, 0.5)
        machine.observe(True, 0.6)
        self.assertEqual(machine.observe(True, 0.7), State.TRACK)

    def test_sustained_loss_requests_plan(self):
        machine = self.tracked()
        machine.observe(False, 0.4)
        self.assertEqual(machine.tick(1.0), State.PLAN)

    def test_planning_success_enables_movement(self):
        self.assertEqual(self.moving().state, State.MOVE)

    def test_planning_failure_stops_episode(self):
        machine = self.tracked()
        machine.observe(False, 0.4)
        machine.tick(1.0)
        self.assertEqual(machine.planned(False, 1.0), State.LOST)

    def test_early_reappearance_pauses_then_confirms(self):
        machine = self.moving()
        self.assertEqual(machine.observe(True, 1.1), State.VERIFY)
        machine.observe(True, 1.2)
        self.assertEqual(machine.observe(True, 1.3), State.TRACK)

    def test_interrupted_movement_verification_resumes_move(self):
        machine = self.moving()
        machine.observe(True, 1.1)
        self.assertEqual(machine.observe(False, 1.2), State.MOVE)

    def test_failed_coast_verification_can_request_plan(self):
        machine = self.tracked()
        machine.observe(False, 0.4)
        machine.observe(True, 0.5)
        self.assertEqual(machine.observe(False, 1.0), State.PLAN)

    def test_frame_gap_breaks_confirmation(self):
        machine = Supervisor()
        machine.select_target(0.0)
        machine.observe(True, 0.1)
        machine.observe(True, 0.2)
        self.assertEqual(machine.observe(True, 1.3), State.VERIFY)
        machine.observe(True, 1.4)
        self.assertEqual(machine.observe(True, 1.5), State.TRACK)

    def test_silence_starts_loss_at_evidence_expiry(self):
        machine = self.tracked()
        self.assertEqual(machine.tick(1.3), State.COAST)
        self.assertEqual(machine.tick(1.9), State.PLAN)
        self.assertEqual(machine.tick(31.3), State.LOST)

    def test_late_tick_applies_full_silence_deadline(self):
        machine = self.tracked()
        self.assertEqual(machine.tick(40.0), State.LOST)

    def test_deadline_wins_during_verification(self):
        machine = self.moving()
        machine.observe(True, 30.2)
        machine.observe(True, 30.3)
        self.assertEqual(machine.observe(True, 30.4), State.LOST)

    def test_initial_acquisition_has_deadline(self):
        machine = Supervisor()
        machine.select_target(0.0)
        self.assertEqual(machine.tick(30.0), State.LOST)

    def test_late_plan_result_cannot_enable_movement(self):
        machine = self.tracked()
        machine.observe(False, 0.4)
        machine.tick(1.0)
        self.assertEqual(machine.planned(True, 30.4), State.LOST)

    def test_lost_requires_reset_or_new_selection(self):
        machine = self.moving()
        machine.tick(31.0)
        self.assertEqual(machine.observe(True, 31.1), State.LOST)
        self.assertEqual(machine.select_target(31.2), State.VERIFY)

    def test_reset_clears_selection_and_clock(self):
        machine = self.moving()
        self.assertEqual(machine.reset(), State.IDLE)
        self.assertEqual(machine.observe(True, 0.0), State.IDLE)
        self.assertEqual(machine.select_target(0.1), State.VERIFY)

    def test_duplicate_observation_cannot_increase_streak(self):
        machine = Supervisor()
        machine.select_target(0.0)
        machine.observe(True, 0.1)
        with self.assertRaises(ValueError):
            machine.observe(True, 0.1)
        machine.observe(True, 0.2)
        self.assertEqual(machine.state, State.VERIFY)

    def test_invalid_times_are_rejected(self):
        for now in (-1.0, float("nan"), float("inf")):
            machine = Supervisor()
            machine.select_target(0.0)
            with self.assertRaises(ValueError):
                machine.tick(now)

    def test_planning_result_outside_plan_is_rejected(self):
        with self.assertRaises(ValueError):
            Supervisor().planned(True, 0.0)

    def test_invalid_settings_are_rejected(self):
        for kwargs in (
            {"coast_seconds": -1}, {"deadline_seconds": 0},
            {"max_frame_gap": 0}, {"confirmations": 0},
            {"confirmations": 1.5}, {"confirmations": True},
            {"deadline_seconds": float("inf")},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                Supervisor(**kwargs)


if __name__ == "__main__":
    unittest.main()
