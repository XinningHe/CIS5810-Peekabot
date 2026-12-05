"""YOLO11 detector implementation."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
from pathlib import Path
import platform
import threading
from typing import Any, Callable, Iterable, Mapping

from .config import DetectorConfig
from .coordinates import Box, clip_box
from .errors import (
    DetectorErrorCode,
    DeviceUnavailableError,
    ModelLoadError,
)
from .models import Detection, DetectionFrameResult, DetectorStatus, FramePacket
from .quality import quality_flags
from .timing import elapsed_ms, monotonic_ns


@dataclass(frozen=True)
class RawDetection:
    """A model output before it becomes a Detection."""

    bbox_xyxy: Box
    score: float
    class_id: int
    class_name: str | None = None


Predictor = Callable[["Any"], Iterable[RawDetection]]


class YoloDetector:
    """Runs YOLO on one frame at a time without tracking objects."""

    def __init__(self, config: DetectorConfig, predictor: Predictor | None = None) -> None:
        self._config = config
        self._closed = False
        self._lock = threading.Lock()
        # This is only for frame order and drop count, not object tracking.
        self._last_frame_by_source: dict[str, int] = {}
        self._model: Any | None = None
        self._names: Mapping[int, str] = {}
        self._predictor = predictor
        self._vendor_speed_ms: dict[str, float] | None = None
        self._resolved_device = self._resolve_device(config.detector.device, predictor is not None)
        self._config_id = config.config_id(self._resolved_device)
        self._versions = self._collect_versions()
        if predictor is None:
            self._load_model()

    @property
    def contract_version(self) -> str:
        return self._config.contract_version

    @property
    def config_id(self) -> str:
        return self._config_id

    @property
    def resolved_device(self) -> str:
        return self._resolved_device

    @property
    def runtime_versions(self) -> Mapping[str, str]:
        return dict(self._versions)

    def _collect_versions(self) -> dict[str, str]:
        versions = {"python": platform.python_version()}
        try:
            import ultralytics

            versions["ultralytics"] = str(ultralytics.__version__)
        except ImportError:
            versions["ultralytics"] = "not-installed"
        try:
            import torch

            versions["torch"] = str(torch.__version__)
        except ImportError:
            versions["torch"] = "not-installed"
        return versions

    def _resolve_device(self, requested: str, injected_predictor: bool) -> str:
        if injected_predictor:
            resolved = "cpu" if requested == "auto" else requested
            if self._config.detector.half_precision and resolved == "cpu":
                raise DeviceUnavailableError("half precision is not enabled for the CPU backend")
            return resolved
        try:
            import torch
        except ImportError as exc:
            raise DeviceUnavailableError("PyTorch is required by the Ultralytics backend") from exc
        normalized = requested.strip().lower()
        mps = getattr(torch.backends, "mps", None)
        if normalized == "auto":
            if mps is not None and mps.is_available():
                resolved = "mps"
            else:
                resolved = "cuda:0" if torch.cuda.is_available() else "cpu"
        else:
            resolved = requested
        if normalized.startswith("cuda") and not torch.cuda.is_available():
            raise DeviceUnavailableError(f"requested device is unavailable: {requested}")
        if normalized == "mps":
            if mps is None or not mps.is_available():
                raise DeviceUnavailableError("requested device is unavailable: mps")
        if self._config.detector.half_precision and resolved == "cpu":
            raise DeviceUnavailableError("half precision is not enabled for the CPU backend")
        return resolved

    def _load_model(self) -> None:
        try:
            from ultralytics import YOLO

            self._model = YOLO(self._config.detector.model_id)
            names = getattr(self._model, "names", {})
            self._names = {int(key): str(value) for key, value in dict(names).items()}
            checkpoint = Path(self._config.detector.model_id)
            if checkpoint.is_file():
                self._versions["model_sha256"] = _sha256(checkpoint)
        except Exception as exc:
            raise ModelLoadError(
                f"could not load detector model {self._config.detector.model_id!r}: {type(exc).__name__}"
            ) from exc

    def warmup(self, frame_shape: tuple[int, int] | None = None) -> None:
        """Warm the predictor with the source's (height, width), when known."""
        import numpy as np

        with self._lock:
            self._ensure_open()
            size = self._config.detector.input_size
            height, width = frame_shape or (size, size)
            frame = np.zeros((height, width, 3), dtype=np.uint8)
            for _ in range(self._config.runtime.warmup_frames):
                list(self._run_predictor(frame))
            self._synchronize()

    def detect(self, frame: FramePacket) -> DetectionFrameResult:
        with self._lock:
            self._ensure_open()
            start_ns = monotonic_ns()
            validation_error = self._validate_frame(frame)
            if validation_error is not None:
                return self._error_result(frame, start_ns, DetectorErrorCode.INVALID_FRAME, validation_error)

            height, width = frame.rgb.shape[:2]
            previous = self._last_frame_by_source.get(frame.source_id)
            if previous is not None and frame.frame_id <= previous:
                return self._error_result(
                    frame,
                    start_ns,
                    DetectorErrorCode.NON_MONOTONIC_FRAME,
                    "frame_id did not increase within the source",
                    width,
                    height,
                )
            dropped = 0 if previous is None else max(0, frame.frame_id - previous - 1)
            self._last_frame_by_source[frame.source_id] = frame.frame_id

            preprocess_start = monotonic_ns()
            contiguous_rgb = self._prepare_image(frame.rgb)
            preprocess_finish = monotonic_ns()

            try:
                inference_start = monotonic_ns()
                self._vendor_speed_ms = None
                raw_detections = tuple(self._run_predictor(contiguous_rgb))
                self._synchronize()
                inference_finish = monotonic_ns()
            except Exception as exc:
                return self._error_result(
                    frame,
                    start_ns,
                    DetectorErrorCode.INFERENCE_FAILED,
                    f"detector inference failed: {type(exc).__name__}",
                    width,
                    height,
                    dropped,
                )

            # Only model errors are caught, so postprocessing bugs stay visible.
            postprocess_start = monotonic_ns()
            detections = self._postprocess(raw_detections, frame, width, height)
            postprocess_finish = monotonic_ns()
            finish_ns = postprocess_finish

            if self._vendor_speed_ms is None:
                preprocess_ms = elapsed_ms(preprocess_start, preprocess_finish)
                inference_ms = elapsed_ms(inference_start, inference_finish)
                postprocess_ms = elapsed_ms(postprocess_start, postprocess_finish)
            else:
                preprocess_ms = elapsed_ms(preprocess_start, preprocess_finish) + self._vendor_speed_ms["preprocess"]
                inference_ms = self._vendor_speed_ms["inference"]
                postprocess_ms = elapsed_ms(postprocess_start, postprocess_finish) + self._vendor_speed_ms["postprocess"]
            status = DetectorStatus.OK
            error_code = None
            error_message = None
            horizon_ns = int(self._config.runtime.stale_after_s_from_capture * 1_000_000_000)
            # Capture time and finish time use the same monotonic clock.
            if finish_ns - frame.t_capture_ns > horizon_ns:
                status = DetectorStatus.STALE
                error_code = DetectorErrorCode.STALE_RESULT.value
                error_message = "detector result exceeded the configured freshness horizon"

            return DetectionFrameResult(
                contract_version=self.contract_version,
                config_id=self.config_id,
                model_id=self._config.detector.model_id,
                resolved_device=self._resolved_device,
                source_id=frame.source_id,
                frame_id=frame.frame_id,
                t_capture_ns=frame.t_capture_ns,
                t_start_ns=start_ns,
                t_finish_ns=finish_ns,
                status=status,
                image_width=width,
                image_height=height,
                detections=detections,
                preprocess_ms=preprocess_ms,
                inference_ms=inference_ms,
                postprocess_ms=postprocess_ms,
                total_ms=elapsed_ms(start_ns, finish_ns),
                dropped_frames_since_previous=dropped,
                error_code=error_code,
                error_message=error_message,
            )

    @staticmethod
    def _prepare_image(rgb: Any) -> Any:
        import numpy as np

        return np.ascontiguousarray(rgb)

    def _run_predictor(self, rgb: Any) -> Iterable[RawDetection]:
        if self._predictor is not None:
            return self._predictor(rgb)
        if self._model is None:
            raise RuntimeError("YOLO model is not loaded")
        import numpy as np

        settings = self._config.detector
        results = self._model.predict(
            # Ultralytics expects BGR for ndarray inputs and converts to RGB internally.
            source=np.ascontiguousarray(rgb[..., ::-1]),
            imgsz=settings.input_size,
            conf=settings.confidence_threshold,
            iou=settings.nms_iou_threshold,
            classes=list(settings.allowed_class_ids),
            agnostic_nms=settings.class_agnostic_nms,
            max_det=settings.max_detections,
            device=self._resolved_device,
            quantize=16 if settings.half_precision else None,
            verbose=False,
        )
        if len(results) != 1:
            raise RuntimeError("single-frame inference did not return exactly one result")
        result = results[0]
        speed = getattr(result, "speed", None)
        if isinstance(speed, Mapping):
            self._vendor_speed_ms = {
                name: max(0.0, float(speed.get(name, 0.0)))
                for name in ("preprocess", "inference", "postprocess")
            }
        boxes = result.boxes
        if boxes is None:
            return ()
        # Ultralytics returns xyxy boxes in the original image coordinates.
        xyxy = boxes.xyxy.detach().cpu().numpy()
        scores = boxes.conf.detach().cpu().numpy()
        class_ids = boxes.cls.detach().cpu().numpy()
        return tuple(
            RawDetection(
                bbox_xyxy=tuple(float(v) for v in coords),  # type: ignore[arg-type]
                score=float(score),
                class_id=int(class_id),
                class_name=self._names.get(int(class_id)),
            )
            for coords, score, class_id in zip(xyxy, scores, class_ids)
        )

    def _postprocess(
        self,
        raw_detections: Iterable[RawDetection],
        frame: FramePacket,
        width: int,
        height: int,
    ) -> tuple[Detection, ...]:
        allowed = set(self._config.detector.allowed_class_ids)
        valid: list[tuple[RawDetection, Box]] = []
        for item in raw_detections:
            if item.class_id not in allowed or not math.isfinite(item.score):
                continue
            if item.score < self._config.detector.confidence_threshold or not 0 <= item.score <= 1:
                continue
            clipped = clip_box(item.bbox_xyxy, width, height)
            if clipped is not None:
                valid.append((item, clipped))
        # Stable sorting makes the detection IDs repeatable.
        valid.sort(
            key=lambda pair: (
                -pair[0].score,
                pair[0].class_id,
                pair[1][0],
                pair[1][1],
                pair[1][2],
                pair[1][3],
            )
        )
        valid = valid[: self._config.detector.max_detections]
        return tuple(
            Detection(
                detection_id=f"det:{frame.source_id}:{frame.frame_id}:{index}",
                frame_id=frame.frame_id,
                bbox_xyxy=clipped,
                class_id=item.class_id,
                score=item.score,
                mask=None,
                class_name=item.class_name,
                quality_flags=quality_flags(item.score, item.bbox_xyxy, clipped, self._config.quality),
            )
            for index, (item, clipped) in enumerate(valid)
        )

    @staticmethod
    def _validate_frame(frame: FramePacket) -> str | None:
        import numpy as np

        if not isinstance(frame.frame_id, int) or isinstance(frame.frame_id, bool) or frame.frame_id < 0:
            return "frame_id must be a nonnegative integer"
        if not isinstance(frame.source_id, str) or not frame.source_id.strip():
            return "source_id must be nonempty"
        if not isinstance(frame.t_capture_ns, int) or isinstance(frame.t_capture_ns, bool) or frame.t_capture_ns <= 0:
            return "t_capture_ns must be a positive integer"
        if not isinstance(frame.rgb, np.ndarray):
            return "rgb must be a numpy ndarray"
        if frame.rgb.dtype != np.uint8:
            return "rgb dtype must be uint8"
        if frame.rgb.ndim != 3 or frame.rgb.shape[2] != 3:
            return "rgb shape must be [H,W,3]"
        if frame.rgb.shape[0] <= 0 or frame.rgb.shape[1] <= 0:
            return "rgb dimensions must be positive"
        return None

    def _error_result(
        self,
        frame: FramePacket,
        start_ns: int,
        code: DetectorErrorCode,
        message: str,
        width: int = 0,
        height: int = 0,
        dropped: int = 0,
    ) -> DetectionFrameResult:
        finish_ns = monotonic_ns()
        # Bad frames can also have bad metadata, but the error result must be valid.
        frame_id = frame.frame_id if isinstance(frame.frame_id, int) and not isinstance(frame.frame_id, bool) and frame.frame_id >= 0 else 0
        t_capture_ns = frame.t_capture_ns if isinstance(frame.t_capture_ns, int) and not isinstance(frame.t_capture_ns, bool) and frame.t_capture_ns >= 0 else 0
        source_id = frame.source_id if isinstance(frame.source_id, str) else ""
        return DetectionFrameResult(
            contract_version=self.contract_version,
            config_id=self.config_id,
            model_id=self._config.detector.model_id,
            resolved_device=self._resolved_device,
            source_id=source_id,
            frame_id=frame_id,
            t_capture_ns=t_capture_ns,
            t_start_ns=start_ns,
            t_finish_ns=finish_ns,
            status=DetectorStatus.ERROR,
            image_width=width,
            image_height=height,
            detections=(),
            preprocess_ms=0.0,
            inference_ms=0.0,
            postprocess_ms=0.0,
            total_ms=elapsed_ms(start_ns, finish_ns),
            dropped_frames_since_previous=dropped,
            error_code=code.value,
            error_message=message,
        )

    def _synchronize(self) -> None:
        # GPU calls are asynchronous, so wait before saving the finish time.
        if self._resolved_device.startswith("cuda"):
            import torch

            torch.cuda.synchronize()
        elif self._resolved_device == "mps":
            import torch

            synchronize = getattr(torch.mps, "synchronize", None)
            if synchronize is not None:
                synchronize()

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("detector is closed")

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._model = None
            self._predictor = None
            self._closed = True


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

