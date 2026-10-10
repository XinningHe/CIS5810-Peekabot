"""Bounding box coordinate helpers."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable


Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class LetterboxTransform:
    scale: float
    pad_x: float
    pad_y: float
    original_width: int
    original_height: int
    input_width: int
    input_height: int

    @classmethod
    def calculate(cls, original_width: int, original_height: int, input_size: int) -> "LetterboxTransform":
        if original_width <= 0 or original_height <= 0 or input_size <= 0:
            raise ValueError("image and input dimensions must be positive")
        scale = min(input_size / original_width, input_size / original_height)
        resized_width = original_width * scale
        resized_height = original_height * scale
        return cls(
            scale=scale,
            pad_x=(input_size - resized_width) / 2.0,
            pad_y=(input_size - resized_height) / 2.0,
            original_width=original_width,
            original_height=original_height,
            input_width=input_size,
            input_height=input_size,
        )

    def to_original(self, box: Iterable[float]) -> Box:
        x1, y1, x2, y2 = _four_floats(box)
        return (
            (x1 - self.pad_x) / self.scale,
            (y1 - self.pad_y) / self.scale,
            (x2 - self.pad_x) / self.scale,
            (y2 - self.pad_y) / self.scale,
        )


def _four_floats(box: Iterable[float]) -> Box:
    values = tuple(float(v) for v in box)
    if len(values) != 4:
        raise ValueError("a box must contain exactly four coordinates")
    return values  # type: ignore[return-value]


def clip_box(box: Iterable[float], image_width: int, image_height: int) -> Box | None:
    """Clip a box to the image, or return None if it is invalid."""
    if image_width <= 0 or image_height <= 0:
        return None
    try:
        x1, y1, x2, y2 = _four_floats(box)
    except (TypeError, ValueError, OverflowError):
        return None
    if not all(math.isfinite(v) for v in (x1, y1, x2, y2)) or x1 >= x2 or y1 >= y2:
        return None
    clipped = (
        min(max(x1, 0.0), float(image_width)),
        min(max(y1, 0.0), float(image_height)),
        min(max(x2, 0.0), float(image_width)),
        min(max(y2, 0.0), float(image_height)),
    )
    if clipped[0] >= clipped[2] or clipped[1] >= clipped[3]:
        return None
    return clipped


def box_width(box: Box) -> float:
    return box[2] - box[0]


def box_height(box: Box) -> float:
    return box[3] - box[1]


def box_area(box: Box) -> float:
    return box_width(box) * box_height(box)


def box_center(box: Box) -> tuple[float, float]:
    return ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)


def clipped_fraction(raw_box: Box, clipped_box: Box) -> float:
    raw_area = box_area(raw_box)
    if not math.isfinite(raw_area) or raw_area <= 0:
        return 1.0
    return max(0.0, min(1.0, 1.0 - box_area(clipped_box) / raw_area))

