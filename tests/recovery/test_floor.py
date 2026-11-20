"""Synthetic known geometry; no real metric-accuracy claim."""

from types import SimpleNamespace
import numpy as np
import pytest
from peekabot.recovery.floor import FloorCalibration, SpatialSession

POINTS = [[0, 0, 0, 0], [200, 0, 4, 0], [200, 200, 4, 4], [0, 200, 0, 4]]


def test_known_map_range_and_no_calibration_default():
    session = SpatialSession()
    frame = SimpleNamespace(source_id="s", frame_id=0, rgb=np.zeros((200, 200, 3)))
    assert not session.update(frame, None, True, 1)["available"]
    session.calibrate(POINTS, [200, 200], [2, 0])
    result = session.mark_obstacle([[75, 50], [125, 50]], "held-out-base")
    assert result["horizontal_range_m"] == pytest.approx(1.0)
    assert result["base_width_m"] == pytest.approx(1.0)
    assert not result["calibration_overlap"]
    assert session.calibration.project([300, 50]) is None
    session.update(frame, None, False, 2)
    assert session.calibration is None and session.obstacle is None


@pytest.mark.parametrize(
    "points",
    [
        POINTS[:3],
        [[0, 0, 0, 0], [1, 0, 1, 0], [2, 0, 2, 0], [3, 0, 3, 0]],
        [[0, 0, 0, 0]] * 4,
    ],
)
def test_degenerate_calibration_rejected(points):
    with pytest.raises(ValueError):
        FloorCalibration(points, [200, 200], [0, 0])


def test_regions_are_conditional_expire_and_do_not_infer_from_absence():
    s = SpatialSession()
    s.calibrate(POINTS, [200, 200], [2, 0])
    s.mark_obstacle([[75, 50], [125, 50]], "base")
    f = SimpleNamespace(source_id="s", frame_id=0, rgb=np.zeros((200, 200, 3)))
    s.assume_behind = True
    assert s.update(f, None, True, 1_000_000_000)["conditional_occlusion"] is None
    s.feet_visible = True
    s.update(f, dict(track_id=1, bbox_xyxy=[90, 20, 110, 100]), True, 1_000_000_000)
    f.frame_id = 1
    value = s.update(f, None, True, 1_200_000_000)
    assert value["possible_region_m"]
    assert value["conditional_occlusion"]["minimum_range_m"] >= 1
    value = s.update(f, None, True, 3_000_000_000)
    assert value["possible_region_m"] is None and value["conditional_occlusion"] is None
    f.rgb = np.zeros((100, 100, 3))
    assert not s.update(f, None, True, 3_100_000_000)["available"]
