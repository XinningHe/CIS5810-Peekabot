from __future__ import annotations

import math

from peekabot.detector.coordinates import (
    LetterboxTransform,
    box_area,
    box_center,
    box_height,
    box_width,
    clip_box,
)


def test_undo_letterbox_for_nonsquare_image() -> None:
    transform = LetterboxTransform.calculate(1280, 720, 640)
    assert transform.to_original((0, 140, 640, 500)) == (0, 0, 1280, 720)


def test_undo_letterbox_for_square_image() -> None:
    transform = LetterboxTransform.calculate(100, 100, 640)
    assert transform.to_original((64, 128, 576, 512)) == (10, 20, 90, 80)


def test_clip_all_borders_and_geometry_helpers() -> None:
    box = clip_box((-10, -20, 110, 120), 100, 100)
    assert box == (0, 0, 100, 100)
    assert box_width(box) == 100
    assert box_height(box) == 100
    assert box_area(box) == 10_000
    assert box_center(box) == (50, 50)


def test_reject_invalid_geometry() -> None:
    assert clip_box((1, 1, 1, 2), 10, 10) is None
    assert clip_box((2, 1, 1, 2), 10, 10) is None
    assert clip_box((math.nan, 1, 2, 3), 10, 10) is None
    assert clip_box((math.inf, 1, 2, 3), 10, 10) is None
    assert clip_box((-3, 1, -1, 3), 10, 10) is None

