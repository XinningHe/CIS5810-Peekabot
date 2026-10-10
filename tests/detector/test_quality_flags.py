from __future__ import annotations

from peekabot.detector import DetectionQualityFlag, QualitySettings
from peekabot.detector.quality import quality_flags


def test_flags_are_factual_and_do_not_filter() -> None:
    flags = quality_flags(
        score=0.2,
        raw_box=(-10, 0, 20, 20),
        clipped_box=(0, 0, 20, 20),
        settings=QualitySettings(),
    )
    assert flags == (
        DetectionQualityFlag.LOW_SCORE,
        DetectionQualityFlag.TOO_SMALL,
        DetectionQualityFlag.BORDER_CLIPPED,
    )


def test_clip_threshold_is_strictly_more_than() -> None:
    settings = QualitySettings(
        minimum_box_width_px=0,
        minimum_box_height_px=0,
        minimum_box_area_px=0,
        border_clip_fraction_threshold=0.20,
    )
    flags = quality_flags(1.0, (-2.5, 0, 10, 10), (0, 0, 10, 10), settings)
    assert DetectionQualityFlag.BORDER_CLIPPED not in flags

