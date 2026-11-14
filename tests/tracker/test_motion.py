import pytest

from peekabot.tracker.motion import predict_motion
from peekabot.tracker.target_memory import TargetMemory


def track(frame, ns, center, track_id=1):
    return dict(frame_id=frame, t_capture_ns=ns, center=center, track_id=track_id)


def test_predicts_from_capture_times_and_ignores_other_people():
    target = TargetMemory()
    target.select(track(0, 0, (100, 50)))
    target.update([track(1, 100_000_000, (110, 48))])
    target.update([track(2, 250_000_000, (125, 45))])
    target.update([track(3, 400_000_000, (500, 300), track_id=2)])

    early = predict_motion(target.history, 400_000_000)
    later = predict_motion(target.history, 750_000_000)

    assert target.status == "missing"
    assert later.velocity_px_s == pytest.approx((100, -20))
    assert later.center == pytest.approx((175, 35))
    assert later.search_radius_px > early.search_radius_px
    assert len(target.history) == 3


def test_does_not_fit_across_gap_or_predict_indefinitely():
    history = [
        track(0, 0, (100, 100)),
        track(1, 100_000_000, (200, 100)),
        track(3, 300_000_000, (500, 100)),
    ]

    prediction = predict_motion(history, 500_000_000)
    assert prediction.center == (500, 100)
    assert prediction.velocity_px_s == (0, 0)
    assert predict_motion(history, 1_900_000_000) is None
    assert predict_motion(history, 299_999_999) is None
    assert predict_motion([], 500_000_000) is None
