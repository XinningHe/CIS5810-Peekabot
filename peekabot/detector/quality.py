"""Quality flags for detection boxes."""

from __future__ import annotations

from .config import QualitySettings
from .coordinates import Box, box_area, box_height, box_width, clipped_fraction
from .models import DetectionQualityFlag


def quality_flags(
    score: float,
    raw_box: Box,
    clipped_box: Box,
    settings: QualitySettings,
) -> tuple[DetectionQualityFlag, ...]:
    flags: list[DetectionQualityFlag] = []
    if score < settings.low_score_threshold:
        flags.append(DetectionQualityFlag.LOW_SCORE)
    if (
        box_width(clipped_box) < settings.minimum_box_width_px
        or box_height(clipped_box) < settings.minimum_box_height_px
        or box_area(clipped_box) < settings.minimum_box_area_px
    ):
        flags.append(DetectionQualityFlag.TOO_SMALL)
    if clipped_fraction(raw_box, clipped_box) > settings.border_clip_fraction_threshold:
        flags.append(DetectionQualityFlag.BORDER_CLIPPED)
    return tuple(flags)

