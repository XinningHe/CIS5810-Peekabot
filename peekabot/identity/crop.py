"""Person crop extraction and geometric quality checks."""

from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np

from .config import CropSettings
from .models import IdentityFrame, TrackObservation


@dataclass(frozen=True)
class PersonCrop:
    rgb: np.ndarray
    bbox_xyxy: tuple[int, int, int, int]
    border_clip_fraction: float
    quality: float


def extract_person_crop(
    frame: IdentityFrame,
    observation: TrackObservation,
    settings: CropSettings,
) -> PersonCrop | None:
    """Return an embedding-ready crop, or None when evidence is unusable."""

    if observation.frame_id != frame.frame_id or observation.t_capture_ns != frame.t_capture_ns:
        raise ValueError("observation does not belong to the supplied frame")
    if not observation.observed or observation.score < settings.minimum_detector_score:
        return None

    image_height, image_width = frame.rgb.shape[:2]
    x1, y1, x2, y2 = observation.bbox_xyxy
    box_width = x2 - x1
    box_height = y2 - y1
    pad_x = box_width * settings.horizontal_padding_fraction
    pad_y = box_height * settings.vertical_padding_fraction
    padded = (x1 - pad_x, y1 - pad_y, x2 + pad_x, y2 + pad_y)

    clipped = (
        min(max(padded[0], 0.0), float(image_width)),
        min(max(padded[1], 0.0), float(image_height)),
        min(max(padded[2], 0.0), float(image_width)),
        min(max(padded[3], 0.0), float(image_height)),
    )
    if clipped[0] >= clipped[2] or clipped[1] >= clipped[3]:
        return None

    padded_area = (padded[2] - padded[0]) * (padded[3] - padded[1])
    clipped_area = (clipped[2] - clipped[0]) * (clipped[3] - clipped[1])
    border_clip_fraction = 1.0 - clipped_area / padded_area
    if border_clip_fraction > settings.maximum_border_clip_fraction:
        return None

    left = max(0, math.floor(clipped[0]))
    top = max(0, math.floor(clipped[1]))
    right = min(image_width, math.ceil(clipped[2]))
    bottom = min(image_height, math.ceil(clipped[3]))
    width = right - left
    height = bottom - top
    if (
        width < settings.minimum_width_px
        or height < settings.minimum_height_px
        or width * height < settings.minimum_area_px
    ):
        return None

    rgb = np.ascontiguousarray(frame.rgb[top:bottom, left:right])
    quality = observation.score * (1.0 - border_clip_fraction)
    return PersonCrop(
        rgb=rgb,
        bbox_xyxy=(left, top, right, bottom),
        border_clip_fraction=border_clip_fraction,
        quality=quality,
    )
