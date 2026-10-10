"""Input and output data types for the detector."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np


CONTRACT_VERSION = "m1a-detector/0.1.0"


class DetectorStatus(str, Enum):
    OK = "OK"
    STALE = "STALE"
    ERROR = "ERROR"


class DetectionQualityFlag(str, Enum):
    LOW_SCORE = "LOW_SCORE"
    TOO_SMALL = "TOO_SMALL"
    BORDER_CLIPPED = "BORDER_CLIPPED"


@dataclass(frozen=True)
class FramePacket:
    frame_id: int
    source_id: str
    t_capture_ns: int
    rgb: "np.ndarray"


@dataclass(frozen=True)
class Detection:
    detection_id: str
    frame_id: int
    bbox_xyxy: tuple[float, float, float, float]
    class_id: int | None
    score: float
    mask: "np.ndarray | None"
    class_name: str | None = None
    quality_flags: tuple[DetectionQualityFlag, ...] = ()

    def __post_init__(self) -> None:
        if not self.detection_id:
            raise ValueError("detection_id must be nonempty")
        if not isinstance(self.frame_id, int) or isinstance(self.frame_id, bool) or self.frame_id < 0:
            raise ValueError("frame_id must be a nonnegative integer")
        if len(self.bbox_xyxy) != 4 or not all(math.isfinite(v) for v in self.bbox_xyxy):
            raise ValueError("bbox_xyxy must contain four finite values")
        x1, y1, x2, y2 = self.bbox_xyxy
        if x1 < 0 or y1 < 0 or x1 >= x2 or y1 >= y2:
            raise ValueError("bbox_xyxy must be a positive-area, nonnegative xyxy box")
        if not math.isfinite(self.score) or not 0.0 <= self.score <= 1.0:
            raise ValueError("score must be finite and in [0, 1]")
        if self.class_id is not None and (
            not isinstance(self.class_id, int) or isinstance(self.class_id, bool) or self.class_id < 0
        ):
            raise ValueError("class_id must be a nonnegative integer or None")
        if self.mask is not None:
            import numpy as np

            if not isinstance(self.mask, np.ndarray) or self.mask.dtype != np.bool_ or self.mask.ndim != 2:
                raise ValueError("mask must be a two-dimensional boolean ndarray or None")
        if len(set(self.quality_flags)) != len(self.quality_flags):
            raise ValueError("quality_flags must not contain duplicates")
        if not all(isinstance(flag, DetectionQualityFlag) for flag in self.quality_flags):
            raise ValueError("quality_flags must contain DetectionQualityFlag values")


@dataclass(frozen=True)
class DetectionFrameResult:
    contract_version: str
    config_id: str
    model_id: str
    resolved_device: str
    source_id: str
    frame_id: int
    t_capture_ns: int
    t_start_ns: int
    t_finish_ns: int
    status: DetectorStatus
    image_width: int
    image_height: int
    detections: tuple[Detection, ...]
    preprocess_ms: float
    inference_ms: float
    postprocess_ms: float
    total_ms: float
    dropped_frames_since_previous: int
    error_code: str | None
    error_message: str | None
    coordinate_frame: str = "original_image"

    def __post_init__(self) -> None:
        if not isinstance(self.status, DetectorStatus):
            raise ValueError("status must be a DetectorStatus value")
        if not self.contract_version or not self.config_id or not self.model_id or not self.resolved_device:
            raise ValueError("contract, config, model, and device identifiers must be nonempty")
        if not isinstance(self.frame_id, int) or isinstance(self.frame_id, bool) or self.frame_id < 0:
            raise ValueError("frame_id must be a nonnegative integer")
        if self.t_capture_ns < 0 or self.t_start_ns < 0 or self.t_finish_ns < self.t_start_ns:
            raise ValueError("timestamps must be nonnegative and finish must not precede start")
        if self.image_width < 0 or self.image_height < 0:
            raise ValueError("image dimensions must be nonnegative")
        timings = (self.preprocess_ms, self.inference_ms, self.postprocess_ms, self.total_ms)
        if not all(math.isfinite(v) and v >= 0 for v in timings):
            raise ValueError("timing values must be finite and nonnegative")
        if self.dropped_frames_since_previous < 0:
            raise ValueError("dropped frame count must be nonnegative")
        if self.coordinate_frame != "original_image":
            raise ValueError("coordinate_frame must be original_image")
        if len({d.detection_id for d in self.detections}) != len(self.detections):
            raise ValueError("detection IDs must be unique within a result")
        for detection in self.detections:
            if detection.frame_id != self.frame_id:
                raise ValueError("child detection frame_id must match parent")
            x1, y1, x2, y2 = detection.bbox_xyxy
            if x2 > self.image_width or y2 > self.image_height:
                raise ValueError("detection box exceeds image bounds")
            if detection.mask is not None and detection.mask.shape != (self.image_height, self.image_width):
                raise ValueError("detection mask must match the original image size")
        if self.status is DetectorStatus.OK and (self.error_code is not None or self.error_message is not None):
            raise ValueError("OK requires null error fields")
        if self.status is DetectorStatus.ERROR and self.error_code is None:
            raise ValueError("ERROR requires error_code")
        if self.status is DetectorStatus.STALE and self.error_code != "STALE_RESULT":
            raise ValueError("STALE requires error_code=STALE_RESULT")

