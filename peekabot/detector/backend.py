"""Detector interface and fake detector for testing."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Sequence, runtime_checkable

from .models import CONTRACT_VERSION, Detection, DetectionFrameResult, DetectorStatus, FramePacket
from .timing import monotonic_ns


@runtime_checkable
class DetectorBackend(Protocol):
    @property
    def contract_version(self) -> str: ...

    @property
    def config_id(self) -> str: ...

    def warmup(self) -> None: ...

    def detect(self, frame: FramePacket) -> DetectionFrameResult: ...

    def close(self) -> None: ...


@dataclass(frozen=True)
class FakeDetection:
    bbox_xyxy: tuple[float, float, float, float]
    score: float = 0.9
    class_id: int = 0
    class_name: str | None = "person"


class FakeDetector:
    """Returns fixed detections without running a model."""

    def __init__(self, detections: Sequence[FakeDetection] = ()) -> None:
        self._items = tuple(detections)
        self._closed = False

    @property
    def contract_version(self) -> str:
        return CONTRACT_VERSION

    @property
    def config_id(self) -> str:
        return "cfg:fake-detector-v1"

    def warmup(self) -> None:
        if self._closed:
            raise RuntimeError("detector is closed")

    def detect(self, frame: FramePacket) -> DetectionFrameResult:
        import numpy as np

        if self._closed:
            raise RuntimeError("detector is closed")
        if not isinstance(frame.rgb, np.ndarray) or frame.rgb.ndim != 3:
            raise ValueError("FakeDetector requires an image ndarray")
        start = monotonic_ns()
        height, width = frame.rgb.shape[:2]
        detections = tuple(
            Detection(
                detection_id=f"det:{frame.source_id}:{frame.frame_id}:{index}",
                frame_id=frame.frame_id,
                bbox_xyxy=item.bbox_xyxy,
                class_id=item.class_id,
                score=item.score,
                mask=None,
                class_name=item.class_name,
            )
            for index, item in enumerate(self._items)
        )
        finish = monotonic_ns()
        return DetectionFrameResult(
            contract_version=self.contract_version,
            config_id=self.config_id,
            model_id="fake",
            resolved_device="cpu",
            source_id=frame.source_id,
            frame_id=frame.frame_id,
            t_capture_ns=frame.t_capture_ns,
            t_start_ns=start,
            t_finish_ns=finish,
            status=DetectorStatus.OK,
            image_width=width,
            image_height=height,
            detections=detections,
            preprocess_ms=0.0,
            inference_ms=0.0,
            postprocess_ms=0.0,
            total_ms=(finish - start) / 1_000_000,
            dropped_frames_since_previous=0,
            error_code=None,
            error_message=None,
        )

    def close(self) -> None:
        self._closed = True

