"""Synthetic geometric correctness; not physical monocular accuracy."""

import numpy as np
import pytest

from peekabot.depth.contracts import Camera, DepthResult, Frame

pytest.importorskip("cv2")


def camera(**kw):
    return Camera(
        **(
            dict(
                camera_key="camera",
                calibration_id="cal",
                width=100,
                height=80,
                K=(100, 0, 50, 0, 100, 40, 0, 0, 1),
            )
            | kw
        )
    )


def test_off_axis_range_and_resize_crop():
    c = camera()
    assert c.range(2, 50, 40) == 2
    assert c.range(2, 100, 40) == pytest.approx(np.linalg.norm([1, 0, 2]))
    d = c.transformed((10, 10, 80, 60), (160, 120))
    assert d.K[0] == 200 and d.K[2] == 80.5
    assert d.range(2, 180.5, 60.5) == pytest.approx(c.range(2, 100, 40))
    assert c.pixel(75, 60) == pytest.approx((75, 60))
    with pytest.raises(ValueError):
        c.transformed((90, 0, 80, 60), (160, 120))


def test_distortion_round_trip_and_alignment():
    import cv2

    c = camera(distortion=(0.15, -0.03, 0, 0, 0))
    k = np.array(c.K).reshape(3, 3)
    raw, _ = cv2.projectPoints(
        np.array([[0.3, 0.2, 1.0]]), np.zeros(3), np.zeros(3), k, np.array(c.distortion)
    )
    assert c.pixel(*raw[0, 0]) == pytest.approx((80, 60), abs=1e-4)
    assert c.undistort(np.zeros((80, 100, 3), np.uint8)).shape == (80, 100, 3)
    with pytest.raises(ValueError):
        c.undistort(np.zeros((10, 10, 3), np.uint8))


def test_invalid_camera_and_immutable_arrays():
    for kw in [
        dict(width=0),
        dict(K=(0,) * 9),
        dict(K=(float("nan"),) * 9),
        dict(distortion_model="guess"),
    ]:
        with pytest.raises(ValueError):
            camera(**kw)
    rgb = np.zeros((80, 100, 3), np.uint8)
    f = Frame("run", "source", 0, 1, "camera", rgb)
    rgb[:] = 255
    assert not f.rgb.any() and not f.rgb.flags.writeable
    r = DepthResult(
        f,
        np.ones((80, 100)),
        np.ones((80, 100), bool),
        2,
        "metric",
        "hash",
        None,
        "cpu",
    )
    assert not r.z_m.flags.writeable
    with pytest.raises(ValueError):
        DepthResult(
            f,
            np.ones((8, 10)),
            np.ones((8, 10), bool),
            2,
            "metric",
            "hash",
            None,
            "cpu",
        )
    with pytest.raises(ValueError):
        DepthResult(
            f,
            np.full((80, 100), np.nan),
            np.ones((80, 100), bool),
            2,
            "metric",
            "hash",
            None,
            "cpu",
        )
