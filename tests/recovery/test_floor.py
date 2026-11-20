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


def test_retracted_assumption_and_current_outside_point_remove_old_proxy():
    s = SpatialSession()
    s.calibrate(POINTS, [200, 200], [2, 0])
    f = SimpleNamespace(source_id="s", frame_id=0, rgb=np.zeros((200, 200, 3)))
    s.feet_visible = True
    observation = dict(track_id=1, bbox_xyxy=[90, 20, 110, 100])
    assert s.update(f, observation, True, 1_000_000_000)["person_proxy_m"]
    s.feet_visible = False
    assert s.update(f, None, True, 1_100_000_000)["person_proxy_m"] is None
    s.feet_visible = True
    assert s.update(f, None, True, 1_200_000_000)["person_proxy_m"] is None
    s.update(f, observation, True, 1_300_000_000)
    outside = dict(track_id=1, bbox_xyxy=[210, 20, 230, 100])
    value = s.update(f, outside, True, 1_400_000_000)
    assert value["person_proxy_m"] is None
    assert value["proxy_reason"] == "observed_foot_outside_calibrated_area"
    assert not s.history


def test_unavailable_motion_region_is_not_a_geometric_contradiction():
    s = SpatialSession()
    s.calibrate(POINTS, [200, 200], [2, 0])
    s.mark_obstacle([[75, 50], [125, 50]], "base")
    s.feet_visible = s.assume_behind = True
    f = SimpleNamespace(source_id="s", frame_id=0, rgb=np.zeros((200, 200, 3)))
    s.update(f, dict(track_id=1, bbox_xyxy=[5, 20, 15, 100]), True, 1_000_000_000)
    value = s.update(f, None, True, 1_200_000_000)
    assert value["possible_region_m"] is None
    assert value["conditional_occlusion"]["consistent"] is None
    s.calibrate(POINTS, [200, 200], [2, 0])
    assert not s.feet_visible and not s.assume_behind


def test_collinear_camera_and_base_has_no_shadow_area():
    s = SpatialSession()
    s.calibrate(POINTS, [200, 200], [0, 0])
    s.mark_obstacle([[50, 50], [100, 100]], "edge-on-base")
    s.feet_visible = s.assume_behind = True
    f = SimpleNamespace(source_id="s", frame_id=0, rgb=np.zeros((200, 200, 3)))
    s.update(f, dict(track_id=1, bbox_xyxy=[90, 20, 110, 100]), True, 1_000_000_000)
    result = s.update(f, None, True, 1_200_000_000)
    assert result["possible_region_m"]
    conditional = result["conditional_occlusion"]
    assert conditional["consistent"] is None and conditional["minimum_range_m"] is None
