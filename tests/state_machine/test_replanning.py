"""Replanning must never restart a loss deadline or authorize acquisition."""

import pytest

from peekabot.state_machine import State, Supervisor


def moving():
    """Return a supervisor with loss beginning at 0.4 s."""
    s = Supervisor()
    s.select_target(0)
    for t in (0.1, 0.2, 0.3):
        s.observe(True, t)
    s.observe(False, 0.4)
    s.tick(1)
    s.planned(True, 1)
    return s


def test_replan_preserves_deadline():
    s = moving()
    assert s.can_replan
    assert s.request_replan(2) == State.PLAN
    s.planned(True, 2)
    assert s.tick(30.4) == State.LOST


def test_replan_during_verify_clears_streak():
    s = moving()
    s.observe(True, 1.1)
    s.observe(True, 1.2)
    assert s.request_replan(1.3) == State.PLAN
    s.planned(True, 1.3)
    assert s.observe(True, 1.4) == State.VERIFY


def test_expired_replan_cannot_move():
    s = moving()
    assert s.request_replan(40) == State.LOST


def test_replan_requires_loss():
    s = Supervisor()
    assert not s.can_replan
    with pytest.raises(ValueError):
        s.request_replan(0)
    s.select_target(0)
    assert not s.can_replan
    with pytest.raises(ValueError):
        s.request_replan(0.1)


def test_bad_replan_time_does_not_change_state():
    s = moving()
    with pytest.raises(ValueError):
        s.request_replan(0.5)
    assert s.state == State.MOVE
